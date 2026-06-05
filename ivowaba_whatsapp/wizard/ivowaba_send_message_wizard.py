from odoo import models, fields, api, _
from odoo.exceptions import ValidationError

class IvowabaSendMessageWizard(models.TransientModel):
    _name = 'ivowaba.send.message.wizard'
    _description = 'Send WhatsApp Message'

    config_id = fields.Many2one('ivowaba.config', required=True, default=lambda self: self.env['ivowaba.config'].search([], limit=1))
    partner_id = fields.Many2one('res.partner', required=True)
    wa_id = fields.Char('WhatsApp ID', required=True)
    message_type = fields.Selection([('text', 'Text'), ('template', 'Template'), ('image', 'Image'), ('document', 'Document'), ('location', 'Location')], default='text', required=True)
    body = fields.Text('Message')
    preview_url = fields.Boolean('Preview URL')
    template_id = fields.Many2one('ivowaba.template', string='Template')
    media_file = fields.Binary('Attach File')
    media_filename = fields.Char('Filename')
    media_url = fields.Char('Media Public URL')
    template_components = fields.Json('Template Components')
    media_caption = fields.Char('Caption')
    latitude = fields.Float('Latitude')
    longitude = fields.Float('Longitude')
    location_name = fields.Char('Location Name')

    @api.onchange('partner_id')
    def _onchange_partner(self):
        if self.partner_id:
            phone = self.partner_id.mobile or self.partner_id.phone or ''
            phone = phone.replace(' ', '').replace('-', '').replace('.', '')
            if phone.startswith('0'): phone = '+62' + phone[1:]
            elif not phone.startswith('+'): phone = '+' + phone
            self.wa_id = phone.lstrip('+')


    @api.onchange('template_id', 'partner_id')
    def _onchange_template_id(self):
        if self.template_id and self.partner_id:
            self.template_components = self.template_id._prepare_default_components(self.partner_id)

    def action_send_message(self):
        self.ensure_one()
        if self.message_type == 'text' and not self.body: raise ValidationError(_('Message body is required'))
        if self.message_type in ['image', 'document'] and not self.media_url: raise ValidationError(_('Media Public URL is required by IVOWBA API'))
        if self.message_type == 'location' and not (self.latitude and self.longitude): raise ValidationError(_('Coordinates required'))
        
        vals = {
            'config_id': self.config_id.id, 'partner_id': self.partner_id.id, 'wa_id': self.wa_id,
            'message_type': self.message_type, 'body': self.body, 'preview_url': self.preview_url,
            'media_file': self.media_file, 'media_filename': self.media_filename, 'media_url': self.media_url, 'media_caption': self.media_caption,
            'latitude': self.latitude, 'longitude': self.longitude, 'location_name': self.location_name,
        }
        if self.message_type == 'template':
            if not self.template_id:
                raise ValidationError(_('Template is required'))
            vals['template_record_id'] = self.template_id.id
            vals['template_components'] = self.template_components or self.template_id._prepare_default_components(self.partner_id)
        msg = self.env['ivowaba.message'].create(vals)
        msg.action_send()
        return {'type': 'ir.actions.act_window_close'}