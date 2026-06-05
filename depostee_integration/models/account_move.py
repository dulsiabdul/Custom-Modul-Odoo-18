from odoo import models, fields, api

class AccountMove(models.Model):
    _inherit = 'account.move'

    def action_open_wa_wizard(self):
        self.ensure_one()
        phone = self.partner_id.mobile or self.partner_id.phone or ''
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'depostee.wizard.send.wa',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_res_model': self._name,
                'default_res_id': self.id,
                'default_phone_to': phone,
            }
        }