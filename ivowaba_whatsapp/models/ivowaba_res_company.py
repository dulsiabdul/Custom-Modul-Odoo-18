from odoo import models, fields

class ResCompany(models.Model):
    _inherit = 'res.company'

    ivowaba_config_id = fields.Many2one(
        'ivowaba.config',
        string='iVoWaba Config'
    )