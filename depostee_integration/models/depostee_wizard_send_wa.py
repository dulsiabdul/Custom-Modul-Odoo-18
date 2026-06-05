from odoo import models, fields, api, _
import re

class DeposteeWizardSendWa(models.TransientModel):
    _name = 'depostee.wizard.send.wa'
    _description = 'Send WhatsApp via Template'

    res_model = fields.Char('Target Model', readonly=True)
    res_id = fields.Integer('Target Record ID', readonly=True)
    template_id = fields.Many2one('depostee.template', string='Template', domain="[]")
    bot_id = fields.Many2one(
        'depostee.bot', 
        string='Sender Number', 
        required=True, 
        domain="[('authenticated', '=', True)]",
        help="Pilih nomor pengirim WhatsApp"
    )
    
    phone_to = fields.Char('Phone Number', required=True)
    
    message_preview = fields.Text(
        'Preview Message', 
        compute='_compute_message_preview',
        readonly=True,
        store=False
    )

    @api.depends('template_id', 'res_model', 'res_id')
    def _compute_message_preview(self):
        """Compute message preview dynamically"""
        for wizard in self:
            if wizard.template_id and wizard.res_model and wizard.res_id:
                try:
                    record = wizard.env[wizard.res_model].browse(wizard.res_id)
                    wizard.message_preview = wizard.template_id.render_template(record)
                except Exception as e:
                    wizard.message_preview = f"❌ Error rendering: {str(e)}"
            else:
                wizard.message_preview = ''

    @api.onchange('template_id')
    def _onchange_template_render(self):
        """Auto-fill phone number when template is selected"""
        if self.template_id and self.res_model and self.res_id:
            # Phone will be auto-filled
            record = self.env[self.res_model].browse(self.res_id)
            if hasattr(record, 'partner_id'):
                phone = record.partner_id.mobile or record.partner_id.phone or ''
                self.phone_to = self._clean_phone_number(phone)

    def _clean_phone_number(self, phone):
        """Clean phone number format"""
        if not phone:
            return ''
        has_plus = phone.strip().startswith('+')
        cleaned = re.sub(r'[^\d]', '', phone)
        return '+' + cleaned if has_plus else cleaned

    def action_send(self):
        self.ensure_one()
        
        # Clean phone number
        if self.phone_to:
            self.phone_to = self._clean_phone_number(self.phone_to)
        
        # Re-compute preview
        if not self.message_preview and self.template_id and self.res_model and self.res_id:
            record = self.env[self.res_model].browse(self.res_id)
            self.message_preview = self.template_id.render_template(record)
        
        # Validation
        if not self.bot_id or not self.phone_to or not self.message_preview:
            return {'type': 'ir.actions.client', 'tag': 'display_notification', 
                    'params': {'type': 'warning', 'message': _('Missing data'), 'sticky': False}}
        
        try:
            # Send via Depostee API
            msg_id = self.bot_id.send_message(self.phone_to, self.message_preview)
            
            self.env['depostee.message'].sudo().create({
                'bot_id': self.bot_id.id,
                'depostee_msg_id': msg_id,
                'direction': 'outbound',
                'phone': self.phone_to,
                'content': self.message_preview,
                'status': 'queued',
            })
            
            return {'type': 'ir.actions.act_window_close'}
        except Exception as e:
            return {'type': 'ir.actions.client', 'tag': 'display_notification', 
                    'params': {'type': 'danger', 'message': _('❌ Failed: %s') % str(e), 'sticky': True}}