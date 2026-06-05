import requests, logging
from odoo import models, fields, api, _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

class DeposteeBot(models.Model):
    _name = 'depostee.bot'
    _description = 'Depostee WhatsApp Bot'
    _inherit = ['mail.thread', 'mail.activity.mixin']

    name = fields.Char('Bot Name', required=True, tracking=True)
    bot_id = fields.Char('Bot ID', required=True, help='waw_[phone]', tracking=True)
    phone = fields.Char('Target Phone', required=True, tracking=True)
    webhook_url = fields.Char('Webhook URL', required=True)
    enabled = fields.Boolean('Active', default=True, tracking=True)
    
    gateway_id = fields.Char('Gateway ID', readonly=True, tracking=True)
    authenticated = fields.Boolean('Authenticated', readonly=True, tracking=True)
    qr_code = fields.Text('QR Code (Base64)', readonly=True)
    last_status_check = fields.Datetime('Last Status Check', readonly=True)
    
    rate_limit_sec = fields.Integer('Rate Limit (sec)', default=30)
    receipt_sync_delay = fields.Integer('Receipt Sync Delay (sec)', default=120)
    max_delivery_wait = fields.Integer('Max Delivery Wait (sec)', default=86400)
    
    config_id = fields.Many2one('depostee.config', string='Configuration')

    def _get_active_config(self):
        config = self.env['depostee.config'].search([('active', '=', True)], limit=1)
        if not config:
            raise UserError(_('⚠️ Active configuration not found. Setup in Depostee WA → Configuration.'))
        return config
    
    def _get_base_url(self):
        return self._get_active_config().base_url.rstrip('/')

    def _get_headers(self):
        config = self._get_active_config()
        return {
            'Accept': 'application/json',
            'Content-Type': 'application/json',
            'X-App-Id': config.app_id or '',
            'X-App-Key': config.app_key or '',
        }

    def action_provision(self):
        self.ensure_one()
        config = self._get_active_config()
        base_url = config.base_url.rstrip('/')
        
        payload = {
            'bot_id': self.bot_id, 
            'owner_app_id': config.app_id, 
            'driver_type': 'whatsappw', 
            'enabled': self.enabled,
            'config': {
                'phone': self.phone, 
                'webhook_url': self.webhook_url, 
                'hmac_secret_key': config.hmac_secret_key,
                'rate_limit_sec': self.rate_limit_sec, 
                'receipt_sync_delay': self.receipt_sync_delay, 
                'max_delivery_wait': self.max_delivery_wait
            }
        }
        try:
            resp = requests.post(f'{base_url}/admin/bots', json=payload, headers=self._get_headers(), timeout=15)
            resp.raise_for_status()
            self.gateway_id = resp.json().get('gateway_id')
            self.message_post(body=_('✅ Provisioned. Gateway: %s') % self.gateway_id, message_type='notification')
        except Exception as e:
            raise UserError(_('Provision failed: %s') % str(e))

    def action_check_status(self):
        self.ensure_one()
        base_url = self._get_base_url()
        if not base_url: raise UserError(_('Set Base URL in Depostee WA → Configuration'))
        
        try:
            resp = requests.get(f'{base_url}/api/v1/bot/{self.bot_id}/control/status', headers=self._get_headers(), timeout=15)
            resp.raise_for_status()
            data = resp.json()
            self.authenticated = data.get('authenticated', False)
            if data.get('gateway_id'): self.gateway_id = data.get('gateway_id')
            if data.get('qr'): self.qr_code = data.get('qr')
            self.last_status_check = fields.Datetime.now()
            
            msg = _('✅ Authenticated.') if self.authenticated else _(' Awaiting pairing. Scan QR.')
            self.message_post(body=msg, message_type='notification')
        except Exception as e:
            raise UserError(_('Status check failed: %s') % str(e))

    def send_message(self, phone, message):
        self.ensure_one()
        base_url = self._get_base_url()
        url = f"{base_url}/api/v1/bot/{self.bot_id}/control/send"
        
        payload = {
            'to': phone.strip().replace(' ', '').replace('-', ''),
            'message': message
        }
        headers = self._get_headers()
        
        try:
            response = requests.post(url, json=payload, headers=headers, timeout=30)
            response.raise_for_status()
            msg_id = response.json().get('msg_id')
            if not msg_id:
                raise UserError(_('API returned success but no msg_id.'))
            return msg_id
            
        except requests.exceptions.HTTPError as e:
            raise UserError(_('❌ Depostee API Error %s: %s') % (response.status_code, response.text))
        except requests.exceptions.RequestException as e:
            raise UserError(_('❌ Network/Request Error: %s') % str(e))