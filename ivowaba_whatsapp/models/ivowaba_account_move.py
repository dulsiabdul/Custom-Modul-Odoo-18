from odoo import models, fields, api, _
from odoo.exceptions import UserError
import logging
import re
import json 

_logger = logging.getLogger(__name__)

class AccountMove(models.Model):
    _inherit = 'account.move'

    wa_sent = fields.Boolean(default=False)
    wa_last_sent = fields.Datetime()

    sent_notification_ids = fields.One2many('ivowaba.sent.notification', 'invoice_id', string="Notification Logs")

    # =========================
    # OPEN WIZARD
    # =========================
    def action_open_wa_wizard(self):
        self.ensure_one()

        if self.move_type not in ('out_invoice', 'in_invoice'):
            raise UserError(_("Action ini hanya tersedia untuk Customer Invoice dan Vendor Bill."))
        if self.state != 'posted':
            raise UserError(_("Dokumen harus dalam status Posted terlebih dahulu."))

        return {
            'type': 'ir.actions.act_window',
            'name': 'Send WhatsApp',
            'res_model': 'ivowaba.send.wa.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_move_id': self.id,
                'default_move_type': self.move_type,
            }
        }

    # =========================
    # CORE SEND LOGIC
    # =========================
    def action_send_whatsapp(self, template_id=None, origin='invoice', reference=None):
        self.ensure_one()

        if self.move_type not in ('out_invoice', 'in_invoice'):
            raise UserError(_("Pengiriman WA hanya support Customer Invoice dan Vendor Bill."))
        if self.state != 'posted':
            raise UserError(_("Dokumen harus Posted sebelum dikirim via WhatsApp."))

        template = self.env['ivowaba.template'].browse(template_id) if template_id else self.env['ivowaba.template'].search([
            ('config_id.company_id', '=', self.company_id.id),
            ('status', '=', 'approved')
        ], limit=1)

        if not template:
            raise UserError("Template tidak ditemukan")

        raw_phone = self.partner_id.mobile or self.partner_id.phone or ''
        if not raw_phone:
            raise UserError("Nomor WhatsApp tidak ditemukan")

        wa = re.sub(r'\D', '', raw_phone)
        if wa.startswith('0'):
            wa = '62' + wa[1:]
        elif not wa.startswith('62'):
            wa = '62' + wa
        if len(wa) < 10:
            raise UserError(_("Format nomor WhatsApp tidak valid."))

        config = self.env['ivowaba.config'].search([
            ('company_id', '=', self.company_id.id),
            ('active', '=', True)
        ], order='id desc', limit=1)

        if not config:
            raise UserError("Konfigurasi WhatsApp belum aktif")

        try:
            components = template.generate_components(self)
        except Exception as e:
            _logger.error(f"Failed to generate components for {self.name}: {e}")
            raise UserError(_("Gagal generate template components: %s") % str(e))
        

        if not components:
            components = [{"type": "body", "parameters": []}]
        elif not components[0].get('parameters'):
            components[0]['parameters'] = []
        
        try:
            msg = self.env['ivowaba.message'].create({
                'config_id': config.id,
                'wa_id': wa,
                'partner_id': self.partner_id.id,
                'message_type': 'template',
                'template_record_id': template.id,
                'template_components': json.dumps(components),
                'direction': 'outbound',
                'status': 'draft',
                'origin': origin,
                'reference': reference or f"{self.move_type}: {self.name}"
            })
        
            msg.action_send()

            self.write({'wa_sent': True, 'wa_last_sent': fields.Datetime.now()})
            _logger.info(f"✅ WA sent for {self.name} to {wa}")
            return True
        
        except Exception as e:
            _logger.error(f"❌ Failed to send WA for {self.name}: {e}")
            raise UserError(_("Gagal mengirim WhatsApp: %s") % str(e))
        
    def action_force_resend_whatsapp(self):
        """Kirim ulang WA manual, bypass anti-duplikat"""
        self.ensure_one()
        
        if self.move_type not in ('out_invoice', 'in_invoice'):
            raise UserError(_("Force resend hanya untuk Invoice & Vendor Bill."))
        
        # Ambil rule aktif pertama untuk perusahaan ini
        rule = self.env['ivowaba.notification.rule'].search([
            ('active', '=', True),
            ('company_id', '=', self.company_id.id)
        ], limit=1)
        
        if not rule:
            raise UserError("Tidak ada Notification Rule aktif untuk perusahaan ini.")
        
        config = self.env['ivowaba.config'].search([
            ('company_id', '=', self.company_id.id),
            ('active', '=', True)
        ], limit=1)
        if not config:
            raise UserError("Konfigurasi WhatsApp belum aktif.")
        
        # Bersihkan nomor WA
        
        raw_phone = self.partner_id.mobile or self.partner_id.phone or ''
        wa = re.sub(r'\D', '', raw_phone)
        wa = ('62' + wa[1:]) if wa.startswith('0') else wa
        
        # Generate components dinamis
        try:
            components = rule.template_id.generate_components(self)
        except Exception:
            components = [{"type": "body", "parameters": []}]

        msg = self.env['ivowaba.message'].create({
            'config_id': config.id,
            'wa_id': wa,
            'partner_id': self.partner_id.id,
            'message_type': 'template',
            'template_record_id': rule.template_id.id,
            'template_components': json.dumps(components),
            'direction': 'outbound',
            'status': 'draft',
            'origin': 'force_resend',
            'reference': f"Force Resend: {self.name}"
        })
        
        msg.action_send()
        
        # Catat log sebagai "resend"
        self.env['ivowaba.sent.notification'].create({
            'invoice_id': self.id,
            'rule_id': rule.id,
            'sent_date': fields.Datetime.now(),
            'status': 'force_resend'
        })
        
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Sukses', 
                'message': 'Pesan WA berhasil dikirim ulang.', 
                'type': 'success'
            }
        }