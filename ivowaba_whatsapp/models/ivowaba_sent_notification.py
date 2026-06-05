from odoo import models, fields

class IvowabaSentNotification(models.Model):
    _name = 'ivowaba.sent.notification'
    _description = 'WhatsApp Sent Notification Log'
    _rec_name = 'invoice_id'
    _order = 'sent_date desc'

    invoice_id = fields.Many2one('account.move', required=True, ondelete='cascade')
    rule_id = fields.Many2one('ivowaba.notification.rule', required=True, ondelete='cascade')
    sent_date = fields.Datetime(default=lambda self: fields.Datetime.now())
    status = fields.Char()