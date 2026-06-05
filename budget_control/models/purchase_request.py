# -*- coding: utf-8 -*-
from odoo import api, fields, models


class PurchaseRequestLine(models.Model):
    _inherit = 'purchase.request.line'

    isp_budget_currency_id = fields.Many2one('res.currency', string='Currency', compute='_compute_isp_budget')
    isp_expense_account_id = fields.Many2one('account.account', string='COA', compute='_compute_isp_budget')
    isp_budget_line_id = fields.Many2one('budget.line', string='Budget Line', compute='_compute_isp_budget')
    isp_budget_amount = fields.Monetary(string='Budget Amount', compute='_compute_isp_budget', currency_field='isp_budget_currency_id')
    isp_budget_available_amount = fields.Monetary(string='Available Budget', compute='_compute_isp_budget', currency_field='isp_budget_currency_id')
    isp_budget_exceeded = fields.Boolean(string='Budget Exceeded', compute='_compute_isp_budget')

    def _compute_isp_budget(self):
        helper = self.env['isp.budget.control.mixin']
        for line in self:
            analytic_ids = helper._isp_get_analytic_account_ids(line)
            date = helper._isp_get_date_from_record(line)
            company = helper._isp_get_company_from_record(line)
            expense_account = helper._isp_get_expense_account(line)
            budget_line = helper._isp_find_budget_line(analytic_ids, expense_account, date, company, strict_account=True)
            amount = helper._isp_get_line_amount(line)
            line.isp_budget_currency_id = company.currency_id
            line.isp_expense_account_id = expense_account
            line.isp_budget_line_id = budget_line
            line.isp_budget_amount = amount
            available = helper._isp_available_for_source_line(line, budget_line, amount) if budget_line else 0.0
            line.isp_budget_available_amount = available
            line.isp_budget_exceeded = bool((budget_line and amount > available) or (not budget_line and analytic_ids and expense_account and amount))

    def action_validate_isp_budget(self):
        helper = self.env['isp.budget.control.mixin']
        for line in self:
            if getattr(line, 'display_type', False):
                continue
            analytic_ids = helper._isp_get_analytic_account_ids(line)
            expense_account = helper._isp_get_expense_account(line)
            date = helper._isp_get_date_from_record(line)
            company = helper._isp_get_company_from_record(line)
            budget_line = helper._isp_find_budget_line(
                analytic_ids, expense_account, date, company, strict_account=True
            )
            amount = helper._isp_get_line_amount(line)
            helper._isp_validate_budget(line, budget_line, amount, 'Purchase Request')
        return True


class PurchaseRequest(models.Model):
    _inherit = 'purchase.request'

    isp_budget_currency_id = fields.Many2one('res.currency', string='Budget Currency', compute='_compute_isp_budget_summary')
    isp_budget_total_amount = fields.Monetary(string='PR Budget Amount', compute='_compute_isp_budget_summary', currency_field='isp_budget_currency_id')
    isp_budget_available_amount = fields.Monetary(string='Available Budget', compute='_compute_isp_budget_summary', currency_field='isp_budget_currency_id')
    isp_budget_exceeded = fields.Boolean(string='Budget Exceeded', compute='_compute_isp_budget_summary')

    @api.depends('line_ids.isp_budget_amount', 'line_ids.isp_budget_available_amount', 'line_ids.isp_budget_exceeded')
    def _compute_isp_budget_summary(self):
        helper = self.env['isp.budget.control.mixin']
        for request in self:
            company = helper._isp_get_company_from_record(request)
            lines = request.line_ids if 'line_ids' in request._fields else self.env['purchase.request.line']
            budget_lines = lines.filtered(lambda l: l.isp_budget_line_id)
            request.isp_budget_currency_id = company.currency_id
            request.isp_budget_total_amount = sum(lines.mapped('isp_budget_amount'))
            request.isp_budget_available_amount = min(budget_lines.mapped('isp_budget_available_amount')) if budget_lines else 0.0
            request.isp_budget_exceeded = any(lines.mapped('isp_budget_exceeded'))

    def _isp_get_budget_check_lines(self):
        self.ensure_one()
        for fname in ('line_ids', 'line_ids_without_package'):
            if fname in self._fields:
                return self[fname].filtered(lambda l: not getattr(l, 'display_type', False))
        return self.env['purchase.request.line']

    def _isp_validate_request_budget(self):
        for request in self:
            request._isp_get_budget_check_lines().action_validate_isp_budget()
        return True

    def action_submit(self):
        self._isp_validate_request_budget()
        result = super().action_submit()
        self.env['budget.line']._isp_refresh_all_budget_control()
        return result

    def button_to_approve(self):
        self._isp_validate_request_budget()
        result = super().button_to_approve()
        self.env['budget.line']._isp_refresh_all_budget_control()
        return result

    def button_approved(self):
        self._isp_validate_request_budget()
        result = super().button_approved()
        self.env['budget.line']._isp_refresh_all_budget_control()
        return result

    def action_approve(self):
        self._isp_validate_request_budget()
        result = super().action_approve()
        self.env['budget.line']._isp_refresh_all_budget_control()
        return result
