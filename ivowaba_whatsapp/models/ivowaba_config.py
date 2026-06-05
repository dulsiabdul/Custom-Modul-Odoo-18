from odoo import models, fields, api, _
from odoo.exceptions import ValidationError
import requests
import logging

_logger = logging.getLogger(__name__)


class IvowabaConfig(models.Model):
    _name = 'ivowaba.config'
    _description = 'iVoWaba WhatsApp Configuration'

    # ======================
    # CORE
    # ======================
    name = fields.Char('Instance Name', required=True, default='Default')
    api_key = fields.Char(required=True)
    base_url = fields.Char(default='https://waba.ivosights.com', required=True)
    is_sandbox = fields.Boolean(default=False)
    active = fields.Boolean(default=True)

    # ======================
    # COMPANY
    # ======================
    company_id = fields.Many2one(
        'res.company',
        required=True,
        index=True,
        ondelete='cascade',
        default=lambda self: self.env.company
    )

    _sql_constraints = [
        ('uniq_company', 'unique(company_id)', 'Satu company hanya boleh 1 config!')
    ]

    # ======================
    # COMPUTED
    # ======================
    webhook_url = fields.Char(compute='_compute_webhook_url', readonly=True)

    connection_status = fields.Selection([
        ('connected', 'Connected'),
        ('disconnected', 'Disconnected'),
        ('error', 'Error')
    ], default='disconnected', readonly=True)

    last_sync = fields.Datetime(readonly=True)

    @api.depends()
    def _compute_webhook_url(self):
        base = self.env['ir.config_parameter'].sudo().get_param('web.base.url')

        for rec in self:
            rec.webhook_url = (
                f"{base}/ivowaba/webhook/{rec.id}" if base else ''
            )

    # ======================
    # HELPERS
    # ======================
    def _get_headers(self):
        self.ensure_one()
        return {
            'X-API-KEY': self.api_key,
            'Content-Type': 'application/json',
            'Accept': 'application/json'
        }

    def _get_url(self, path):
        self.ensure_one()

        prefix = '/sandbox' if self.is_sandbox and not path.startswith('/sandbox') else ''
        return f"{self.base_url.rstrip('/')}{prefix}{path}"

    # ======================
    # ACTION
    # ======================
    def action_test_connection(self):
        self.ensure_one()

        try:
            resp = requests.get(
                self._get_url('/api/v1/countries'),
                headers=self._get_headers(),
                timeout=10
            )

            if resp.status_code == 200:
                self.write({
                    'connection_status': 'connected',
                    'last_sync': fields.Datetime.now()
                })

                return {
                    'type': 'ir.actions.client',
                    'tag': 'display_notification',
                    'params': {
                        'title': _('Success'),
                        'message': _('Terhubung ke iVoWaba API'),
                        'type': 'success',
                        'sticky': False
                    }
                }

            self.write({'connection_status': 'error'})
            raise ValidationError(f"API Error: {resp.status_code} - {resp.text}")

        except Exception as e:
            self.write({'connection_status': 'error'})
            _logger.exception("iVoWaba connection error")
            raise ValidationError(f"Koneksi gagal: {str(e)}")