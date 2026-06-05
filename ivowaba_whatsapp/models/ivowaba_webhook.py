from odoo import models, api, fields
import json
import logging
from datetime import datetime

_logger = logging.getLogger(__name__)

class IvowabaWebhook(models.Model):
    _name = 'ivowaba.webhook'
    _description = 'iVoWaba Webhook Processor'

    # =========================
    # MAIN ENTRY
    # =========================
    @api.model
    def process_payload(self, config_id, payload):
        config = self.env['ivowaba.config'].browse(config_id)
        if not config.exists() or not config.active:
            return {'status': 'error', 'message': 'Invalid config'}
        
        try:
            _logger.info(f"📥 Webhook received from config {config.id}")
            
            if payload.get('messages'):
                self._handle_inbound_messages(config, payload['messages'], payload.get('contacts', []))
            if payload.get('statuses'):
                self._handle_statuses(config, payload['statuses'])
            
            return {'status': 'success'}
        except Exception as e:
            _logger.exception("Webhook processing failed")
            return {'status': 'error', 'message': str(e)}

    # =========================
    # ✅ TAMBAHAN 1: NORMALIZE WA
    # =========================
    def _normalize_wa(self, number):
        if not number:
            return False
        number = str(number).replace('+', '').replace(' ', '')
        if number.startswith('0'):
            number = '62' + number[1:]
        return number

    # =========================
    # INBOUND MESSAGE
    # =========================
    def _handle_inbound_messages(self, config, messages, contacts):
        Message = self.env['ivowaba.message']
        Partner = self.env['res.partner']
        Contact = self.env['ivowaba.contact']
        Conversation = self.env['ivowaba.conversation']

        contact_map = {c.get('wa_id'): c for c in contacts}

        _logger.error("📥 PROCESS INBOUND MESSAGES")
        _logger.error(json.dumps(messages, indent=2))

        for msg in messages:
            wa_id = msg.get('from')
            wa_id_norm = self._normalize_wa(wa_id)
            if not wa_id_norm:
                continue

            # =========================
            # ✅ TAMBAHAN 2: FIND PARTNER (FIX FORMAT)
            # =========================
            partner = Partner.search([
                '|',
                ('mobile', 'ilike', wa_id_norm),
                ('phone', 'ilike', wa_id_norm)
            ], limit=1)

            # =========================
            # ✅ TAMBAHAN 3: AUTO CREATE PARTNER
            # =========================
            if not partner:
                name = wa_id_norm
                if contact_map.get(wa_id):
                    name = contact_map[wa_id].get('profile', {}).get('name', wa_id_norm)

                partner = Partner.sudo().create({
                    'name': name,
                    'mobile': f'+{wa_id_norm}'
                })

                _logger.error(f"👤 Partner created: {partner.name}")

            # =========================
            # ✅ TAMBAHAN 4: SYNC KE ivowaba.contact
            # =========================
            contact = Contact.search([
                ('wa_id', '=', wa_id_norm),
                ('config_id', '=', config.id)
            ], limit=1)

            if not contact:
                Contact.sudo().create({
                    'name': partner.name,
                    'wa_id': wa_id_norm,
                    'config_id': config.id,
                    'partner_id': partner.id,
                    'is_valid': True
                })

            conversation = Conversation.search([
                ('wa_id', '=', wa_id_norm), ('config_id', '=', config.id)
            ], limit=1)
            if not conversation:
                conversation = Conversation.sudo().create({
                    'config_id': config.id, 'partner_id': partner.id, 'wa_id': wa_id_norm
                })

            timestamp = msg.get('timestamp')
            delivered_ts = fields.Datetime.from_timestamp(int(timestamp)) if timestamp and str(timestamp).isdigit() else fields.Datetime.now()

            # =========================
            # BASE VALUE MESSAGE
            # =========================
            vals = {
                'config_id': config.id,
                'conversation_id': conversation.id,
                'wa_id': wa_id_norm,
                'partner_id': partner.id if partner else False,
                'direction': 'inbound',
                'status': 'delivered',
                'delivered_timestamp': delivered_ts,
                'origin': 'webhook',
                'reference': f"Inbound: {wa_id_norm}"
            }

            msg_type = msg.get('type')

            # =========================
            # PARSING MESSAGE TYPE
            # =========================
            if msg_type == 'text':
                vals.update({
                    'message_type': 'text',
                    'body': msg.get('text', {}).get('body', '')
                })

            elif msg_type in ['image', 'video', 'document', 'audio', 'sticker']:
                media = msg.get(msg_type, {})
                vals.update({
                    'message_type': msg_type,
                    'body': media.get('caption', ''),
                    'media_url': media.get('id')
                })

            elif msg_type == 'location':
                loc = msg.get('location', {})
                vals.update({
                    'message_type': 'location',
                    'latitude': loc.get('latitude'), 'longitude': loc.get('longitude'),
                    'location_name': loc.get('name'), 'location_address': loc.get('address')
                })

            elif msg_type == 'contacts':
                vals.update({
                    'message_type': 'contact',
                    'contact_vcard': json.dumps(msg.get('contacts', []))
                })
            elif msg_type == 'interactive':
                interactive = msg.get('interactive', {})
                reply = interactive.get('button_reply') or interactive.get('list_reply')
                vals.update({
                    'message_type': 'text',
                    'body': f"[Reply] {reply.get('title', '') if reply else 'Interactive'}"
                })

            elif msg_type == 'system':
                continue

            # =========================
            # CREATE MESSAGE
            # =========================
            record = Message.create(vals)

            _logger.info(f"💬 Inbound message created ID: {record.id} from {wa_id_norm}")

            # =========================
            # POST KE CHATTER
            # =========================
            if partner and vals.get('body'):
                partner.message_post(
                    body=f"📱 WhatsApp: {vals['body']}",
                    message_type='comment'
                )

    # =========================
    # STATUS UPDATE
    # =========================
    def _handle_statuses(self, config, statuses):
        Message = self.env['ivowaba.message']

        _logger.error("📊 STATUS UPDATE")
        _logger.error(json.dumps(statuses, indent=2))

        for s in statuses:
            msg = Message.search([
                ('config_id', '=', config.id),
                ('api_message_id', '=', s.get('id'))
            ], limit=1)

            if msg:
                msg.update_status_from_webhook(s)

                if s.get('conversation'):
                    msg.api_conversation_id = s['conversation'].get('id')

                if s.get('pricing'):
                    msg.pricing_category = s['pricing'].get('category')

                _logger.info(f"✅ Status updated for message {msg.id}: {s.get('status')}")