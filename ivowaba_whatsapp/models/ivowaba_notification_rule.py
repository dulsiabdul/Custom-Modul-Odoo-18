# models/ivowaba_notification_rule.py
from odoo import models, fields, api, _
from datetime import timedelta
import logging

_logger = logging.getLogger(__name__)

class IvowabaNotificationRule(models.Model):
    _name = 'ivowaba.notification.rule'
    _description = 'WhatsApp Invoice Notification Rule'
    _order = 'sequence, id'

    name = fields.Char(required=True)
    sequence = fields.Integer(default=10)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)
    template_id = fields.Many2one('ivowaba.template', required=True, domain="[('status', '=', 'approved')]")
    
    notification_type = fields.Selection([
        ('reminder', 'Payment Reminder'),
        ('block_isolir', 'Block / Isolir Warning'),
        ('paid', 'Invoice Paid Receipt')
    ], default='reminder', required=True, string="Notification Type")
    
    trigger_type = fields.Selection([
        ('before', 'Before Due Date'),
        ('on', 'On Due Date'),
        ('after', 'After Due Date (Overdue)'),
        ('paid', 'Invoice Paid')
    ], default='before', required=True)

    target_document = fields.Selection([
        ('out_invoice', 'Customer Invoice'),
        ('in_invoice', 'Vendor Bill'),
        ('all', 'Both (Invoice & Bill)')
    ], default='out_invoice', required=True, string="Target Document")
    
    days_offset = fields.Integer(default=3)
    active = fields.Boolean(default=True)
    last_run = fields.Datetime(readonly=True)
    sent_notification_ids = fields.One2many('ivowaba.sent.notification', 'rule_id', string="Notification Logs")

    sales_team_ids = fields.Many2many('crm.team', string="Applicable Sales Teams",
                                      help="Kosongkan untuk berlaku ke semua tim. Hanya aktif jika Trigger Type = Invoice Paid.")

    def action_process_notifications(self):
        """Dipanggil oleh Cron secara otomatis"""
        for rule in self.filtered('active'):
            today = fields.Date.context_today(self)
            sent_count = 0
            
            # Hitung target tanggal jatuh tempo
            if rule.trigger_type in ('before', 'on', 'after'):
                if rule.trigger_type in 'before':
                    target_date = today + timedelta(days=rule.days_offset)
                elif rule.trigger_type == 'after':
                    target_date = today - timedelta(days=rule.days_offset)
                else:  # on
                    target_date = today
                
                if rule.target_document == 'all':
                    move_type_domain = [('move_type', 'in', ('out_invoice', 'in_invoice'))]
                else:
                    move_type_domain = [('move_type', '=', rule.target_document)]

                # Cari invoice yang sesuai
                domain = [
                    ('state', '=', 'posted'),
                    ('company_id', '=', rule.company_id.id),
                    ('invoice_date_due', '=', target_date)
                ] + move_type_domain

                if rule.target_document in ('out_invoice', 'all'):
                    domain.append(('payment_state', 'in', ('not_paid', 'partial')))

                if rule.sales_team_ids:
                    domain.append(('team_id', 'in', rule.sales_team_ids.ids))

                invoices = self.env['account.move'].search(domain)
                checked_count = len(invoices)

                for inv in invoices:
                    # Cegah duplikat: cek apakah sudah pernah dikirim untuk rule ini
                    if self.env['ivowaba.sent.notification'].search_count([
                        ('invoice_id', '=', inv.id), ('rule_id', '=', rule.id)
                    ]):
                        continue

                    try:
                        inv.action_send_whatsapp(
                            template_id=rule.template_id.id,
                            origin='scheduler',
                            reference=f"Rule: {rule.name} | {inv.name}"
                        )
                        self.env['ivowaba.sent.notification'].create({
                            'invoice_id': inv.id, 'rule_id': rule.id,
                            'sent_date': fields.Datetime.now(), 'status': 'success'
                        })
                        sent_count += 1
                    except Exception as e:
                        _logger.error(f"WA {rule.notification_type} Failed for {inv.name}: {e}")
                        self.env['ivowaba.sent.notification'].create({
                            'invoice_id': inv.id, 'rule_id': rule.id,
                            'sent_date': fields.Datetime.now(), 
                            'status': f'failed: {str(e)[:100]}'
                        })

            elif rule.trigger_type == 'paid':
                if rule.target_document == 'all':
                    move_type_domain = [('move_type', 'in', ('out_invoice', 'in_invoice'))]
                else:
                    move_type_domain = [('move_type', '=', rule.target_document)]

                domain = [
                    ('state', '=', 'posted'),
                    ('payment_state', '=', 'paid'),
                    ('company_id', '=', rule.company_id.id)
                ]+ move_type_domain

                # Filter Sales Team jika diisi
                if rule.sales_team_ids:
                    domain.append(('team_id', 'in', rule.sales_team_ids.ids))

                invoices = self.env['account.move'].search(domain)
                checked_count = len(invoices)

                # Anti-duplikat: cek log pengiriman untuk rule ini
                notified_inv_ids = self.env['ivowaba.sent.notification'].search([
                    ('rule_id', '=', rule.id)
                ]).mapped('invoice_id').ids
                invoices = invoices.filtered(lambda i: i.id not in notified_inv_ids)

                for inv in invoices:
                    try:
                        inv.action_send_whatsapp(
                            template_id=rule.template_id.id,
                            origin='notification_rule',
                            reference=f"Rule Paid {rule.target_document}: {rule.name} | {inv.name}"
                        )
                        self.env['ivowaba.sent.notification'].create({
                            'invoice_id': inv.id, 'rule_id': rule.id,
                            'sent_date': fields.Datetime.now(), 'status': 'success'
                        })
                        sent_count += 1
                    except Exception as e:
                        _logger.error(f"❌ WA Paid Failed for {inv.name}: {e}")
                        self.env['ivowaba.sent.notification'].create({
                            'invoice_id': inv.id, 'rule_id': rule.id,
                            'sent_date': fields.Datetime.now(), 
                            'status': f'failed: {str(e)[:100]}'
                        })

            rule.last_run = fields.Datetime.now()
            _logger.info(f"Rule '{rule.name}' ({rule.notification_type}): Checked {len(invoices)} | Sent {sent_count}")