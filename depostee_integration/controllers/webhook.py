import hashlib
import hmac
import json
import logging
import re

from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)


class DeposteeWebhookController(http.Controller):
    """Production-ready Depostee webhook for Odoo 18.

    Notes for production deployment:
    - This route is database-aware. Make sure Odoo can select the target database,
      for example with db_name = E18_TESWA and dbfilter = ^E18_TESWA$.
    - Incoming WhatsApp messages are posted to Discuss with context
      from_depostee_webhook=True to prevent echo/loop.
    """

    @http.route(
        '/depostee/webhook',
        type='http',
        auth='public',
        methods=['POST'],
        csrf=False,
        save_session=False,
    )
    def handle_webhook(self, **kw):
        raw_body = request.httprequest.get_data() or b''
        headers = request.httprequest.headers

        try:
            payload = json.loads(raw_body.decode('utf-8') or '{}')
        except json.JSONDecodeError:
            _logger.warning('Depostee webhook rejected: invalid JSON. Body=%s', raw_body[:500])
            return self._json_response({'status': 'error', 'message': 'Invalid JSON'}, status=400)

        _logger.info('📨 Depostee webhook received: %s', payload)

        try:
            self._verify_signature_if_present(payload, raw_body, headers)

            event_type = self._get_event_type(payload)
            if event_type == 'message':
                return self._handle_inbound_message(payload)
            if event_type in ('receipt', 'receipts', 'status'):
                return self._handle_receipt(payload)

            return self._json_response({'status': 'ignored', 'type': event_type}, status=200)
        except Exception as exc:
            _logger.exception('❌ Depostee webhook processing failed')
            return self._json_response({'status': 'error', 'message': str(exc)}, status=500)

    def _json_response(self, payload, status=200):
        return request.make_response(
            json.dumps(payload),
            status=status,
            headers=[('Content-Type', 'application/json')],
        )

    def _get_event_type(self, payload):
        """Normalize Depostee event names from different payload styles."""
        event_type = payload.get('type') or payload.get('event') or payload.get('event_type')
        if event_type in ('message.received', 'incoming_message', 'message_create'):
            return 'message'
        if event_type in ('message.status', 'message.receipt'):
            return 'receipt'
        return event_type or 'message'

    def _normalize_phone(self, phone):
        phone = str(phone or '').strip()
        if not phone:
            return ''
        has_plus = phone.startswith('+')
        cleaned = re.sub(r'[^\d]', '', phone)
        return ('+' if has_plus else '') + cleaned

    def _extract_inbound_values(self, payload):
        """Accept several common Depostee/WA payload shapes."""
        data = payload.get('data') if isinstance(payload.get('data'), dict) else payload
        message = data.get('message') if isinstance(data.get('message'), dict) else {}
        contact = data.get('contact') if isinstance(data.get('contact'), dict) else {}

        bot_id = data.get('_bot_') or data.get('bot_id') or payload.get('_bot_') or payload.get('bot_id')
        msg_id = data.get('msg_id') or data.get('id') or message.get('id') or payload.get('msg_id')
        phone = (
            data.get('from') or data.get('sender') or data.get('phone') or data.get('wa_id')
            or message.get('from') or contact.get('phone') or contact.get('wa_id')
        )
        sender_name = data.get('name') or data.get('sender_name') or contact.get('name') or 'WhatsApp User'
        body = (
            data.get('body') or data.get('text') or data.get('content')
            or message.get('body') or message.get('text') or message.get('content') or ''
        )
        return {
            'bot_id': bot_id,
            'msg_id': msg_id,
            'phone': self._normalize_phone(phone),
            'sender_name': sender_name,
            'body': body,
        }

    def _verify_signature_if_present(self, payload, raw_body, headers):
        """Validate HMAC when Depostee sends X-Hub-Key/X-Signature.

        The current code only enforces validation when a signature header exists
        and a bot with hmac_secret_key is found.
        """
        signature = headers.get('X-Hub-Key') or headers.get('X-Signature') or headers.get('X-Depostee-Signature')
        if not signature:
            return True

        bot_id = payload.get('_bot_') or payload.get('bot_id') or (payload.get('data') or {}).get('bot_id')
        bot = request.env['depostee.bot'].sudo().search([('bot_id', '=', bot_id)], limit=1) if bot_id else False
        if not bot or not bot.hmac_secret_key:
            _logger.warning('Depostee signature header present, but no bot/secret found for bot_id=%s', bot_id)
            return True

        expected = hmac.new(bot.hmac_secret_key.encode('utf-8'), raw_body, hashlib.sha256).hexdigest()
        received = signature.replace('sha256=', '').strip()
        if not hmac.compare_digest(expected, received):
            raise ValueError('Invalid webhook signature')
        return True

    def _get_or_create_partner(self, phone, name):
        Partner = request.env['res.partner'].sudo()
        partner = Partner.search(['|', ('phone', '=', phone), ('mobile', '=', phone)], limit=1)
        if partner:
            return partner
        return Partner.create({
            'name': name or phone or 'WhatsApp User',
            'mobile': phone,
            'type': 'contact',
        })

    def _get_bot(self, bot_id):
        Bot = request.env['depostee.bot'].sudo()
        if bot_id:
            bot = Bot.search([('bot_id', '=', bot_id)], limit=1)
            if bot:
                return bot
        return Bot.search([('enabled', '=', True)], limit=1) or Bot.search([], limit=1)

    def _add_channel_members(self, channel, partners):
        partner_ids = [p.id for p in partners if p]
        if not partner_ids:
            return

        try:
            if hasattr(channel, 'add_members'):
                channel.add_members(partner_ids)
                return
        except Exception:
            _logger.debug('channel.add_members failed, fallback to write()', exc_info=True)

        values = {}
        if 'channel_partner_ids' in channel._fields:
            values['channel_partner_ids'] = [(4, pid) for pid in partner_ids]
        if values:
            channel.write(values)

    def _get_or_create_channel(self, partner, bot, phone):
        Channel = request.env['discuss.channel'].sudo()
        domain = [('depostee_phone', '=', phone)] if 'depostee_phone' in Channel._fields else []
        if bot and 'depostee_bot_id' in Channel._fields:
            domain.append(('depostee_bot_id', '=', bot.id))

        channel = Channel.search(domain, limit=1) if domain else Channel.browse()
        if channel:
            return channel

        vals = {
            'name': f'WA - {partner.name} ({phone})',
            'channel_type': 'chat',
        }
        if 'depostee_bot_id' in Channel._fields and bot:
            vals['depostee_bot_id'] = bot.id
        if 'depostee_partner_id' in Channel._fields:
            vals['depostee_partner_id'] = partner.id
        if 'depostee_phone' in Channel._fields:
            vals['depostee_phone'] = phone

        channel = Channel.create(vals)

        admin_user = request.env['res.users'].sudo().search([('share', '=', False)], limit=1) or request.env.ref('base.user_admin', raise_if_not_found=False)
        members = [partner]
        if admin_user and admin_user.partner_id:
            members.append(admin_user.partner_id)
        self._add_channel_members(channel, members)
        return channel

    def _log_message_safe(self, vals):
        try:
            return request.env['depostee.message'].sudo().create(vals)
        except Exception:
            _logger.exception('Depostee message log failed. Processing continues.')
            return request.env['depostee.message']

    def _handle_inbound_message(self, payload):
        values = self._extract_inbound_values(payload)
        phone = values['phone']
        body = values['body']

        if not phone or not body:
            return self._json_response({'status': 'ignored', 'message': 'Missing phone/body'}, status=200)

        bot = self._get_bot(values['bot_id'])
        if not bot:
            return self._json_response({'status': 'error', 'message': 'No Depostee bot configured'}, status=500)

        partner = self._get_or_create_partner(phone, values['sender_name'])
        channel = self._get_or_create_channel(partner, bot, phone)

        self._log_message_safe({
            'bot_id': bot.id,
            'depostee_msg_id': values['msg_id'],
            'direction': 'inbound',
            'phone': phone,
            'partner_id': partner.id,
            'content': body,
            'status': 'delivered',
        })

        channel.with_context(from_depostee_webhook=True).message_post(
            body=body,
            author_id=partner.id,
            message_type='comment',
            subtype_xmlid='mail.mt_comment',
        )

        _logger.info('✅ Inbound WA posted to Discuss channel %s', channel.display_name)
        return self._json_response({'status': 'success', 'channel_id': channel.id}, status=200)

    def _handle_receipt(self, payload):
        Message = request.env['depostee.message'].sudo()
        data = payload.get('data') if isinstance(payload.get('data'), dict) else payload
        receipts = data.get('receipts') if isinstance(data.get('receipts'), list) else [data]

        for receipt in receipts:
            msg_id = receipt.get('msg_id') or receipt.get('id')
            if not msg_id:
                continue
            msg = Message.search([('depostee_msg_id', '=', msg_id)], limit=1)
            if msg:
                vals = {}
                status = receipt.get('status')
                if status:
                    vals['status'] = status if status in dict(msg._fields['status'].selection) else 'sent'
                for key in ('sent_at', 'delivered_at', 'read_at', 'error_reason'):
                    if receipt.get(key):
                        vals[key] = receipt.get(key)
                if vals:
                    msg.write(vals)
        return self._json_response({'status': 'success'}, status=200)
