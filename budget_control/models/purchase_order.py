# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.tools.float_utils import float_compare


class PurchaseOrderLine(models.Model):
    _inherit = 'purchase.order.line'

    isp_expense_account_id = fields.Many2one('account.account', string='COA', compute='_compute_isp_budget')
    isp_budget_line_id = fields.Many2one('budget.line', string='Budget Line', compute='_compute_isp_budget')
    isp_budget_available_amount = fields.Monetary(string='Available Budget', compute='_compute_isp_budget', currency_field='currency_id')
    isp_budget_exceeded = fields.Boolean(string='Budget Exceeded', compute='_compute_isp_budget')

    def _compute_isp_budget(self):
        helper = self.env['isp.budget.control.mixin']
        for line in self:
            analytic_ids = helper._isp_get_analytic_account_ids(line)
            date = helper._isp_get_date_from_record(line.order_id if line.order_id else line)
            company = helper._isp_get_company_from_record(line.order_id if line.order_id else line)
            expense_account = helper._isp_get_expense_account(line)
            budget_line = helper._isp_find_budget_line(analytic_ids, expense_account, date, company, strict_account=True)
            amount = line.price_subtotal or 0.0
            available = helper._isp_available_for_source_line(line, budget_line, amount) if budget_line else 0.0
            line.isp_expense_account_id = expense_account
            line.isp_budget_line_id = budget_line
            line.isp_budget_available_amount = available
            line.isp_budget_exceeded = bool((budget_line and amount > available) or (not budget_line and analytic_ids and expense_account and amount))

    def action_validate_isp_budget(self):
        helper = self.env['isp.budget.control.mixin']
        for line in self:
            if line.display_type:
                continue
            analytic_ids = helper._isp_get_analytic_account_ids(line)
            expense_account = helper._isp_get_expense_account(line)
            date = helper._isp_get_date_from_record(line.order_id if line.order_id else line)
            company = helper._isp_get_company_from_record(line.order_id if line.order_id else line)
            budget_line = helper._isp_find_budget_line(
                analytic_ids, expense_account, date, company, strict_account=True
            )
            helper._isp_validate_budget(line, budget_line, line.price_subtotal or 0.0, 'Purchase Order')
        return True

    def _isp_get_linked_purchase_request_lines(self):
        self.ensure_one()
        result = self.env['purchase.request.line'].sudo().browse()
        for fname in (
            'purchase_request_line_id',
            'request_line_id',
            'purchase_request_lines',
            'purchase_request_line_ids',
            'request_line_ids',
        ):
            if fname in self._fields and self[fname]:
                value = self[fname].sudo()
                if value._name == 'purchase.request.line':
                    result |= value
        return result

    def _isp_get_linked_purchase_requests(self):
        self.ensure_one()
        pr_lines = self._isp_get_linked_purchase_request_lines()
        result = self.env['purchase.request'].sudo().browse()
        for pr_line in pr_lines:
            for fname in ('request_id', 'purchase_request_id'):
                if fname in pr_line._fields and pr_line[fname]:
                    result |= pr_line[fname].sudo()
        return result



class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    isp_budget_total_amount = fields.Monetary(string='PO Budget Amount', compute='_compute_isp_budget_summary', currency_field='currency_id')
    isp_budget_available_amount = fields.Monetary(string='Available Budget', compute='_compute_isp_budget_summary', currency_field='currency_id')
    isp_budget_exceeded = fields.Boolean(string='Budget Exceeded', compute='_compute_isp_budget_summary')

    @api.depends('order_line.price_subtotal', 'order_line.isp_budget_available_amount', 'order_line.isp_budget_exceeded')
    def _compute_isp_budget_summary(self):
        for order in self:
            lines = order.order_line.filtered(lambda l: not l.display_type)
            budget_lines = lines.filtered(lambda l: l.isp_budget_line_id)
            order.isp_budget_total_amount = sum(lines.mapped('price_subtotal'))
            order.isp_budget_available_amount = min(budget_lines.mapped('isp_budget_available_amount')) if budget_lines else 0.0
            order.isp_budget_exceeded = any(lines.mapped('isp_budget_exceeded'))

    def button_confirm(self):
        for order in self:
            order.order_line.action_validate_isp_budget()
        result = super().button_confirm()
        self._isp_update_purchase_request_done_status()
        self.env['budget.line']._isp_refresh_all_budget_control()
        return result

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        orders._isp_update_purchase_request_done_status()
        orders.env['budget.line']._isp_refresh_all_budget_control()
        return orders

    def write(self, vals):
        result = super().write(vals)
        watched = {'order_line', 'state'} & set(vals.keys())
        if watched:
            self._isp_update_purchase_request_done_status()
        if watched or {'order_line', 'state', 'date_order'} & set(vals.keys()):
            self.env['budget.line']._isp_refresh_all_budget_control()
        return result

    def _isp_update_purchase_request_done_status(self):
        requests = self.env['purchase.request'].sudo().browse()
        for order in self:
            for line in order.order_line.filtered(lambda l: not l.display_type):
                requests |= line._isp_get_linked_purchase_requests()
        for request in requests:
            request._isp_set_done_if_fully_ordered()
        return True


class PurchaseRequest(models.Model):
    _inherit = 'purchase.request'

    def action_create_rfq(self):
        result = super().action_create_rfq()
        self._isp_set_done_if_fully_ordered()
        self.env['budget.line']._isp_refresh_all_budget_control()
        return result

    def make_purchase_order(self):
        result = super().make_purchase_order()
        self._isp_set_done_if_fully_ordered()
        self.env['budget.line']._isp_refresh_all_budget_control()
        return result

    def _isp_state_value_exists(self, value):
        self.ensure_one()
        field = self._fields.get('state')
        if not field:
            return False
        selection = field.selection
        if callable(selection):
            try:
                selection = selection(self.env[self._name])
            except Exception:
                selection = []
        return value in [item[0] for item in (selection or [])]

    def _isp_get_request_lines(self):
        self.ensure_one()
        for fname in ('line_ids', 'line_ids_without_package'):
            if fname in self._fields:
                return self[fname].sudo()
        return self.env['purchase.request.line'].sudo().browse()

    def _isp_get_pr_line_requested_qty(self, line):
        for fname in ('product_qty', 'product_uom_qty', 'quantity', 'qty'):
            if fname in line._fields:
                return line[fname] or 0.0
        return 0.0

    def _isp_get_pr_line_po_qty(self, line):
        for fname in ('rfq_po_qty', 'rfq_qty', 'po_qty', 'qty_ordered', 'purchase_qty'):
            if fname in line._fields:
                return line[fname] or 0.0
        qty = 0.0
        for rel_field in ('purchase_lines', 'purchase_line_ids', 'po_line_ids', 'purchase_order_line_ids'):
            if rel_field in line._fields and line[rel_field]:
                for po_line in line[rel_field].sudo().filtered(lambda l: getattr(l.order_id, 'state', False) not in ('cancel', 'cancelled')):
                    if 'product_qty' in po_line._fields:
                        qty += po_line.product_qty or 0.0
                    elif 'product_uom_qty' in po_line._fields:
                        qty += po_line.product_uom_qty or 0.0
        # Fallback: scan confirmed PO lines that have a direct link to this PR line.
        POLine = self.env['purchase.order.line'].sudo()
        domain = [('state', 'not in', ['cancel', 'cancelled'])] if 'state' in POLine._fields else []
        for po_line in POLine.search(domain):
            if line in po_line._isp_get_linked_purchase_request_lines():
                if 'product_qty' in po_line._fields:
                    qty += po_line.product_qty or 0.0
                elif 'product_uom_qty' in po_line._fields:
                    qty += po_line.product_uom_qty or 0.0
        return qty

    def _isp_set_done_if_fully_ordered(self):
        for request in self.sudo():
            lines = request._isp_get_request_lines().filtered(lambda l: not getattr(l, 'display_type', False))
            if not lines:
                continue
            fully_ordered = True
            partially_ordered = False
            for line in lines:
                requested_qty = request._isp_get_pr_line_requested_qty(line)
                po_qty = request._isp_get_pr_line_po_qty(line)
                rounding = line.product_uom_id.rounding if 'product_uom_id' in line._fields and line.product_uom_id else 0.00001
                if float_compare(po_qty, 0.0, precision_rounding=rounding) > 0:
                    partially_ordered = True
                if float_compare(po_qty, requested_qty, precision_rounding=rounding) < 0:
                    fully_ordered = False
            target_state = False
            if fully_ordered and request._isp_state_value_exists('done'):
                target_state = 'done'
            elif partially_ordered and request._isp_state_value_exists('in_progress'):
                target_state = 'in_progress'
            if target_state and request.state != target_state:
                try:
                    request.write({'state': target_state})
                except Exception:
                    pass
        return True
