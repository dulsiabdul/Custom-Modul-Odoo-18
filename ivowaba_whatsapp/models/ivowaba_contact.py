from odoo import models, fields, api, _
from odoo.exceptions import UserError
import logging
import re

_logger = logging.getLogger(__name__)

class IvowabaContact(models.Model):
    _name = 'ivowaba.contact'
    _description = 'iVoWaba WhatsApp Contact'

    name = fields.Char('Contact Name', store=True)
    config_id = fields.Many2one('ivowaba.config', required=True, ondelete='cascade')
    partner_id = fields.Many2one('res.partner', string='Linked Partner', required=True)
    wa_id = fields.Char('WhatsApp No', store=True, required=True)
    is_valid = fields.Boolean('Valid on WhatsApp', default=False)
    is_blocked = fields.Boolean('Blocked', default=False)
    profile_name = fields.Char('Profile Name')

    def action_check(self):
        api = self.env['ivowaba.api.service']
        for rec in self:
            res = api.check_contacts(rec.config_id, [rec.wa_id])
            if res and 'contacts' in res:
                for c in res['contacts']:
                    if c.get('input') == rec.wa_id:
                        rec.is_valid = c.get('status', '').lower() in ['valid', 'exists']
                        rec.profile_name = c.get('profile', {}).get('name', '')
                        break

    def action_block(self):
        api = self.env['ivowaba.api.service']
        for rec in self:
            api.block_contact(rec.config_id, rec.wa_id)
            rec.is_blocked = True

    def action_unblock(self):
        api = self.env['ivowaba.api.service']
        for rec in self:
            api.unblock_contact(rec.config_id, rec.wa_id)
            rec.is_blocked = False
    
    def _format_wa(self, number):
        if not number:
            return False

        # Ambil hanya angka
        number = re.sub(r'\D', '', number)

        # Convert 08 → 628
        if number.startswith('08'):
            number = '628' + number[2:]

        # Convert 8xxxx → 628xxxx (kadang user input tanpa 0)
        elif number.startswith('8'):
            number = '62' + number

        # Validasi minimal panjang
        if len(number) < 10:
            return False

        return number
    
    @api.onchange('partner_id')
    def _onchange_partner(self):
        _logger.warning("ONCHANGE TRIGGERED")

        for rec in self:
            if rec.partner_id:
                raw = rec.partner_id.mobile or rec.partner_id.phone

                rec.name = rec.partner_id.name
                rec.wa_id = rec._format_wa(raw)
                rec.profile_name = rec.partner_id.name