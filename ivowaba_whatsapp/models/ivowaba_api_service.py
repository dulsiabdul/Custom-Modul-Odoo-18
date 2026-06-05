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

    def send_media(self, config, wa_id, media_type, link=None, caption=None, message_id=None, **kwargs):
        """Send media message sesuai IVOWBA docs.

        POST /api/v1/messages/send-media-message
        Body wajib: wa_id, type, link. Link harus public URL.
        Catatan: IVOWBA docs tidak menggunakan multipart upload pada endpoint ini.
        """
        allowed_types = ['audio', 'contact', 'document', 'image', 'location', 'sticker', 'video']
        if media_type not in allowed_types:
            raise UserError(_("Invalid media type. Allowed: %s") % ', '.join(allowed_types))
        if not link:
            raise UserError(_("Media URL wajib diisi. IVOWBA send-media-message membutuhkan public URL pada field 'link'."))

        data = {'wa_id': wa_id, 'type': media_type, 'link': link}
        if message_id:
            data['message_id'] = message_id
        if caption:
            # IVOWBA menerima caption pada beberapa tipe media; field ini aman dikirim jika ada.
            data['caption'] = caption
        return self._request(config, 'POST', '/api/v1/messages/send-media-message', data=data)

    def download_media(self, config, media_id):
        """Retrieve WhatsApp media binary: GET /api/v1/media/{id}/download."""
        if not media_id:
            raise UserError(_("Media ID kosong."))
        headers = config._get_headers()
        url = config._get_url(f'/api/v1/media/{media_id}/download')
        try:
            resp = requests.get(url, headers=headers, timeout=30)
            if resp.status_code == 200:
                return resp.content
            raise UserError(f"iVoWaba media download error: {resp.status_code} - {resp.text}")
        except Exception as e:
            _logger.exception("Download media failed")
            raise UserError(f"Error: {str(e)}")

    def send_location(self, config, wa_id, latitude, longitude, name=None, address=None, message_id=None):
        data = {'wa_id': wa_id, 'latitude': latitude, 'longitude': longitude}
        if message_id:
            data['message_id'] = message_id
        if name:
            data['name'] = name
        if address:
            data['address'] = address
        return self._request(config, 'POST', '/api/v1/messages/send-location-message', data=data)

    def send_contact_msg(self, config, wa_id, contacts, message_id=None):
        """Send contact message sesuai IVOWBA docs.

        contacts harus list of object, bukan vCard string.
        """
        if isinstance(contacts, str):
            try:
                contacts = json.loads(contacts)
            except Exception:
                raise UserError(_("Format contacts harus JSON list/object sesuai dokumentasi IVOWBA, bukan plain vCard."))
        if isinstance(contacts, dict):
            contacts = [contacts]
        if not isinstance(contacts, list) or not contacts:
            raise UserError(_("contacts wajib berupa list of object."))
        data = {'wa_id': wa_id, 'contacts': contacts}
        if message_id:
            data['message_id'] = message_id
        return self._request(config, 'POST', '/api/v1/messages/send-contact-message', data=data)

    def send_reply_button(self, config, wa_id, body, buttons, header=None, footer=None, message_id=None):
        """Interactive reply button sesuai IVOWBA docs.

        Payload: wa_id, header, body, footer, action.buttons.
        buttons boleh dikirim sebagai list sederhana, lalu dinormalisasi.
        """
        if isinstance(buttons, str):
            buttons = json.loads(buttons)
        if not isinstance(buttons, list) or not buttons:
            raise UserError(_("Buttons wajib berupa JSON list."))

        normalized_buttons = []
        for idx, btn in enumerate(buttons):
            if not isinstance(btn, dict):
                raise UserError(_("Setiap button wajib object JSON."))
            if btn.get('type') == 'reply' and btn.get('reply'):
                normalized_buttons.append(btn)
            else:
                title = btn.get('title') or btn.get('text') or btn.get('name') or f'Option {idx + 1}'
                btn_id = btn.get('id') or btn.get('payload') or str(idx + 1)
                normalized_buttons.append({'type': 'reply', 'reply': {'id': str(btn_id), 'title': str(title)}})

        data = {
            'wa_id': wa_id,
            'body': body if isinstance(body, dict) else {'text': body or ''},
            'action': {'buttons': normalized_buttons},
        }
        if message_id:
            data['message_id'] = message_id
        if header:
            data['header'] = header if isinstance(header, dict) else {'type': 'text', 'text': header}
        if footer:
            data['footer'] = footer if isinstance(footer, dict) else {'text': footer}
        return self._request(config, 'POST', '/api/v1/messages/send-reply-button-message', data=data)

    def send_list_msg(self, config, wa_id, header, body, footer, button_text, sections, message_id=None):
        """Interactive list message sesuai IVOWBA docs."""
        if isinstance(sections, str):
            sections = json.loads(sections)
        if not isinstance(sections, list) or not sections:
            raise UserError(_("Sections wajib berupa JSON list."))
        data = {
            'wa_id': wa_id,
            'body': body if isinstance(body, dict) else {'text': body or ''},
            'action': {'button': button_text or 'Pilih', 'sections': sections},
        }
        if message_id:
            data['message_id'] = message_id
        if header:
            data['header'] = header if isinstance(header, dict) else {'type': 'text', 'text': header}
        if footer:
            data['footer'] = footer if isinstance(footer, dict) else {'text': footer}
        return self._request(config, 'POST', '/api/v1/messages/send-list-message', data=data)

    # CONVERSIONS API
    def _get_production_base_url(self, config):
        """Return IVOWBA production base URL without /sandbox or /api/v1 suffix.

        Conversion API is documented only as production endpoint:
        https://waba.ivosights.com/api/v1/events
        Sandbox docs only list message/media endpoints, not /events.
        """
        base_url = (config.base_url or 'https://waba.ivosights.com').strip().rstrip('/')
        for suffix in ('/sandbox/api/v1', '/sandbox', '/api/v1'):
            if base_url.endswith(suffix):
                base_url = base_url[:-len(suffix)]
        return base_url.rstrip('/')

    def send_conversion_event(self, config, event_name, event_time, external_id=None, custom_data=None, user_data=None):
        """POST /api/v1/events - manually send events to Meta via IVOWBA Conversions API.

        IMPORTANT: do not use /sandbox prefix for this endpoint. IVOWBA sandbox docs
        only support message/media endpoints, so /sandbox/api/v1/events returns 404.
        """
        allowed_events = [
            'Purchase', 'LeadSubmitted', 'InitiateCheckout', 'AddToCart', 'ViewContent',
            'OrderCreated', 'OrderShipped', 'OrderDelivered', 'OrderCanceled', 'OrderReturned',
            'CartAbandoned', 'QualifiedLead', 'RatingProvided', 'ReviewProvided'
        ]
        if event_name not in allowed_events:
            raise UserError(_("Invalid conversion event_name. Allowed: %s") % ', '.join(allowed_events))

        data = {
            'event_name': event_name,
            'event_time': int(event_time),
        }
        if external_id:
            data['external_id'] = external_id
        if custom_data:
            data['custom_data'] = custom_data
        if user_data:
            data['user_data'] = user_data

        headers = config._get_headers()
        url = f"{self._get_production_base_url(config)}/api/v1/events"

        _logger.info("Sending IVOWBA conversion event to %s payload=%s", url, json.dumps(data))

        try:
            resp = requests.post(url, headers=headers, json=data, timeout=30)
            if resp.status_code in [200, 201, 204]:
                return resp.json() if resp.content else True

            _logger.error("IVOWBA Conversion API Error %s URL=%s Body=%s", resp.status_code, url, resp.text)
            raise UserError(
                _("iVoWaba Conversion API Error: %(status)s\nURL: %(url)s\nResponse: %(body)s") % {
                    'status': resp.status_code,
                    'url': url,
                    'body': resp.text or '-',
                }
            )
        except requests.exceptions.Timeout:
            raise UserError(_("Timeout connecting to iVoWaba Conversion API"))
        except UserError:
            raise
        except Exception as e:
            _logger.exception("Conversion API request failed")
            raise UserError(_("Error sending conversion event: %s") % str(e))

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
        """Sync template dari IVOWBA sesuai struktur API.

        Endpoint docs:
        GET /api/v1/message-templates/all-templates
        Response fields utama: id, label, template_name, template_id, status,
        category_id, language_id, components[].
        """
        res = self._request(config, 'GET', '/api/v1/message-templates/all-templates')
        _logger.info("RAW TEMPLATE RESPONSE: %s", json.dumps(res, indent=2))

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

            components = t.get('components') or []
            header = ''
            body = ''
            footer = ''
            buttons = []
            component_cmds = [(5, 0, 0)]

            for seq, c in enumerate(components, start=1):
                if not isinstance(c, dict):
                    continue
                ctype = str(c.get('type') or '').upper()
                cformat = c.get('format') or c.get('sub_type') or ''
                text = c.get('text') or c.get('body') or ''
                params = c.get('parameters') or {}
                btns = c.get('buttons') or []
                cards = c.get('cards') or []

                if ctype == 'HEADER':
                    header = text
                elif ctype == 'BODY':
                    body = text
                elif ctype == 'FOOTER':
                    footer = text
                elif ctype == 'BUTTONS':
                    buttons = btns

                component_cmds.append((0, 0, {
                    'sequence': seq * 10,
                    'component_type': ctype if ctype in ['HEADER', 'BODY', 'FOOTER', 'BUTTONS', 'CAROUSEL', 'BUTTON'] else 'BODY',
                    'format': cformat,
                    'text': text,
                    'parameters_json': params,
                    'buttons_json': btns,
                    'cards_json': cards,
                    'raw_json': c,
                }))

            all_text = ' '.join([header or '', body or ''])
            matches = re.findall(r'\{\{(\d+)\}\}', all_text)
            param_count = max([int(m) for m in matches], default=0)

            display_name = t.get('label') or t.get('display_name') or t.get('name') or t.get('template_name')
            api_name = t.get('template_name') or t.get('api_name') or t.get('name')

            # Untuk kirim template, IVOWBA docs memakai id Mongo/string pada field template_id.
            # Numeric template_id dari Meta tetap disimpan terpisah sebagai external_template_id.
            send_template_id = t.get('id') or t.get('_id') or t.get('template_id') or api_name
            external_template_id = t.get('template_id') if str(t.get('template_id') or '') != str(send_template_id or '') else False

            category = t.get('category_id')
            if isinstance(category, dict):
                category = category.get('name') or category.get('label')
            category = category or ''

            vals = {
                'config_id': config.id,
                'template_id': str(send_template_id or ''),
                'external_template_id': str(external_template_id or ''),
                'name': display_name or 'Unknown Template',
                'api_name': api_name,
                'language': t.get('language_id') or t.get('language') or 'id',
                'category': category,
                'status': t.get('status'),
                'header': header,
                'body': body,
                'footer': footer,
                'buttons': buttons,
                'components_json': components,
                'raw_json': t,
                'param_count': param_count,
                'component_ids': component_cmds,
            }

            existing = Template.search([
                ('config_id', '=', config.id),
                ('template_id', '=', str(send_template_id or ''))
            ], limit=1)

            if existing:
                existing.write(vals)
            else:
                Template.create(vals)

        return True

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