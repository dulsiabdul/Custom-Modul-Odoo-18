from odoo import models, fields, api, _
from odoo.exceptions import UserError
import secrets

class DeposteeSetupWizard(models.TransientModel):
    _name = 'depostee.setup.wizard'
    _description = 'Quick Setup Wizard'

    step = fields.Selection([('welcome','Welcome'),('api','API'),('webhook','Webhook'),('bot','Bot'),('done','Done')], default='welcome')
    base_url = fields.Char('Base URL', default='http://103.83.98.2:45557')
    app_id = fields.Char('App ID', default='test-reseller')
    app_key = fields.Char('App Key')
    webhook_mode = fields.Selection([('local','Local IP'),('public','Public Domain')], default='local')
    webhook_base = fields.Char('Webhook Base', help='e.g., http://192.168.1.10:8183')
    bot_phone = fields.Char('WhatsApp Number', help='+628xxxxxxxxxx')
    bot_name = fields.Char('Bot Name', default='Support Bot')

    def action_next(self):
        steps = ['welcome','api','webhook','bot','done']
        idx = steps.index(self.step)
        if idx < 4:
            return {'type':'ir.actions.act_window','res_model':'depostee.setup.wizard','view_mode':'form','target':'new','context':{
                'default_step': steps[idx+1], 'default_base_url': self.base_url, 'default_app_id': self.app_id,
                'default_app_key': self.app_key, 'default_webhook_mode': self.webhook_mode, 'default_webhook_base': self.webhook_base,
                'default_bot_phone': self.bot_phone, 'default_bot_name': self.bot_name}}
        return self.action_finish()

    def action_finish(self):
        self.ensure_one()
        hmac_key = self.env['depostee.config'].search([], limit=1).hmac_secret_key or secrets.token_hex(32)
        config = self.env['depostee.config'].create({
            'base_url': self.base_url, 'app_id': self.app_id, 'app_key': self.app_key,
            'hmac_secret_key': hmac_key, 'webhook_mode': self.webhook_mode, 'webhook_base': self.webhook_base,
            'state': 'active'
        })
        if self.bot_phone:
            self.env['depostee.bot'].create({
                'name': self.bot_name, 'bot_id': f"waw_{self.bot_phone.replace('+','').replace(' ','')}",
                'phone': self.bot_phone, 'app_id': self.app_id, 'app_key': self.app_key,
                'hmac_secret_key': hmac_key, 'webhook_url': config.webhook_url, 'config_id': config.id
            })
        return {'type':'ir.actions.client','tag':'display_notification','params':{'type':'success','title':_('Setup Complete'),'message':_('Provision your bot to start.')}}