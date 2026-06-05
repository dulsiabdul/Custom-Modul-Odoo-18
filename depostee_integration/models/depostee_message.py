from odoo import models, fields, api

class DeposteeMessage(models.Model):
    _name = 'depostee.message'
    _description = 'Depostee Message Tracker'
    _order = 'create_date desc'

    bot_id = fields.Many2one('depostee.bot', required=True, ondelete='cascade')
    depostee_msg_id = fields.Char('Depostee ID', index=True)
    direction = fields.Selection([('outbound', 'Outbound'), ('inbound', 'Inbound')], required=True)
    phone = fields.Char('Phone', required=True)
    partner_id = fields.Many2one('res.partner', ondelete='set null')
    content = fields.Text('Content')
    status = fields.Selection([('queued','Queued'),('sent','Sent'),('delivered','Delivered'),('read','Read'),('error','Error')], default='queued')
    
    sent_at = fields.Datetime('Sent At')
    delivered_at = fields.Datetime('Delivered At')
    read_at = fields.Datetime('Read At')
    error_reason = fields.Text('Error Reason')
    
    @api.model_create_multi
    def create(self, vals_list):
        for v in vals_list:
            if v.get('phone'):
                p = self.env['res.partner'].search(['|', ('phone','=',v['phone']), ('mobile','=',v['phone'])], limit=1)
                if p: v['partner_id'] = p.id
        return super().create(vals_list)