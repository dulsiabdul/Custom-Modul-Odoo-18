from odoo import models, fields, api
from datetime import date, datetime
import re
import logging

_logger = logging.getLogger(__name__)

class IvowabaTemplate(models.Model):
    _name = 'ivowaba.template'
    _description = 'iVoWaba WhatsApp Template'

    config_id = fields.Many2one('ivowaba.config', required=True, ondelete='cascade')
    template_id = fields.Char('Template ID', required=True, index=True)
    name = fields.Char('Display Name', required=True)
    api_name = fields.Char('API Name', help='Nama internal yang dikirim ke API (biasanya lowercase+underscore)')
    language = fields.Char(default='id')
    category = fields.Char()
    status = fields.Char()
    body = fields.Text()
    header = fields.Text()
    footer = fields.Text()
    buttons = fields.Json()
    param_count = fields.Integer('Parameter Count', default=0, help='Jumlah variabel {{1}}, {{2}}, dst')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)

    mapping_ids = fields.One2many('ivowaba.template.mapping', 'template_id', string="Field Mappings")

    def _resolve_multi_field(self, record, field_expr):
        """
        Support:
        partner_id.street|partner_id.street2
        """

        def get_val(path):
            if path.strip() == '__payment_link__':
                return self._generate_payment_link(record)
            
            try:
                val = record
                for p in path.split('.'):
                    val = getattr(val, p, False)
                    if not val:
                        return ''
                return str(val)
            except Exception:
                return ''

        parts = field_expr.split('|')
        values = [get_val(p.strip()) for p in parts if p.strip()]

        return ' '.join([v for v in values if v]).strip()
    
    def _generate_payment_link(self, record):
        """
        Generate Odoo Portal Payment Link format:
        """
        try:
            # 1. Pastikan record adalah account.move
            if record._name != 'account.move':
                return ''
            
            # 2. Ambil Base URL dari System Parameters
            base_url = self.env['ir.config_parameter'].sudo().get_param('web.base.url')
            if not base_url:
                base_url = 'http://localhost:8080'  # Fallback default
            
            # 3. Pastikan invoice punya access_token (portal.mixin)
            if not record.access_token:
                record._portal_ensure_token()  # Auto-generate token jika belum ada
            
            # 4. Generate payment_token (SHA256 hash unik)
            # Menggunakan kombinasi: invoice_id + access_token + secret_key
            import hashlib
            import hmac
            
            secret = self.env['ir.config_parameter'].sudo().get_param('database.uuid') or 'odoo_secret_key'
            hash_input = f"{record.id}|{record.access_token}|{secret}"
            payment_token = hashlib.sha256(hash_input.encode()).hexdigest()
            
            # 5. Format amount (tanpa pemisah ribuan, pakai titik desimal)
            amount = f"{record.amount_total:.1f}"
            
            # 6. Bangun URL lengkap
            payment_link = (
                f"{base_url}/my/invoices/{record.id}"
                f"?access_token={record.access_token}"
                f"&move_id={record.id}"
                f"&amount={amount}"
                f"&payment_token={payment_token}"
                f"&payment=True"
                f"#portal_pay"
            )
            
            _logger.debug(f"✅ Generated payment link: {payment_link[:100]}...")
            return payment_link
            
        except Exception as e:
            _logger.error(f"❌ Gagal generate payment link: {e}")
            return ''

    def generate_components(self, record):
        """Generate components JSON secara dinamis berdasarkan field_path mapping"""
        self.ensure_one()
        target_model = record._name.strip()
        _logger.info(f"🔍 [generate_components] Template: {self.name} (ID:{self.id}) | Record Model: {target_model}")

        # Cari mapping dengan toleransi spasi & case
        mappings = self.env['ivowaba.template.mapping'].search([
            ('template_id', '=', self.id),
            ('model_name', 'ilike', target_model)
        ], order='sequence')

        _logger.info(f"📊 [generate_components] Mappings ditemukan: {len(mappings)} baris")
        for m in mappings:
            # ✅ TAMPILKAN field_path JIKA ADA, fallback ke field_id
            field_info = m.field_path or (m.field_id.name if m.field_id else f"STATIC='{m.static_value}'")
            _logger.info(f"   ↳ Mapping #{m.id}: model_name='{m.model_name}' | path={field_info} | seq={m.sequence}")

        if not mappings:
            _logger.warning(f"❌ Tidak ada mapping untuk template '{self.name}' dan model '{target_model}'")
            return [{"type": "body", "parameters": []}]

        params = []
        for m in mappings:
            val = None

            # ✅ 1. PRIORITAS: Gunakan field_path (support dot-notation & fallback |)
            if m.field_path:
                val = self._resolve_multi_field(record, m.field_path)
                if val:
                    _logger.debug(f"   ✅ field_path '{m.field_path}' → '{val}'")

            # ✅ 2. Fallback ke field_id (jika field_path kosong/tidak ada)
            if not val and m.field_id:
                try:
                    raw = record[m.field_id.name]
                    if raw:
                        if hasattr(raw, 'name'): 
                            val = raw.name
                        elif isinstance(raw, (int, float)): 
                            val = f"{raw:,.0f}".replace(',', '.')
                        elif isinstance(raw, (date, datetime)): 
                            val = raw.strftime('%d-%m-%Y')
                        else: 
                            val = str(raw)
                    _logger.debug(f"   ✅ field_id '{m.field_id.name}' → '{val}'")
                except Exception as e:
                    _logger.warning(f"   ⚠️ Gagal ambil field_id '{m.field_id.name}': {e}")

            # ✅ 3. Fallback ke static_value
            if not val and m.static_value:
                val = m.static_value
                _logger.debug(f"    Static → '{val}'")

            # ✅ 4. Fallback terakhir ke fallback_text
            if not val:
                val = m.fallback_text or "-"

            # ✅ 5. Format & bersihkan output
            if isinstance(val, (int, float)):
                val = f"{val:,.0f}".replace(',', '.')
            elif isinstance(val, (date, datetime)):
                val = val.strftime('%d-%m-%Y')
            elif hasattr(val, 'name'):
                val = val.name
            
            val = re.sub(r'\s+', ' ', str(val)).strip()
            params.append({"type": "text", "text": val})

        _logger.info(f"✅ Berhasil generate {len(params)} parameters: {[p['text'] for p in params]}")
        return [{"type": "body", "parameters": params}]

    def action_sync(self):
        """Sync semua template dari iVoWaba"""
        api = self.env['ivowaba.api.service']
        for config in self.env['ivowaba.config'].search([('active', '=', True)]):
            api.sync_templates(config)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {'title': 'Sync Berhasil', 'message': 'Template telah disinkronisasi dari iVoWaba', 'type': 'success'}
        }

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('company_id'):
                vals['company_id'] = self.env.company.id
        return super().create(vals_list)
    
    