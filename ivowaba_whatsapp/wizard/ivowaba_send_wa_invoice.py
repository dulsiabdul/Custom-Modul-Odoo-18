from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError
import logging
import re

class IvowabaSendWaWizard(models.TransientModel):
    _name = 'ivowaba.send.wa.wizard'

    move_id = fields.Many2one('account.move', required=True)

    template_id = fields.Many2one(
        'ivowaba.template',
        required=True
    )

    @api.onchange('move_id')
    def _onchange_move_id(self):
        if self.move_id:
            return {
                'domain': {
                    'template_id': [
                        ('config_id.company_id', '=', self.move_id.company_id.id)
                    ]
                }
            }
    
    def action_send(self):
        self.ensure_one()

        if not self.template_id:
            raise UserError("Template wajib dipilih")

        self.move_id.action_send_whatsapp(
            template_id=self.template_id.id
        )

        return {'type': 'ir.actions.act_window_close'}