from odoo import models, fields, api

class IvowabaBroadcast(models.Model):
    _name = 'ivowaba.broadcast'
    _description = 'WhatsApp Broadcast'

    name = fields.Char(required=True)

    state = fields.Selection([
        ('draft', 'Draft'),
        ('sending', 'Sending'),
        ('sent', 'Sent'),
    ], default='draft')

    template_id = fields.Many2one('ivowaba.template', required=True)

    # ✅ GANTI KE SINI
    contact_ids = fields.Many2many('ivowaba.contact', string='Recipients')

    total = fields.Integer(compute='_compute_total')

    @api.depends('contact_ids')
    def _compute_total(self):
        for rec in self:
            rec.total = len(rec.contact_ids)

    def action_send(self):
        api = self.env['ivowaba.api.service']

        for rec in self:
            rec.state = 'sending'

            for contact in rec.contact_ids:
                # ✅ FILTER PENTING
                if not contact.wa_id:
                    continue
                if not contact.is_valid:
                    continue
                if contact.is_blocked:
                    continue

                # 🔥 LOG DEBUG
                _logger = self.env['ir.logging']
                
                self.env['ivowaba.message'].create({
                    'config_id': contact.config_id.id,
                    'wa_id': contact.wa_id,
                    'message_type': 'template',
                    'template_record_id': rec.template_id.id,
                }).action_send()

            rec.state = 'sent'