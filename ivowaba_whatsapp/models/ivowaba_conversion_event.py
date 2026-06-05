from odoo import models, fields, api, _
from odoo.exceptions import UserError
import time
import json


class IvowabaConversionEvent(models.Model):
    _name = 'ivowaba.conversion.event'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _description = 'iVoWaba Conversion Event'
    _order = 'create_date desc'

    name = fields.Char(default=lambda self: _('New'), readonly=True, copy=False)
    config_id = fields.Many2one('ivowaba.config', required=True, ondelete='cascade')
    partner_id = fields.Many2one('res.partner', string='Contact')
    event_name = fields.Selection([
        ('Purchase', 'Purchase'),
        ('LeadSubmitted', 'Lead Submitted'),
        ('InitiateCheckout', 'Initiate Checkout'),
        ('AddToCart', 'Add To Cart'),
        ('ViewContent', 'View Content'),
        ('OrderCreated', 'Order Created'),
        ('OrderShipped', 'Order Shipped'),
        ('OrderDelivered', 'Order Delivered'),
        ('OrderCanceled', 'Order Canceled'),
        ('OrderReturned', 'Order Returned'),
        ('CartAbandoned', 'Cart Abandoned'),
        ('QualifiedLead', 'Qualified Lead'),
        ('RatingProvided', 'Rating Provided'),
        ('ReviewProvided', 'Review Provided'),
    ], required=True, tracking=True)
    event_time = fields.Integer(default=lambda self: int(time.time()), required=True)
    external_id = fields.Char()
    value = fields.Float()
    currency = fields.Char(default='idr')
    custom_data_json = fields.Json(string='Custom Data')
    user_data_json = fields.Json(string='User Data')
    state = fields.Selection([
        ('draft', 'Draft'),
        ('sent', 'Sent'),
        ('failed', 'Failed'),
    ], default='draft', tracking=True)
    response = fields.Text(readonly=True)
    error_message = fields.Text(readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('ivowaba.conversion.event') or _('New')
        return super().create(vals_list)

    def _prepare_user_data(self):
        self.ensure_one()
        user_data = self.user_data_json or {}
        partner = self.partner_id
        if partner:
            phone = partner.mobile or partner.phone
            if phone and not user_data.get('ph'):
                user_data['ph'] = phone
            if partner.email and not user_data.get('em'):
                user_data['em'] = partner.email
            if partner.name and not user_data.get('fn'):
                user_data['fn'] = partner.name
            if not user_data.get('external_id'):
                user_data['external_id'] = str(partner.id)
        return user_data

    def _prepare_custom_data(self):
        self.ensure_one()
        custom_data = self.custom_data_json or {}
        if self.value and not custom_data.get('value'):
            custom_data['value'] = self.value
        if self.currency and not custom_data.get('currency'):
            custom_data['currency'] = self.currency.lower()
        return custom_data

    def action_send(self):
        api = self.env['ivowaba.api.service']
        for rec in self:
            try:
                result = api.send_conversion_event(
                    rec.config_id,
                    rec.event_name,
                    rec.event_time or int(time.time()),
                    external_id=rec.external_id,
                    custom_data=rec._prepare_custom_data(),
                    user_data=rec._prepare_user_data(),
                )
                rec.write({
                    'state': 'sent',
                    'response': json.dumps(result, indent=2) if isinstance(result, (dict, list)) else str(result),
                    'error_message': False,
                })
            except Exception as e:
                rec.write({'state': 'failed', 'error_message': str(e)})
                raise UserError(_('Failed to send conversion event: %s') % str(e))
