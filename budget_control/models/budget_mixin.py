# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class IspBudgetControlMixin(models.AbstractModel):
    _name = 'isp.budget.control.mixin'
    _description = 'ISP Budget Control Helper'

    def _isp_to_date(self, value):
        if not value:
            return False
        return fields.Date.to_date(value)

    def _isp_get_date_from_record(self, record):
        for field_name in ('date_order', 'date_required', 'request_date', 'date_start', 'date', 'invoice_date'):
            if field_name in record._fields and record[field_name]:
                return self._isp_to_date(record[field_name])
        if 'request_id' in record._fields and record.request_id:
            return self._isp_get_date_from_record(record.request_id)
        if 'order_id' in record._fields and record.order_id:
            return self._isp_get_date_from_record(record.order_id)
        if 'move_id' in record._fields and record.move_id:
            return self._isp_get_date_from_record(record.move_id)
        return fields.Date.context_today(record)

    def _isp_get_company_from_record(self, record):
        if 'company_id' in record._fields and record.company_id:
            return record.company_id
        if 'request_id' in record._fields and record.request_id:
            return self._isp_get_company_from_record(record.request_id)
        if 'order_id' in record._fields and record.order_id:
            return self._isp_get_company_from_record(record.order_id)
        if 'move_id' in record._fields and record.move_id:
            return self._isp_get_company_from_record(record.move_id)
        return self.env.company

    def _isp_get_line_amount(self, line):
        if 'price_subtotal' in line._fields:
            return line.price_subtotal or 0.0
        if 'estimated_cost' in line._fields and line.estimated_cost:
            qty = 1.0
            for qf in ('product_qty', 'product_uom_qty', 'quantity', 'qty'):
                if qf in line._fields and line[qf]:
                    qty = line[qf]
                    break
            # Some OCA PR implementations use estimated_cost as total, some as unit price.
            if qty and (line.estimated_cost or 0.0) < 100000000000:
                return (line.estimated_cost or 0.0) if 'price_unit' not in line._fields else qty * (line.estimated_cost or 0.0)
            return line.estimated_cost or 0.0
        qty = 0.0
        for qf in ('product_qty', 'product_uom_qty', 'quantity', 'qty'):
            if qf in line._fields:
                qty = line[qf] or 0.0
                break
        price = 0.0
        for pf in ('price_unit', 'estimated_cost', 'product_price'):
            if pf in line._fields:
                price = line[pf] or 0.0
                break
        return qty * price

    def _isp_get_analytic_account_ids(self, record):
        """Return analytic account ids from a document/budget line.

        Odoo 18 Budget does not always store analytic data in a field named
        analytic_account_id. In many databases it creates dynamic plan fields
        such as x_plan1_id, x_plan2_id, etc. This helper now reads:
        - analytic_distribution JSON
        - any Many2one to account.analytic.account
        - any Many2many/One2many containing account.analytic.account
        - parent document fallback
        """
        analytic_ids = []
        if not record:
            return analytic_ids

        if 'analytic_distribution' in record._fields and record.analytic_distribution:
            for key in record.analytic_distribution.keys():
                for token in str(key).split(','):
                    token = token.strip()
                    if token.isdigit():
                        analytic_ids.append(int(token))

        for fname, field in record._fields.items():
            if fname in ('message_follower_ids', 'message_ids', 'activity_ids'):
                continue
            if getattr(field, 'type', False) == 'many2one' and getattr(field, 'comodel_name', False) == 'account.analytic.account':
                value = record[fname]
                if value:
                    analytic_ids.append(value.id)
            elif getattr(field, 'type', False) in ('many2many', 'one2many') and getattr(field, 'comodel_name', False) == 'account.analytic.account':
                value = record[fname]
                if value:
                    analytic_ids += value.ids

        # Fallback to parent documents if the line does not carry analytic data.
        if not analytic_ids:
            for parent_field in ('request_id', 'purchase_request_id', 'order_id', 'move_id'):
                if parent_field in record._fields and record[parent_field]:
                    analytic_ids += self._isp_get_analytic_account_ids(record[parent_field])

        return list(set(analytic_ids))

    def _isp_get_expense_account(self, record):
        """Return COA for budget control.

        Priority:
        1. Explicit account_id on account.move.line/vendor bill line.
        2. Product expense account.
        3. Product category expense account.
        """
        company = self._isp_get_company_from_record(record)
        if 'account_id' in record._fields and record.account_id and record.account_id._name == 'account.account':
            return record.account_id
        product = False
        if 'product_id' in record._fields and record.product_id:
            product = record.product_id.with_company(company)
        if product:
            account = product.property_account_expense_id
            if not account and product.categ_id:
                account = product.categ_id.property_account_expense_categ_id
            return account
        return self.env['account.account']

    def _isp_get_budget_line_analytic_ids(self, budget_line):
        return self._isp_get_analytic_account_ids(budget_line)

    def _isp_get_budget_line_account_ids(self, budget_line):
        account_ids = set()
        # Custom field added by this module for precise budget control per COA.
        if 'isp_account_id' in budget_line._fields and budget_line.isp_account_id:
            account_ids.add(budget_line.isp_account_id.id)
        # Common possible fields in Odoo/custom budget models.
        for fname in ('account_id', 'account_ids'):
            if fname in budget_line._fields and budget_line[fname]:
                value = budget_line[fname]
                if value._name == 'account.account':
                    account_ids.update(value.ids)
        # Budget type / budgetary position references, depending on Odoo build/customization.
        for rel in ('budget_type_id', 'general_budget_id', 'budget_analytic_id', 'budget_id'):
            if rel in budget_line._fields and budget_line[rel]:
                rec = budget_line[rel]
                for fname in ('account_id', 'account_ids'):
                    if fname in rec._fields and rec[fname]:
                        value = rec[fname]
                        if value._name == 'account.account':
                            account_ids.update(value.ids)
        return list(account_ids)

    def _isp_get_budget_line_account_prefixes(self, budget_line):
        prefixes = []
        for rel in ('budget_type_id', 'general_budget_id', 'budget_analytic_id', 'budget_id'):
            if rel in budget_line._fields and budget_line[rel]:
                rec = budget_line[rel]
                for fname in ('account_prefix', 'account_prefixes', 'account_code_prefix', 'account_codes'):
                    if fname in rec._fields and rec[fname]:
                        raw = rec[fname]
                        if isinstance(raw, str):
                            prefixes += [p.strip() for p in raw.replace(';', ',').split(',') if p.strip()]
        return prefixes

    def _isp_budget_line_matches_account(self, budget_line, account, strict=False):
        """Check whether a budget line is allowed for a COA.

        strict=True is used for Vendor Bill validation so a bill can never pass
        by analytic-only matching when the COA budget is missing/wrong.
        """
        if not account:
            return not strict
        account_ids = self._isp_get_budget_line_account_ids(budget_line)
        if account_ids:
            return account.id in account_ids
        prefixes = self._isp_get_budget_line_account_prefixes(budget_line)
        if prefixes:
            return any((account.code or '').startswith(prefix) for prefix in prefixes)
        # No COA configured on the budget line/type. In strict mode this is not
        # a valid match; otherwise keep backward compatible analytic-only behavior.
        return not strict

    def _isp_budget_line_match_score(self, budget_line, analytic_ids, account=False, strict_account=False):
        budget_ids = set(self._isp_get_budget_line_analytic_ids(budget_line))
        source_ids = set(analytic_ids or [])
        if not budget_ids or not source_ids:
            return 0
        overlap = len(budget_ids & source_ids)
        if not overlap:
            return 0
        if account and not self._isp_budget_line_matches_account(budget_line, account, strict=strict_account):
            return 0
        score = overlap
        if budget_ids.issubset(source_ids):
            score += 100
        if budget_ids == source_ids:
            score += 1000
        if account:
            account_ids = self._isp_get_budget_line_account_ids(budget_line)
            prefixes = self._isp_get_budget_line_account_prefixes(budget_line)
            if account_ids and account.id in account_ids:
                score += 5000
            elif prefixes and any((account.code or '').startswith(prefix) for prefix in prefixes):
                score += 2500
        planned = 0.0
        for fname in ('planned_amount', 'budget_amount', 'amount'):
            if fname in budget_line._fields:
                planned = abs(budget_line[fname] or 0.0)
                break
        if planned > 0:
            score += 10
        return score

    def _isp_find_budget_line(self, analytic_ids, account=False, date=False, company=False, strict_account=False):
        if not analytic_ids:
            return self.env['budget.line']
        date = self._isp_to_date(date) or fields.Date.context_today(self)
        BudgetLine = self.env['budget.line']
        fields_map = BudgetLine._fields
        domain = []
        if 'date_from' in fields_map:
            domain.append(('date_from', '<=', date))
        elif 'start_date' in fields_map:
            domain.append(('start_date', '<=', date))
        if 'date_to' in fields_map:
            domain.append(('date_to', '>=', date))
        elif 'end_date' in fields_map:
            domain.append(('end_date', '>=', date))
        if company and 'company_id' in fields_map:
            domain += ['|', ('company_id', '=', company.id), ('company_id', '=', False)]
        if 'state' in fields_map:
            domain.append(('state', 'not in', ['draft', 'cancel', 'cancelled']))

        scored = []
        for bl in BudgetLine.search(domain):
            score = self._isp_budget_line_match_score(bl, analytic_ids, account=account, strict_account=strict_account)
            if score:
                scored.append((score, bl.id, bl))
        if not scored:
            return BudgetLine
        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return scored[0][2]

    def _isp_is_line_already_counted(self, line, budget_line):
        if not budget_line or not line or not line.id:
            return False
        try:
            if line._name == 'purchase.request.line' and hasattr(budget_line, '_isp_get_reserved_pr_lines'):
                return line.id in budget_line._isp_get_reserved_pr_lines().ids
            if line._name == 'purchase.order.line' and hasattr(budget_line, '_isp_get_committed_po_lines'):
                return line.id in budget_line._isp_get_committed_po_lines().ids
        except Exception:
            return False
        return False

    def _isp_available_for_source_line(self, line, budget_line, amount=False):
        """Available budget for a transaction line at validation/display time.

        This returns the budget available *before* the current line consumes it.
        Example: budget 13,000 and current PO 13,000 must show available 13,000
        and not be red/over budget. On the Budget form the same PO is still shown
        as PO Reserved, so remaining available there becomes 0.
        """
        if not budget_line:
            return 0.0
        planned = budget_line._isp_planned_amount() if hasattr(budget_line, '_isp_planned_amount') else 0.0
        bill_actual = budget_line._isp_odoo_actual_amount() if hasattr(budget_line, '_isp_odoo_actual_amount') else 0.0

        pr_reserved = 0.0
        po_reserved = 0.0
        current_pr_ids = set()

        if hasattr(budget_line, '_isp_get_reserved_pr_lines'):
            for pr in budget_line._isp_get_reserved_pr_lines():
                if line._name == 'purchase.request.line' and pr.id == line.id:
                    continue
                current_pr_ids.add(pr.id)
                pr_reserved += self._isp_get_line_amount(pr)

        if hasattr(budget_line, '_isp_get_committed_po_lines'):
            for po in budget_line._isp_get_committed_po_lines():
                if line._name == 'purchase.order.line' and po.id == line.id:
                    continue
                # When validating/displaying a PO created from PR, release the
                # linked PR reservation for this current PO.
                if line._name == 'purchase.order.line' and hasattr(line, '_isp_get_linked_purchase_request_lines'):
                    linked_pr_ids = set(line._isp_get_linked_purchase_request_lines().ids)
                    if linked_pr_ids & current_pr_ids:
                        # subtract linked PR amount once from reserved bucket
                        for pr in budget_line._isp_get_reserved_pr_lines().filtered(lambda r: r.id in linked_pr_ids):
                            pr_reserved -= self._isp_get_line_amount(pr)
                            current_pr_ids.discard(pr.id)
                po_reserved += budget_line._isp_get_open_po_amount(po) if hasattr(budget_line, '_isp_get_open_po_amount') else (po.price_subtotal or 0.0)

        return planned - pr_reserved - po_reserved - bill_actual

    def _isp_validate_budget(self, line, budget_line, amount, document_name='Document'):
        if not budget_line:
            analytic_ids = self._isp_get_analytic_account_ids(line)
            account = self._isp_get_expense_account(line)
            if analytic_ids and account and amount:
                raise UserError(_(
                    '%(doc)s tidak menemukan Budget Line.\nAnalytic: %(analytic)s\nCOA: %(account)s\nAmount: %(amount).2f'
                ) % {
                    'doc': document_name,
                    'analytic': ', '.join(map(str, analytic_ids)),
                    'account': account.display_name,
                    'amount': amount,
                })
            return True
        available = self._isp_available_for_source_line(line, budget_line, amount)
        if amount > available:
            raise UserError(_(
                '%(doc)s melebihi budget.\nBudget Line: %(budget)s\nCOA: %(account)s\nAmount: %(amount).2f\nAvailable: %(available).2f'
            ) % {
                'doc': document_name,
                'budget': budget_line.display_name,
                'account': getattr(budget_line, 'isp_account_id', False).display_name if 'isp_account_id' in budget_line._fields and budget_line.isp_account_id else '-',
                'amount': amount,
                'available': available,
            })
        return True
