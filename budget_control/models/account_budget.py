# -*- coding: utf-8 -*-
from odoo import api, fields, models, _


class AccountBudgetLine(models.Model):
    _inherit = 'budget.line'

    isp_account_id = fields.Many2one('account.account', string='Budget Account / COA', help='COA used for purchase budget control. If empty, the module falls back to Budget Type/account prefix when available.')

    isp_pr_reserved_amount = fields.Monetary(string='PR Reserved', compute='_compute_isp_budget_control_amounts', currency_field='currency_id', store=True, compute_sudo=True, aggregator='sum', group_operator='sum')
    isp_po_committed_amount = fields.Monetary(string='PO Committed', compute='_compute_isp_budget_control_amounts', currency_field='currency_id', store=True, compute_sudo=True, aggregator='sum', group_operator='sum')
    isp_received_amount = fields.Monetary(string='Received', compute='_compute_isp_budget_control_amounts', currency_field='currency_id', store=True, compute_sudo=True, aggregator='sum', group_operator='sum')
    isp_bill_actual_amount = fields.Monetary(string='Vendor Bill Actual', compute='_compute_isp_budget_control_amounts', currency_field='currency_id', store=True, compute_sudo=True, aggregator='sum', group_operator='sum')
    isp_budget_reserved_amount = fields.Monetary(string='Budget Reserve', compute='_compute_isp_budget_control_amounts', currency_field='currency_id', store=True, compute_sudo=True, aggregator='sum', group_operator='sum')
    isp_actual_budget_amount = fields.Monetary(string='Actual Budget', compute='_compute_isp_budget_control_amounts', currency_field='currency_id', store=True, compute_sudo=True, aggregator='sum', group_operator='sum')
    isp_available_amount = fields.Monetary(string='Available Budget', compute='_compute_isp_budget_control_amounts', currency_field='currency_id', store=True, compute_sudo=True, aggregator='sum', group_operator='sum')
    isp_pr_reserved_count = fields.Integer(string='PR Lines', compute='_compute_isp_budget_control_amounts', store=True, compute_sudo=True, aggregator='sum', group_operator='sum')
    isp_po_committed_count = fields.Integer(string='PO Lines', compute='_compute_isp_budget_control_amounts', store=True, compute_sudo=True, aggregator='sum', group_operator='sum')

    @api.model
    def _isp_refresh_all_budget_control(self):
        budgets = self.sudo().search([])
        if budgets:
            budgets._compute_isp_budget_control_amounts()
        return True


    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records.sudo()._compute_isp_budget_control_amounts()
        return records

    def write(self, vals):
        result = super().write(vals)
        watched = {'isp_account_id', 'date_from', 'date_to', 'start_date', 'end_date', 'planned_amount', 'budget_amount', 'amount'}
        if watched & set(vals.keys()):
            self.sudo()._compute_isp_budget_control_amounts()
        return result

    def _isp_planned_amount(self):
        self.ensure_one()
        for fname in ('planned_amount', 'budget_amount', 'amount'):
            if fname in self._fields:
                return abs(self[fname] or 0.0)
        return 0.0

    def _isp_odoo_actual_amount(self):
        self.ensure_one()
        # If a COA is configured on the budget line, calculate actual per
        # Analytic + COA to avoid mixing different expense accounts under the same analytic.
        helper = self.env['isp.budget.control.mixin']
        account_ids = helper._isp_get_budget_line_account_ids(self)
        analytic_ids = helper._isp_get_budget_line_analytic_ids(self)
        if account_ids and analytic_ids:
            MoveLine = self.env['account.move.line'].sudo()
            domain = [
                ('move_id.state', '=', 'posted'),
                ('account_id', 'in', account_ids),
            ]
            if 'date_from' in self._fields and self.date_from:
                domain.append(('date', '>=', self.date_from))
            elif 'start_date' in self._fields and self.start_date:
                domain.append(('date', '>=', self.start_date))
            if 'date_to' in self._fields and self.date_to:
                domain.append(('date', '<=', self.date_to))
            elif 'end_date' in self._fields and self.end_date:
                domain.append(('date', '<=', self.end_date))
            if 'company_id' in self._fields and self.company_id:
                domain.append(('company_id', '=', self.company_id.id))
            amount = 0.0
            for aml in MoveLine.search(domain):
                aml_analytic_ids = helper._isp_get_analytic_account_ids(aml)
                if set(analytic_ids).issubset(set(aml_analytic_ids)):
                    amount += abs(aml.balance or 0.0)
            return amount

        for fname in ('practical_amount', 'achieved_amount'):
            if fname in self._fields:
                return abs(self[fname] or 0.0)
        return 0.0

    def _isp_line_state(self, line):
        # For OCA purchase.request.line, the reliable state is usually on the
        # request header. Prefer it, because some line states stay draft/new.
        if 'request_id' in line._fields and line.request_id and 'state' in line.request_id._fields:
            return line.request_id.state
        if 'purchase_request_id' in line._fields and line.purchase_request_id and 'state' in line.purchase_request_id._fields:
            return line.purchase_request_id.state
        if 'order_id' in line._fields and line.order_id and 'state' in line.order_id._fields:
            return line.order_id.state
        if 'state' in line._fields:
            return line.state
        if 'request_state' in line._fields:
            return line.request_state
        return False

    def _isp_line_in_budget(self, helper, line, budget, budget_analytic_ids):
        line_analytic_ids = helper._isp_get_analytic_account_ids(line)
        if not budget_analytic_ids or not set(budget_analytic_ids).issubset(set(line_analytic_ids)):
            return False

        line_account = helper._isp_get_expense_account(line)
        if not helper._isp_budget_line_matches_account(budget, line_account):
            return False

        line_date = helper._isp_get_date_from_record(line)
        if 'date_from' in budget._fields and budget.date_from and line_date < helper._isp_to_date(budget.date_from):
            return False
        if 'date_to' in budget._fields and budget.date_to and line_date > helper._isp_to_date(budget.date_to):
            return False
        if 'start_date' in budget._fields and budget.start_date and line_date < helper._isp_to_date(budget.start_date):
            return False
        if 'end_date' in budget._fields and budget.end_date and line_date > helper._isp_to_date(budget.end_date):
            return False
        if 'company_id' in budget._fields and budget.company_id:
            company = helper._isp_get_company_from_record(line)
            if company != budget.company_id:
                return False
        return True

    def _isp_po_line_linked_pr_ids(self, po_line):
        """Return PR line ids linked to a PO line for the common OCA purchase_request bridges."""
        pr_ids = set()
        for fname in (
            'purchase_request_line_id',
            'request_line_id',
            'purchase_request_lines',
            'purchase_request_line_ids',
            'request_line_ids',
        ):
            if fname in po_line._fields and po_line[fname]:
                value = po_line[fname]
                if value._name == 'purchase.request.line':
                    pr_ids.update(value.ids)
        return pr_ids

    def _isp_pr_line_has_po_commitment(self, pr_line):
        """A PR line is no longer reserved once it has become a real PO commitment.

        This keeps the flow clean:
        PR Reserved -> PO Reserved -> Bill Actual.
        """
        for fname in (
            'purchase_lines',
            'purchase_line_ids',
            'po_line_ids',
            'purchase_order_line_ids',
        ):
            if fname in pr_line._fields and pr_line[fname]:
                po_lines = pr_line[fname]
                if po_lines.filtered(lambda l: getattr(l.order_id, 'state', False) not in ('cancel', 'cancelled')):
                    return True
        # Some OCA variants only keep quantity/status helpers on the PR line.
        for qty_field in ('rfq_po_qty', 'rfq_qty', 'po_qty', 'qty_ordered', 'purchase_qty'):
            if qty_field in pr_line._fields and (pr_line[qty_field] or 0.0) > 0.0:
                return True
        for state_field in ('purchase_state', 'purchase_status'):
            if state_field in pr_line._fields and pr_line[state_field] in ('purchase', 'done'):
                return True
        return False

    def _isp_get_reserved_pr_lines(self):
        self.ensure_one()
        helper = self.env['isp.budget.control.mixin']
        PRLine = self.env['purchase.request.line'].sudo()
        POLine = self.env['purchase.order.line'].sudo()
        budget_analytic_ids = helper._isp_get_budget_line_analytic_ids(self)
        if not budget_analytic_ids:
            return PRLine.browse()

        linked_pr_ids = set()
        po_domain = [('state', 'not in', ['cancel', 'cancelled'])] if 'state' in POLine._fields else []
        for po in POLine.search(po_domain):
            if not self._isp_line_in_budget(helper, po, self, budget_analytic_ids):
                continue
            linked_pr_ids.update(self._isp_po_line_linked_pr_ids(po))

        result = PRLine.browse()
        for pr in PRLine.search([]):
            if pr.id in linked_pr_ids or self._isp_pr_line_has_po_commitment(pr):
                continue
            state = self._isp_line_state(pr)
            if state in ['draft', 'cancel', 'cancelled', 'rejected', 'done']:
                continue
            if self._isp_line_in_budget(helper, pr, self, budget_analytic_ids):
                result |= pr
        return result

    def _isp_get_committed_po_lines(self):
        self.ensure_one()
        helper = self.env['isp.budget.control.mixin']
        POLine = self.env['purchase.order.line'].sudo()
        budget_analytic_ids = helper._isp_get_budget_line_analytic_ids(self)
        if not budget_analytic_ids:
            return POLine.browse()
        result = POLine.browse()
        domain = [('state', 'not in', ['cancel', 'cancelled'])] if 'state' in POLine._fields else []
        for po in POLine.search(domain):
            if not self._isp_line_in_budget(helper, po, self, budget_analytic_ids):
                continue
            if self._isp_get_open_po_amount(po) <= 0.0:
                continue
            result |= po
        return result

    def _isp_get_open_po_amount(self, po_line):
        """Return only the PO amount that is still reserved/not yet billed.

        Once a vendor bill exists/invoices the PO line, the commitment should move
        out from PO Reserved and be represented by Odoo Budget Achieved/Actual.
        """
        subtotal = po_line.price_subtotal or 0.0
        qty = po_line.product_qty or po_line.product_uom_qty or 0.0
        qty_invoiced = po_line.qty_invoiced if 'qty_invoiced' in po_line._fields else 0.0
        if qty and qty_invoiced:
            open_qty = max(qty - qty_invoiced, 0.0)
            return subtotal * (open_qty / qty)
        if 'invoice_lines' in po_line._fields and po_line.invoice_lines:
            active_invoice_lines = po_line.invoice_lines.filtered(
                lambda l: l.move_id and l.move_id.state != 'cancel'
            )
            if active_invoice_lines:
                return 0.0
        return subtotal

    def _compute_isp_budget_control_amounts(self):
        helper = self.env['isp.budget.control.mixin']
        for budget in self:
            pr_lines = budget._isp_get_reserved_pr_lines()
            po_lines = budget._isp_get_committed_po_lines()

            pr_reserved = sum(helper._isp_get_line_amount(pr) for pr in pr_lines)
            po_committed = sum(budget._isp_get_open_po_amount(po) for po in po_lines)
            received = 0.0
            for po in po_lines:
                if 'qty_received' in po._fields:
                    received += (po.qty_received or 0.0) * (po.price_unit or 0.0)

            bill_actual = budget._isp_odoo_actual_amount()
            planned = budget._isp_planned_amount()
            budget.isp_pr_reserved_amount = pr_reserved
            budget.isp_po_committed_amount = po_committed
            budget.isp_received_amount = received
            budget.isp_bill_actual_amount = bill_actual
            budget.isp_budget_reserved_amount = pr_reserved + po_committed
            budget.isp_actual_budget_amount = planned - bill_actual
            budget.isp_available_amount = planned - pr_reserved - po_committed - bill_actual
            budget.isp_pr_reserved_count = len(pr_lines)
            budget.isp_po_committed_count = len(po_lines)

    def action_view_isp_pr_reserved_lines(self):
        self.ensure_one()
        pr_lines = self._isp_get_reserved_pr_lines()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Reserved Purchase Request Lines'),
            'res_model': 'purchase.request.line',
            'view_mode': 'list,form',
            'domain': [('id', 'in', pr_lines.ids)],
            'context': {'create': False},
            'target': 'current',
        }

    def action_view_isp_po_committed_lines(self):
        self.ensure_one()
        po_lines = self._isp_get_committed_po_lines()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Committed Purchase Order Lines'),
            'res_model': 'purchase.order.line',
            'view_mode': 'list,form',
            'domain': [('id', 'in', po_lines.ids)],
            'context': {'create': False},
            'target': 'current',
        }


    @api.model
    def read_group(self, domain, fields, groupby, offset=0, limit=None, orderby=False, lazy=True):
        """Force footer totals for custom budget control fields.

        In Odoo 18, list footer totals can show '-' for custom computed monetary
        fields even when they are stored. This override keeps normal read_group
        behavior, then injects totals for the custom fields used by the Summary
        Budget list view.
        """
        result = super().read_group(domain, fields, groupby, offset=offset, limit=limit, orderby=orderby, lazy=lazy)
        custom_fields = {
            'isp_pr_reserved_count',
            'isp_pr_reserved_amount',
            'isp_po_committed_count',
            'isp_po_committed_amount',
            'isp_received_amount',
            'isp_bill_actual_amount',
            'isp_budget_reserved_amount',
            'isp_actual_budget_amount',
            'isp_available_amount',
        }
        requested = set()
        for field_expr in fields or []:
            # Supports forms like 'field', 'field:sum', 'alias:sum(field)'.
            if ':' in field_expr:
                left = field_expr.split(':', 1)[0]
                if '(' in field_expr and ')' in field_expr:
                    inside = field_expr.split('(', 1)[1].split(')', 1)[0]
                    requested.add(inside)
                else:
                    requested.add(left)
            else:
                requested.add(field_expr)
        requested &= custom_fields
        if not requested or groupby:
            return result

        records = self.search(domain or [])
        if records:
            # Refresh dynamic reserve/actual information before aggregating.
            records.sudo()._compute_isp_budget_control_amounts()
        if not result:
            result = [{'__domain': domain or []}]
        row = result[0]
        for fname in requested:
            row[fname] = sum(records.mapped(fname)) if records else 0.0
            row[fname + '_sum'] = row[fname]
        return result


    def init(self):
        # Make PR/PO budget information visible in existing Odoo Budget Line views.
        try:
            self.env['isp.budget.view.patch']._patch_budget_line_views()
            self.env['isp.budget.view.patch']._patch_purchase_order_line_color_views()
        except Exception:
            pass
