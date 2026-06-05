from odoo import models, fields, api, _
from odoo.exceptions import UserError
import requests
import logging
import secrets
import string

_logger = logging.getLogger(__name__)

class DeposteeConfig(models.Model):
    _name = 'depostee.config'
    _description = 'Depostee Global Configuration'
    _inherit = ['mail.thread']

    name = fields.Char('Configuration Name', default='Depostee Production Config')
    base_url = fields.Char('Depostee Base URL', required=True, tracking=True,
                          help='e.g., http://103.83.98.2:45557')
    app_id = fields.Char('X-App-Id', required=True, tracking=True)
    app_key = fields.Char('X-App-Key', required=True, groups='base.group_system', tracking=True)
    
    webhook_mode = fields.Selection([
        ('local', 'Local Network (IP:Port)'),
        ('public', 'Public Domain/HTTPS'),
    ], default='local', required=True, tracking=True)
    webhook_base = fields.Char('Webhook Base URL', tracking=True,
                              help='Base URL Odoo tanpa path, misal: http://192.168.1.100:8183')
    webhook_url = fields.Char('Full Webhook URL', compute='_compute_webhook_url', store=True, tracking=True)
    
    hmac_secret_key = fields.Char(
        'HMAC Secret Key', 
        groups='base.group_system', 
        tracking=True,
        readonly=False,
        copy=False
    )
    default_rate_limit = fields.Integer('Default Rate Limit (sec)', default=30)
    webhook_timeout = fields.Integer('Webhook Timeout (sec)', default=30)
    
    state = fields.Selection([
        ('draft', 'Not Configured'),
        ('testing', 'Testing Connection'),
        ('active', 'Active'),
        ('error', 'Error')
    ], default='draft', tracking=True)

    active = fields.Boolean('Active', default=True, tracking=True)
    active_bot_count = fields.Integer('Active Bots', compute='_compute_stats')

    @api.model
    def _generate_hmac_key(self, length=32):
        """Generate cryptographically secure HMAC secret key"""
        alphabet = string.ascii_letters + string.digits + '!@#$%^&*'
        return ''.join(secrets.choice(alphabet) for _ in range(length))
    
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('hmac_secret_key'):
                vals['hmac_secret_key'] = self._generate_hmac_key()
        return super().create(vals_list)
    
    def action_regenerate_hmac_key(self):
        self.ensure_one()
        self.hmac_secret_key = self._generate_hmac_key()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'title': _('Key Regenerated'),
                'message': _('HMAC Secret Key has been regenerated. Update this key in Depostee Engine webhook config.'),
                'sticky': True,  # Sticky biar user baca
            }
        }
    
    @api.depends()
    def _compute_stats(self):
        for rec in self:
            rec.active_bot_count = self.env['depostee.bot'].search_count([('authenticated', '=', True)])

    @api.depends('webhook_base')
    def _compute_webhook_url(self):
        for rec in self:
            if rec.webhook_base:
                rec.webhook_url = f"{rec.webhook_base.rstrip('/')}/depostee/webhook"
            else:
                rec.webhook_url = False

    def action_test_connection(self):
        """Test connection to Depostee Engine (Generic Reachability Check)"""
        self.ensure_one()
        try:
            url = self.base_url.rstrip('/')
            _logger.info("Testing connection to: %s", url)
            
            resp = requests.get(url, timeout=10)
            
            self.state = 'active'
            self.message_post(
                body=_('✅ Server reachable! (Status: %s)') % resp.status_code, 
                message_type='notification'
            )
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'type': 'success',
                    'title': _('Connection OK'),
                    'message': _('Depostee Engine is reachable. Proceed to Bot setup.'),
                    'sticky': False,
                }
            }
            
        except requests.exceptions.ConnectionError:
            self.state = 'error'
            raise UserError(_('Connection failed: Cannot reach server. Check IP/Firewall.'))
        except requests.exceptions.Timeout:
            self.state = 'error'
            raise UserError(_('Connection failed: Request timed out.'))
        except Exception as e:
            self.state = 'error'
            raise UserError(_('Test failed: %s') % str(e))