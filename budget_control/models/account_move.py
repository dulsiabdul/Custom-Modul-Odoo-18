# -*- coding: utf-8 -*-
from collections import defaultdict

from odoo import models, _
from odoo.exceptions import UserError


class AccountMove(models.Model):
    _inherit = 'account.move'

    def action_post(self):
        """Validate vendor bill against Odoo budget actual availability.

        Important: when posting a Vendor Bill, PR/PO reservation must NOT reduce
        the available amount again. The bill is converting the commitment into
        actual usage, so validation should compare against planned - existing
        actual only.
        """
        helper = self.env['isp.budget.control.mixin']

        for move in self:
            if move.move_type not in ('in_invoice', 'in_refund'):
                continue

            amount_by_budget = defaultdict(float)
            budget_by_id = {}

            for line in move.invoice_line_ids:
                if getattr(line, 'display_type', False):
                    continue
                analytic_ids = helper._isp_get_analytic_account_ids(line)
                expense_account = helper._isp_get_expense_account(line)
                budget_line = helper._isp_find_budget_line(
                    analytic_ids,
                    expense_account,
                    move.invoice_date or move.date,
                    move.company_id,
                    strict_account=True,
                )
                if not budget_line:
                    if analytic_ids and expense_account and line.price_subtotal:
                        raise UserError(_(
                            'Vendor Bill tidak menemukan Budget Line untuk kombinasi Analytic + COA.\n'
                            'Analytic: %(analytic)s\n'
                            'COA: %(account)s\n'
                            'Amount: %(amount).2f'
                        ) % {
                            'analytic': ', '.join(map(str, analytic_ids)),
                            'account': expense_account.display_name,
                            'amount': abs(line.price_subtotal or 0.0),
                        })
                    continue

                amount_by_budget[budget_line.id] += abs(line.price_subtotal or 0.0)
                budget_by_id[budget_line.id] = budget_line

            for budget_id, current_amount in amount_by_budget.items():
                budget_line = budget_by_id[budget_id]
                planned = budget_line._isp_planned_amount()
                existing_actual = budget_line._isp_odoo_actual_amount()

                # Do not use isp_available_amount here because it includes PR/PO reservation.
                available_for_bill = planned - existing_actual

                if current_amount > available_for_bill:
                    raise UserError(_(
                        'Vendor Bill melebihi budget.\n'
                        'Budget Line: %(budget)s\n'
                        'Amount: %(amount).2f\n'
                        'Available: %(available).2f'
                    ) % {
                        'budget': budget_line.display_name,
                        'amount': current_amount,
                        'available': available_for_bill,
                    })

        result = super().action_post()
        self.env['budget.line']._isp_refresh_all_budget_control()
        return result
