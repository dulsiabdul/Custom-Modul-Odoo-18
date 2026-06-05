from odoo import models, fields, api, _
from datetime import timedelta


class IvowabaConversation(models.Model):
    _name = 'ivowaba.conversation'
    _description = 'WhatsApp Conversation Thread'
    _order = 'last_message_date desc'
    _rec_name = 'display_name'

    # Identification
    display_name = fields.Char(compute='_compute_display_name', store=False)
    config_id = fields.Many2one('ivowaba.config', required=True, ondelete='cascade')
    partner_id = fields.Many2one('res.partner', string='Contact', required=True)
    wa_id = fields.Char('WhatsApp ID', required=True)
    
    # Stats
    message_count = fields.Integer(compute='_compute_stats', store=True)
    unread_count = fields.Integer(compute='_compute_stats', store=True)
    last_message = fields.Char(compute='_compute_stats', store=True)
    last_message_date = fields.Datetime(compute='_compute_stats', store=True)
    last_message_type = fields.Selection([
        ('outbound', 'Outbound'), ('inbound', 'Inbound')
    ], compute='_compute_stats', store=True)
    
    # Messages relation
    message_ids = fields.One2many('ivowaba.message', 'conversation_id', string='Messages')
    
    # Status
    is_active = fields.Boolean(default=True)
    is_blocked = fields.Boolean(default=False)
    conversation_state = fields.Selection([
        ('open', 'Open'),
        ('closed', 'Closed'),
        ('pending', 'Pending')
    ], default='open', tracking=True)
    
    # Tags/Labels
    tag_ids = fields.Many2many('ivowaba.conversation.tag', string='Tags')

    @api.depends('partner_id', 'wa_id')
    def _compute_display_name(self):
        for rec in self:
            if rec.partner_id:
                rec.display_name = f"{rec.partner_id.name} ({rec.wa_id})"
            else:
                rec.display_name = rec.wa_id

    @api.depends('message_ids')
    def _compute_stats(self):
        for rec in self:
            messages = rec.message_ids.filtered(lambda m: m.status not in ('draft', 'failed'))
            rec.message_count = len(messages)
            
            if messages:
                last_msg = messages.sorted('create_date')[-1]
                rec.last_message = last_msg.body or f"[{last_msg.message_type}]"
                rec.last_message_date = last_msg.create_date
                rec.last_message_type = last_msg.direction
                
                # Unread = inbound messages tanpa dibaca
                rec.unread_count = len(messages.filtered(
                    lambda m: m.direction == 'inbound' and m.status == 'delivered' and not m.read_timestamp
                ))
            else:
                rec.last_message = ''
                rec.last_message_date = rec.create_date
                rec.last_message_type = 'outbound'
                rec.unread_count = 0

    def action_open_chat(self):
        """Buka view chat"""
        self.ensure_one()
        # Mark semua inbound sebagai read
        inbound_unread = self.message_ids.filtered(
            lambda m: m.direction == 'inbound' and m.status == 'delivered' and not m.read_timestamp
        )
        inbound_unread.write({'read_timestamp': fields.Datetime.now()})
        
        return {
            'type': 'ir.actions.act_window',
            'name': f"Chat dengan {self.partner_id.name if self.partner_id else self.wa_id}",
            'res_model': 'ivowaba.message',
            'view_mode': 'list,form',
            'domain': [('conversation_id', '=', self.id)],
            'context': {
                'default_conversation_id': self.id,
                'default_config_id': self.config_id.id,
                'default_wa_id': self.wa_id,
                'default_partner_id': self.partner_id.id if self.partner_id else False,
                'default_direction': 'outbound',
                'default_status': 'draft',
                'default_message_type': 'text',
            },
            'target': 'current',
        }

    def action_mark_read(self):
        """Tandai semua pesan inbound sebagai dibaca"""
        for rec in self:
            rec.message_ids.filtered(
                lambda m: m.direction == 'inbound' and not m.read_timestamp
            ).write({'read_timestamp': fields.Datetime.now()})

    def action_close_conversation(self):
        """Tutup percakapan"""
        self.write({'conversation_state': 'closed'})

    def action_reopen_conversation(self):
        """Buka kembali percakapan"""
        self.write({'conversation_state': 'open'})
    
    def action_quick_send_text(self, text=False, **kwargs):
        """Quick send text from chat input (RPC or direct call)"""
        self.ensure_one()
        # ✅ Ambil text dari positional arg atau kwargs (fallback aman)
        text = text or kwargs.get('text')
        
        if not text:
            return {'type': 'ir.actions.client', 'tag': 'display_notification', 
                    'params': {'title': 'Gagal', 'message': 'Pesan tidak boleh kosong', 'type': 'danger'}}
            
        # 1. Buat record pesan
        msg = self.env['ivowaba.message'].create({
            'config_id': self.config_id.id,
            'wa_id': self.wa_id,
            'partner_id': self.partner_id.id if self.partner_id else False,
            'conversation_id': self.id,
            'message_type': 'text',
            'body': text,
            'direction': 'outbound',
            'status': 'draft',
            'origin': 'chat',
            'reference': f"Chat: {self.partner_id.name if self.partner_id else self.wa_id}"
        })
        
        # 2. Kirim ke WhatsApp API
        try:
            msg.action_send()
            return {'type': 'ir.actions.client', 'tag': 'display_notification', 
                    'params': {'title': 'Sukses', 'message': 'Pesan terkirim', 'type': 'success'}}
        except Exception as e:
            msg.write({'status': 'failed', 'error_message': str(e)})
            raise


class IvowabaConversationTag(models.Model):
    _name = 'ivowaba.conversation.tag'
    _description = 'Conversation Tag'
    _order = 'name'

    name = fields.Char(required=True)
    color = fields.Integer(default=0)
    active = fields.Boolean(default=True)