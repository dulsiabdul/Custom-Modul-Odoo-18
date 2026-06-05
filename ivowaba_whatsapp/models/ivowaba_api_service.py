from odoo import models, api, _
from odoo.exceptions import UserError
import requests
import logging
import re
import json

_logger = logging.getLogger(__name__)

class IvowabaApiService(models.AbstractModel):
    _name = 'ivowaba.api.service'
    _description = 'iVoWaba API Service'

    def _request(self, config, method, path, data=None, files=None, params=None):
        headers = config._get_headers()
        url = config._get_url(path)
        try:
            if method == 'GET':
                resp = requests.get(url, headers=headers, params=params, timeout=30)
            elif method == 'POST':
                if files:
                    headers.pop('Content-Type', None)
                    resp = requests.post(url, headers={'X-API-KEY': config.api_key}, data=data, files=files, timeout=30)
                else:
                    resp = requests.post(url, headers=headers, json=data, timeout=30)
            elif method == 'PATCH':
                resp = requests.patch(url, headers=headers, json=data, timeout=30)
            else:
                raise ValueError(f"Method {method} not supported")
            
            if resp.status_code in [200, 201, 204]:
                return resp.json() if resp.content else True
            _logger.error(f"API Error {resp.status_code}: {resp.text}")
            raise UserError(f"iVoWaba API Error: {resp.status_code}")
        except requests.exceptions.Timeout:
            raise UserError(_("Timeout connecting to iVoWaba API"))
        except Exception as e:
            _logger.exception("API request failed")
            raise UserError(f"Error: {str(e)}")

    # CONTACTS
    def check_contacts(self, config, phone_numbers):
        return self._request(config, 'POST', '/api/v1/contacts/check', data={'contacts': phone_numbers})

    def block_contact(self, config, wa_id):
        return self._request(config, 'POST', '/api/v1/contacts/block', data={'wa_id': wa_id})

    def unblock_contact(self, config, wa_id):
        return self._request(config, 'POST', '/api/v1/contacts/unblock', data={'wa_id': wa_id})

    def list_blocked(self, config):
        return self._request(config, 'GET', '/api/v1/contacts/list-blocked')

    # MESSAGES
    def send_text(self, config, wa_id, text, preview_url=False):
        return self._request(config, 'POST', '/api/v1/messages/send-text-message', 
                           data={'wa_id': wa_id, 'text': text, 'preview_url': preview_url})

    def send_template(self, config, wa_id, template_id, language='id', components=None):
        """Kirim template: POST /api/v1/messages/send-template-message"""

        if not template_id:
            raise UserError(_("Template ID kosong! Tidak bisa kirim template."))

        data = {
            'wa_id': wa_id,
            'template_id': template_id,   # ✅ FIX WAJIB
            'language': language
        }

        # Validasi components
        if components:
            if isinstance(components, str):
                components = json.loads(components)
            data['components'] = components
        else:
            data['components'] = [{"type": "body", "parameters": []}]

        # ✅ DEBUG LOG (PENTING)
        _logger.error("🚀 SEND TEMPLATE DEBUG")
        _logger.error(f"   wa_id        : {wa_id}")
        _logger.error(f"   template_id  : {template_id}")
        _logger.error(f"   language     : {language}")
        _logger.error(f"   components   : {json.dumps(data['components'], indent=2)}")

        headers = config._get_headers()
        url = config._get_url('/api/v1/messages/send-template-message')

        try:
            resp = requests.post(url, headers=headers, json=data, timeout=30)

            # ✅ LOG RESPONSE
            _logger.error("📩 RESPONSE DEBUG")
            _logger.error(f"   Status : {resp.status_code}")
            _logger.error(f"   Body   : {resp.text}")

            if resp.status_code in [200, 201, 204]:
                return resp.json() if resp.content else True

            raise UserError(f"iVoWaba API Error: {resp.status_code} - {resp.text}")

        except Exception as e:
            _logger.exception("❌ SEND TEMPLATE ERROR")
            raise UserError(f"Error: {str(e)}")

    def send_media(self, config, wa_id, media_type, link=None, file_data=None, filename=None, caption=None):
        if file_data:
            files = {'file': (filename or 'file.bin', file_data, 'application/octet-stream')}
            data = {'wa_id': wa_id, 'type': media_type, 'caption': caption or ''}
            return self._request(config, 'POST', '/api/v1/messages/send-media-message', data=data, files=files)
        else:
            return self._request(config, 'POST', '/api/v1/messages/send-media-message', 
                               data={'wa_id': wa_id, 'type': media_type, 'link': link, 'caption': caption or ''})

    def send_location(self, config, wa_id, latitude, longitude, name=None, address=None):
        data = {'wa_id': wa_id, 'latitude': latitude, 'longitude': longitude}
        if name: data['name'] = name
        if address: data['address'] = address
        return self._request(config, 'POST', '/api/v1/messages/send-location-message', data=data)

    def send_contact_msg(self, config, wa_id, contacts):
        return self._request(config, 'POST', '/api/v1/messages/send-contact-message', data={'wa_id': wa_id, 'contacts': contacts})

    def send_reply_button(self, config, wa_id, text, buttons):
        return self._request(config, 'POST', '/api/v1/messages/send-reply-button-message', data={'wa_id': wa_id, 'text': text, 'buttons': buttons})

    def send_list_msg(self, config, wa_id, header, body, footer, button_text, sections):
        return self._request(config, 'POST', '/api/v1/messages/send-list-message',
                           data={'wa_id': wa_id, 'header': header, 'body': body, 'footer': footer,
                                 'action': {'button': button_text, 'sections': sections}})

    # TEMPLATES
    def fetch_templates(self, config, all_templates=False):
        path = '/api/v1/message-templates/all-templates' if all_templates else '/api/v1/message-templates'
        return self._request(config, 'GET', path)

    def create_template(self, config, label, category_id, language_id, header, body, footer=None, buttons=None, is_propose=False):
        data = {'label': label, 'category_id': category_id, 'language_id': language_id, 'is_propose': is_propose, 'header': header, 'body': body}
        if footer: data['footer'] = footer
        if buttons: data['buttons'] = buttons
        return self._request(config, 'POST', '/api/v1/message-templates', data=data)
    
    def sync_templates(self, config):
        res = self._request(config, 'GET', '/api/v1/message-templates/all-templates')
        _logger.error("RAW TEMPLATE RESPONSE: %s", json.dumps(res, indent=2))

        Template = self.env['ivowaba.template']

        templates_data = []
        if isinstance(res, dict):
            if isinstance(res.get('data'), list):
                templates_data = res.get('data')
            elif isinstance(res.get('data'), dict):
                templates_data = res.get('data', {}).get('data', [])
            elif isinstance(res.get('templates'), list):
                templates_data = res.get('templates')

        for t in templates_data:
            if not isinstance(t, dict):
                continue

            components = t.get('components', [])

            body = ''
            for c in components:
                if str(c.get('type', '')).lower() == 'body':
                    body = c.get('text') or c.get('body') or ''
                    break

            matches = re.findall(r'\{\{(\d+)\}\}', body)
            param_count = max([int(m) for m in matches], default=0)

            display_name = t.get('label') or t.get('display_name') or t.get('name')
            api_name = t.get('template_name') or t.get('api_name') or t.get('name')

            template_id = (
                t.get('id')
                or t.get('template_id')
                or t.get('_id')
                or api_name
            )

            category = t.get('category_id')
            if isinstance(category, dict):
                category = category.get('name') or category.get('label')
            category = category or ''

            vals = {
                'config_id': config.id,
                'template_id': template_id,
                'name': display_name or 'Unknown Template',
                'api_name': api_name,
                'language': t.get('language', 'id'),
                'category': category,
                'status': t.get('status'),
                'body': body,
                'param_count': param_count,
            }

            existing = Template.search([
                ('config_id', '=', config.id),
                ('template_id', '=', template_id)
            ], limit=1)

            if existing:
                existing.write(vals)
            else:
                Template.create(vals)
    
    def _validate_template_components(self, components, param_count):
        """Validasi & bersihkan components sebelum dikirim ke API"""
        if not components:
            # Auto-generate dengan placeholder jika kosong
            return [{
                "type": "body",
                "parameters": [
                    {"type": "text", "text": f"PLACEHOLDER_{i+1}"} 
                    for i in range(param_count)
                ]
            }]
        
        # Pastikan components adalah list
        if isinstance(components, str):
            components = json.loads(components)
        
        # Validasi setiap parameter
        for comp in components:
            if comp.get('type') == 'body':
                params = comp.get('parameters', [])
                for i, param in enumerate(params):
                    if param.get('type') == 'text':
                        # ✅ Pastikan field 'text' ada dan tidak kosong
                        if not param.get('text'):
                            param['text'] = f"DEFAULT_VALUE_{i+1}"
                        # Hapus field lain yang tidak diperlukan untuk type=text
                        param = {k: v for k, v in param.items() if k in ['type', 'text']}
                        params[i] = param
                comp['parameters'] = params
        
        return components

    # MEDIA & SETTINGS
    def download_media(self, config, media_id):
        headers = config._get_headers()
        url = config._get_url(f'/api/v1/media/{media_id}/download')
        resp = requests.get(url, headers=headers, timeout=30)
        if resp.status_code == 200: return resp.content
        raise UserError(f"Failed to download media: {resp.status_code}")

    def update_business_profile(self, config, **kwargs):
        data = {k: v for k, v in kwargs.items() if v}
        return self._request(config, 'POST', '/api/v1/settings/business-profile', data=data) if data else True