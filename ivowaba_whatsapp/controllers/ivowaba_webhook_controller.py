from odoo import http
from odoo.http import request
import logging
import json 

_logger = logging.getLogger(__name__)

class IvowabaWebhookController(http.Controller):
    @http.route('/ivowaba/webhook/<int:config_id>', type='http', auth='none', csrf=False, methods=['POST'])
    def handle_webhook(self, config_id, **kwargs):
        try:
            payload = request.jsonrequest or request.httprequest.get_json() or kwargs

            _logger.info(f"📥 Webhook hit | Config ID: {config_id}")
            _logger.debug(json.dumps(payload, indent=2, ensure_ascii=False))

            try:
                _logger.error(json.dumps(payload, indent=2))
            except Exception:
                _logger.error(payload)

            if not payload or payload == {}:
                return {'status': 'error', 'message': 'Empty payload'}
            
            result = request.env['ivowaba.webhook'].sudo().process_payload(
                config_id,
                payload
            )
            return result
            
        except Exception as e:
            _logger.exception("Webhook endpoint error")
            return {'status': 'error', 'message': str(e)}