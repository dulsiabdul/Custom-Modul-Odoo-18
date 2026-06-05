from odoo import models, fields, api, _
from odoo.exceptions import UserError
from datetime import datetime
import json
import logging

_logger = logging.getLogger(__name__)

class IvowabaMessage(models.Model):
    _name = 'ivowaba.message'
    _inherit = ['mail.thread', 'mail.activity.mixin'] 
    _description = 'iVoWaba WhatsApp Message'
    _order = 'create_date desc'

    name = fields.Char('Reference', readonly=True, default=lambda self: _('New'))
    config_id = fields.Many2one('ivowaba.config', required=True, ondelete='cascade')
    partner_id = fields.Many2one('res.partner', string='Contact')
    wa_id = fields.Char('WhatsApp ID', required=True, help='Format: 628123456789 (tanpa +)')
    
    message_type = fields.Selection([
        ('text', 'Text'), ('template', 'Template'), ('image', 'Image'), ('video', 'Video'),
        ('document', 'Document'), ('audio', 'Audio'), ('location', 'Location'),
        ('contact', 'Contact'), ('interactive_button', 'Reply Button'), ('interactive_list', 'List Message'),
    ], required=True, default='text')
    
    body = fields.Text('Message Body')
    preview_url = fields.Boolean('Preview URL', default=False)
    template_name = fields.Char('Template Name')
    template_language = fields.Char(default='id')
    template_components = fields.Json('Template Components')
    template_record_id = fields.Many2one('ivowaba.template', string='Template')
    
    media_url = fields.Char('Media URL')
    media_file = fields.Binary('Media File', attachment=True)
    media_filename = fields.Char('Media Filename')
    media_caption = fields.Char('Caption')
    
    latitude = fields.Float('Latitude')
    longitude = fields.Float('Longitude')
    location_name = fields.Char('Location Name')
    location_address = fields.Char('Address')
    
    interactive_buttons = fields.Json('Buttons')
    interactive_list_data = fields.Json('List Data')
    contact_vcard = fields.Text('vCard Data')
    
    status = fields.Selection([
        ('draft', 'Draft'), ('sending', 'Sending'), ('sent', 'Sent'),
        ('delivered', 'Delivered'), ('read', 'Read'), ('failed', 'Failed'),
    ], default='draft', tracking=True)
    
    api_message_id = fields.Char('API Message ID', readonly=True)
    api_conversation_id = fields.Char('API Conversation ID', readonly=True)
    pricing_category = fields.Char('Pricing Category', readonly=True)
    error_message = fields.Text('Error Message', readonly=True)
    
    sent_timestamp = fields.Datetime(readonly=True)
    delivered_timestamp = fields.Datetime(readonly=True)
    read_timestamp = fields.Datetime(readonly=True)
    direction = fields.Selection([('outbound', 'Outbound'), ('inbound', 'Inbound')], default='outbound', readonly=True)

    origin = fields.Selection([
        ('manual', 'Manual Form'),
        ('invoice', 'Invoice Action'),
        ('scheduler', 'Auto Scheduler'),
        ('chat', 'Chat Interface'),
        ('wizard', 'Wizard'),
        ('force_resend', 'Force Resend'),
        ('notification_rule', 'Notification Rule'),
    ], default='manual', string="Origin", tracking=True)

    reference = fields.Char(string="Reference Info", tracking=True, 
                            help="Contoh: Invoice #INV/2026/001 | Rule: Reminder 3D")

    conversation_id = fields.Many2one('ivowaba.conversation', string='Conversation', 
                                      compute='_compute_conversation', store=True, index=True)
    
    @api.depends('wa_id', 'config_id', 'partner_id')
    def _compute_conversation(self):
        """Auto-assign conversation berdasarkan wa_id + config.

        Penting: ivowaba.conversation.partner_id bersifat required.
        Jadi jangan create conversation jika partner belum diketahui.
        Fallback: cari partner dari ivowaba.contact berdasarkan wa_id + config.
        """
        Conversation = self.env['ivowaba.conversation']
        Contact = self.env['ivowaba.contact']

        for rec in self:
            if rec.conversation_id or not rec.wa_id or not rec.config_id:
                continue

            conv = Conversation.search([
                ('wa_id', '=', rec.wa_id),
                ('config_id', '=', rec.config_id.id)
            ], limit=1)

            if not conv:
                partner = rec.partner_id
                if not partner:
                    contact = Contact.search([
                        ('wa_id', '=', rec.wa_id),
                        ('config_id', '=', rec.config_id.id),
                        ('partner_id', '!=', False),
                    ], limit=1)
                    partner = contact.partner_id

                # Jika masih tidak ada partner, jangan paksa create conversation.
                # Ini mencegah error mandatory field Contact (partner_id).
                if not partner:
                    rec.conversation_id = False
                    continue

                conv = Conversation.create({
                    'config_id': rec.config_id.id,
                    'partner_id': partner.id,
                    'wa_id': rec.wa_id,
                })

            rec.conversation_id = conv

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('ivowaba.message') or _('New')
        return super().create(vals_list)

    def action_send(self):
        """Send message via iVoWaba API"""
        self.ensure_one()
        if self.status != 'draft':
            raise UserError(_('Message can only be sent from draft state'))
        
        if not self.origin:
            self.origin = 'manual'
        if not self.reference:
            self.reference = f"Manual Send - {self.wa_id}"
        
        api = self.env['ivowaba.api.service']
        config = self.config_id
        
        try:
            self.status = 'sending'
            result = False

            if self.message_type == 'text':
                result = api.send_text(config, self.wa_id, self.body, self.preview_url)
                
            elif self.message_type == 'template':
                # 1. Validasi record template
                if not self.template_record_id:
                    raise UserError(_('Pilih template terlebih dahulu'))
                
                # 2. Ambil template_id dari record (PENTING untuk API iVoWaba)
                tpl_id = self.template_record_id.template_id
                tpl_lang = self.template_record_id.language
                tpl_name = self.template_record_id.api_name  # optional (debug saja)

                # ✅ VALIDASI WAJIB
                if not tpl_id:
                    raise UserError(_('Template ID tidak ditemukan. Silakan sync ulang template.'))

                # ✅ DEBUG LOG
                _logger.error("🚀 MESSAGE SEND DEBUG")
                _logger.error(f"   record id    : {self.id}")
                _logger.error(f"   template_id  : {tpl_id}")
                _logger.error(f"   template_name: {tpl_name}")
                _logger.error(f"   language     : {tpl_lang}")
                
                # 3. Validasi & Parsing JSON Components
                components = self.template_components
                if isinstance(components, str):
                    try:
                        import json
                        components = json.loads(components)
                    except Exception:
                        raise UserError(_('Format JSON di Template Components tidak valid'))
                
                # 4. Validasi isi parameter (tidak boleh kosong)
                if components and len(components) > 0:
                    params = components[0].get('parameters', [])
                    for i, param in enumerate(params):
                        if param.get('type') == 'text' and not param.get('text'):
                            raise UserError(_(f'Parameter ke-{i+1} tidak boleh kosong. Silakan isi value.'))

                # 5. Kirim ke API dengan template_id
                result = api.send_template(
                    config, 
                    self.wa_id, 
                    tpl_id,      # Kirim ID, bukan nama
                    tpl_lang, 
                    components
                )

            elif self.message_type in ['image', 'video', 'document', 'audio']:
                # IVOWBA send-media-message membutuhkan public URL pada field 'link'.
                # Binary upload langsung tidak sesuai dokumentasi endpoint ini.
                if self.media_file and not self.media_url:
                    raise UserError(_('Media File binary tidak bisa langsung dikirim ke IVOWBA. Isi Media URL dengan public URL file.'))
                result = api.send_media(config, self.wa_id, self.message_type,
                                      link=self.media_url, caption=self.media_caption)
                                      
            elif self.message_type == 'location':
                result = api.send_location(config, self.wa_id, self.latitude, self.longitude,
                                         self.location_name, self.location_address)
            elif self.message_type == 'contact':
                result = api.send_contact_msg(config, self.wa_id, self.contact_vcard)
            elif self.message_type == 'interactive_button':
                btn_data = self.interactive_buttons or []
                # Support JSON object: {"header":..., "body":..., "footer":..., "buttons":[...]}
                if isinstance(btn_data, dict):
                    result = api.send_reply_button(
                        config, self.wa_id,
                        btn_data.get('body') or self.body,
                        btn_data.get('buttons') or [],
                        header=btn_data.get('header'),
                        footer=btn_data.get('footer')
                    )
                else:
                    result = api.send_reply_button(config, self.wa_id, self.body, btn_data)
            elif self.message_type == 'interactive_list':
                ld = self.interactive_list_data or {}
                result = api.send_list_msg(config, self.wa_id, ld.get('header'), ld.get('body') or self.body,
                                         ld.get('footer'), ld.get('button_text') or 'Pilih', ld.get('sections',[]))
            else:
                raise UserError(_('Unsupported message type'))

            # 6. Update status jika berhasil
            if result:
                if isinstance(result, dict) and 'messages' in result:
                    self.api_message_id = result['messages'][0].get('id')
                    self.name = self.api_message_id
                self.status = 'sent'
                self.sent_timestamp = fields.Datetime.now()
                return {
                    'type': 'ir.actions.client',
                    'tag': 'display_notification',
                    'params': {
                        'title': _('Message Sent'),
                        'message': _('Pesan berhasil dikirim ke WhatsApp'),
                        'type': 'success'
                    }
                }
            
        except Exception as e:
            self.status = 'failed'
            self.error_message = str(e)
            raise UserError(_('Failed to send: %s') % str(e))

    def update_status_from_webhook(self, status_data):
        status = status_data.get('status')
        timestamp = status_data.get('timestamp')
        status_map = {
            'sent': ('sent', 'sent_timestamp'), 'delivered': ('delivered', 'delivered_timestamp'),
            'read': ('read', 'read_timestamp'), 'failed': ('failed', None)
        }
        if status in status_map:
            new_status, ts_field = status_map[status]
            vals = {'status': new_status}
            if ts_field and timestamp:
                vals[ts_field] = datetime.fromtimestamp(int(timestamp))
            if status == 'failed' and status_data.get('errors'):
                vals['error_message'] = status_data['errors'][0].get('title', 'Unknown error')
            self.write(vals)
    
    def action_open_conversation(self):
        """Buka tampilan Conversation dari Message"""
        self.ensure_one()
        if not self.conversation_id:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {'title': 'Info', 'message': 'Pesan ini tidak terhubung ke conversation', 'type': 'warning'}
            }
        
        return {
            'type': 'ir.actions.act_window',
            'name': 'Conversation',
            'res_model': 'ivowaba.conversation',
            'view_mode': 'form',
            'res_id': self.conversation_id.id,
            'target': 'current',
        }
    
    def _prepare_template_components(self):
        """Prepare template components dengan 6 parameter untuk iPrime ISOLIR"""
        self.ensure_one()
        if self.message_type != 'template':
            return []
        
        components = self.template_components or []
        if isinstance(components, str):
            try:
                import json
                components = json.loads(components)
            except json.JSONDecodeError:
                raise UserError(_('Invalid JSON in Template Components'))
        
        if not components:
            # Auto-generate 6 parameters jika kosong
            components = [{
                "type": "body",
                "parameters": [
                    {"type": "text", "text": self.body or "ID-001"},
                    {"type": "text", "text": "Customer Name"},
                    {"type": "text", "text": "Customer Address"},
                    {"type": "text", "text": "Package Name"},
                    {"type": "text", "text": "Rp 0"},
                    {"type": "text", "text": "https://payment.link"}
                ]
            }]
        
        # Validate: pastikan ada 6 parameters
        if components and len(components[0].get('parameters', [])) < 6:
            raise UserError(_('Template iPrime ISOLIR membutuhkan 6 parameter. Ditemukan: %d') % len(components[0].get('parameters', [])))
        
        return components
    
    @api.onchange('template_record_id')
    def _onchange_template_record(self):
        if self.template_record_id:
            tpl = self.template_record_id
            
            # ✅ FIX: Gunakan field yang SUDAH ADA di model (template_name)
            self.template_name = tpl.name   
            self.template_language = tpl.language
            
            # Auto-generate components dengan placeholder
            params = [
                {"type": "text", "text": f"ISI_VALUE_{i+1}"} 
                for i in range(tpl.param_count)
            ]
            self.template_components = [{"type": "body", "parameters": params}]
