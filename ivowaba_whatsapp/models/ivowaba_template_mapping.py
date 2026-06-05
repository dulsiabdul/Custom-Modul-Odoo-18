from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError
import logging
import re


class IvowabaTemplateMapping(models.Model):
    _name = 'ivowaba.template.mapping'
    _order = 'sequence'

    template_id = fields.Many2one('ivowaba.template', required=True, ondelete='cascade')
    model_name = fields.Char(required=True)
    sequence = fields.Integer(default=10)

    field_id = fields.Many2one('ir.model.fields', string="Odoo Field", 
                               domain="[('model', '=', model_name)]")
    
    field_path = fields.Char(
        string="Field Path",
        required=True,
        help="contoh: partner_id.street|partner_id.street2"
    )

    static_value = fields.Char()
    fallback_text = fields.Char(default='-')

    @api.onchange('model_name')
    def _onchange_model_name(self):
        if self.model_name:
            return {'domain': {'field_id': [('model', '=', self.model_name)]}}