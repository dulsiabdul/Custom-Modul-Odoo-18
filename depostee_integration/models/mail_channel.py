# models/discuss_channel.py
from odoo import models, fields, api, _
import logging

_logger = logging.getLogger(__name__)

class DiscussChannel(models.Model):
    _inherit = 'discuss.channel'  # ✅ Model Odoo 18 yang benar

    depostee_bot_id = fields.Many2one(
        'depostee.bot',
        string='Depostee Bot',
        ondelete='cascade',
        index=True,
        help='Linked Depostee WhatsApp Bot for this channel'
    )

    def message_post(self, body='', subject='', message_type='comment', subtype_xmlid=None, **kwargs):
        """Intercept outbound messages from Discuss & send via Depostee API"""
        # 1. Simpan ke chatter Odoo terlebih dahulu
        result = super().message_post(
            body=body, subject=subject, message_type=message_type,
            subtype_xmlid=subtype_xmlid, **kwargs
        )

        # 2. Jika channel terhubung ke bot & ini komentar user, kirim ke WA
        for channel in self:
            if channel.depostee_bot_id and message_type == 'comment' and body:
                partner = channel.channel_partner_ids.filtered(lambda p: p.phone or p.mobile)[:1]
                phone = partner.phone or partner.mobile if partner else None

                if phone:
                    try:
                        msg_id = channel.depostee_bot_id.send_message(phone, body)
                        self.env['depostee.message'].sudo().create({
                            'bot_id': channel.depostee_bot_id.id,
                            'depostee_msg_id': msg_id,
                            'direction': 'outbound',
                            'phone': phone,
                            'content': body,
                            'status': 'queued'
                        })
                        _logger.info('📤 Outbound WA sent to %s (msg_id: %s)', phone, msg_id)
                    except Exception as e:
                        _logger.error('🚫 Depostee send failed: %s', str(e))
                        
        return result