# -*- coding: utf-8 -*-
import re

from odoo import models


class IspBudgetViewPatch(models.AbstractModel):
    _name = 'isp.budget.view.patch'
    _description = 'ISP Budget View Patch Helper'

    def _patch_budget_line_views(self):
        View = self.env['ir.ui.view'].sudo()
        fields_block = '''
                <field name="isp_account_id" string="COA" optional="show"/>
                <field name="isp_pr_reserved_count" string="PR Count"/>
                <button name="action_view_isp_pr_reserved_lines" type="object" string="Open PR" class="btn-link" title="Open PR Reserved Lines" invisible="isp_pr_reserved_count == 0"/>
                <field name="isp_pr_reserved_amount" string="PR Reserved" sum="PR Reserved"/>
                <field name="isp_po_committed_count" string="PO Count"/>
                <button name="action_view_isp_po_committed_lines" type="object" string="Open PO" class="btn-link" title="Open PO Reserved Lines" invisible="isp_po_committed_count == 0"/>
                <field name="isp_po_committed_amount" string="PO Reserved" sum="PO Reserved"/>
                <field name="isp_received_amount" string="Received" sum="Received"/>
                <field name="isp_bill_actual_amount" string="Vendor Bill Actual" sum="Vendor Bill Actual"/>
                <field name="isp_budget_reserved_amount" string="Budget Reserve" sum="Budget Reserve"/>
                <field name="isp_actual_budget_amount" string="Actual Budget" sum="Actual Budget"/>
                <field name="isp_available_amount" string="Available Budget" sum="Available Budget"/>
'''
        form_block = '''
                    <group string="Purchase Budget Control">
                        <field name="isp_account_id"/>
                        <field name="isp_pr_reserved_count" readonly="1"/>
                        <field name="isp_pr_reserved_amount" readonly="1"/>
                        <field name="isp_po_committed_count" readonly="1"/>
                        <field name="isp_po_committed_amount" readonly="1"/>
                        <field name="isp_received_amount" readonly="1"/>
                        <field name="isp_bill_actual_amount" readonly="1"/>
                        <field name="isp_budget_reserved_amount" readonly="1"/>
                        <field name="isp_actual_budget_amount" readonly="1"/>
                        <field name="isp_available_amount" readonly="1"/>
                    </group>
'''
        button_box = '''
                    <div class="oe_button_box" name="isp_budget_button_box">
                        <button name="action_view_isp_pr_reserved_lines" type="object" class="oe_stat_button" icon="fa-list">
                            <field name="isp_pr_reserved_count" widget="statinfo" string="PR Reserved"/>
                        </button>
                        <button name="action_view_isp_po_committed_lines" type="object" class="oe_stat_button" icon="fa-shopping-cart">
                            <field name="isp_po_committed_count" widget="statinfo" string="PO Committed"/>
                        </button>
                    </div>
'''
        for view in View.search([('model', '=', 'budget.line'), ('type', 'in', ['list', 'form'])]):
            arch = view.arch_db or ''
            hidden_arch = self._hide_odoo_committed_columns(arch)
            if hidden_arch != arch:
                try:
                    view.write({'arch_db': hidden_arch})
                    arch = hidden_arch
                except Exception:
                    pass
            if 'isp_pr_reserved_amount' in arch:
                new_arch = self._ensure_budget_coa_field(arch)
                new_arch = self._ensure_budget_totals_fields(new_arch)
                if new_arch != arch:
                    try:
                        view.write({'arch_db': new_arch})
                    except Exception:
                        pass
                continue
            new_arch = arch
            if view.type == 'list' and '</list>' in arch:
                new_arch = arch.replace('</list>', fields_block + '            </list>', 1)
            elif view.type == 'form' and '</sheet>' in arch:
                if 'oe_button_box' in arch:
                    new_arch = arch.replace('</sheet>', form_block + '                </sheet>', 1)
                else:
                    new_arch = arch.replace('<sheet>', '<sheet>' + button_box, 1)
                    new_arch = new_arch.replace('</sheet>', form_block + '                </sheet>', 1)
            if new_arch != arch:
                try:
                    view.write({'arch_db': new_arch})
                except Exception:
                    # Do not block module update if one customized view cannot be patched.
                    pass
        self._patch_parent_budget_views()




    def _add_attr_to_field_tag(self, tag, attr_name, attr_value):
        """Add/replace an XML attribute inside a single <field .../> tag."""
        if attr_name in tag:
            return re.sub(r'%s="[^"]*"' % re.escape(attr_name), '%s="%s"' % (attr_name, attr_value), tag)
        if tag.endswith('/>'):
            return tag[:-2] + ' %s="%s"/>' % (attr_name, attr_value)
        if tag.endswith('>'):
            return tag[:-1] + ' %s="%s">' % (attr_name, attr_value)
        return tag

    def _hide_odoo_committed_columns(self, arch):
        """Hide Odoo native analytic-only Budget columns in the Budget form/list.

        Odoo native Committed/Achieved/Theoretical amounts are analytic-only in
        some Odoo 18 builds. This module adds COA-aware PR/PO/Bill columns, so
        hide native columns to avoid showing values from unrelated COA.
        """
        for fname in ('committed_amount', 'committed_percentage', 'achieved_amount', 'achieved_percentage', 'theoretical_amount', 'theoretical_percentage'):
            pattern = r'<field\s+[^>]*name="%s"[^>]*/?>' % re.escape(fname)
            def repl(match):
                tag = match.group(0)
                tag = self._add_attr_to_field_tag(tag, 'optional', 'hide')
                tag = self._add_attr_to_field_tag(tag, 'column_invisible', 'True')
                tag = self._add_attr_to_field_tag(tag, 'invisible', 'True')
                return tag
            arch = re.sub(pattern, repl, arch)
        return arch

    def _ensure_budget_totals_fields(self, arch):
        """Ensure Budget Reserve and Actual Budget columns exist on already-patched views."""
        if 'name="isp_budget_reserved_amount"' in arch and 'name="isp_actual_budget_amount"' in arch:
            return arch
        insert = ''
        if 'name="isp_budget_reserved_amount"' not in arch:
            insert += '<field name="isp_budget_reserved_amount" string="Budget Reserve" optional="show" sum="Budget Reserve"/>\n                '
        if 'name="isp_actual_budget_amount"' not in arch:
            insert += '<field name="isp_actual_budget_amount" string="Actual Budget" optional="show" sum="Actual Budget"/>\n                '
        for marker in ['<field name="isp_available_amount"', '<field name="isp_bill_actual_amount"']:
            pos = arch.find(marker)
            if pos >= 0:
                if marker.startswith('<field name="isp_bill_actual_amount'):
                    end = arch.find('/>', pos)
                    if end >= 0:
                        return arch[:end + 2] + '\n                ' + insert + arch[end + 2:]
                return arch[:pos] + insert + arch[pos:]
        return arch

    def _ensure_budget_coa_field(self, arch):
        """Ensure COA field is visible on already-patched budget views."""
        if 'name="isp_account_id"' in arch:
            return arch
        coa_field = '<field name="isp_account_id" string="COA" optional="show"/>\n                '
        for marker in ['<field name="isp_pr_reserved_count"', '<field name="isp_pr_reserved_amount"']:
            pos = arch.find(marker)
            if pos >= 0:
                return arch[:pos] + coa_field + arch[pos:]
        return arch

    def _ensure_inline_action_buttons(self, arch):
        """Add clickable Open PR/Open PO columns if an older patched view only has count fields."""
        if 'action_view_isp_pr_reserved_lines' not in arch and 'name="isp_pr_reserved_count"' in arch:
            marker = '<field name="isp_pr_reserved_count"'
            pos = arch.find(marker)
            if pos >= 0:
                end = arch.find('/>', pos)
                if end >= 0:
                    button = '\n                <button name="action_view_isp_pr_reserved_lines" type="object" string="Open PR" class="btn-link" title="Open PR Reserved Lines" invisible="isp_pr_reserved_count == 0"/>'
                    arch = arch[:end + 2] + button + arch[end + 2:]
        if 'action_view_isp_po_committed_lines' not in arch and 'name="isp_po_committed_count"' in arch:
            marker = '<field name="isp_po_committed_count"'
            pos = arch.find(marker)
            if pos >= 0:
                end = arch.find('/>', pos)
                if end >= 0:
                    button = '\n                <button name="action_view_isp_po_committed_lines" type="object" string="Open PO" class="btn-link" title="Open PO Reserved Lines" invisible="isp_po_committed_count == 0"/>'
                    arch = arch[:end + 2] + button + arch[end + 2:]
        return arch

    def _inject_into_budget_line_list_arch(self, arch):
        """Inject ISP fields into the inline budget lines list used inside the Odoo Budget form."""
        if 'isp_pr_reserved_amount' in arch:
            return arch
        fields_block = '''
                <field name="isp_account_id" string="COA" optional="show"/>
                <field name="isp_pr_reserved_count" string="PR Cnt" optional="show"/>
                <button name="action_view_isp_pr_reserved_lines" type="object" string="Open PR" class="btn-link" title="Open PR Reserved Lines" invisible="isp_pr_reserved_count == 0"/>
                <field name="isp_pr_reserved_amount" string="PR Reserved" optional="show" sum="PR Reserved"/>
                <field name="isp_po_committed_count" string="PO Cnt" optional="show"/>
                <button name="action_view_isp_po_committed_lines" type="object" string="Open PO" class="btn-link" title="Open PO Reserved Lines" invisible="isp_po_committed_count == 0"/>
                <field name="isp_po_committed_amount" string="PO Reserved" optional="show" sum="PO Reserved"/>
                <field name="isp_received_amount" string="Received" optional="show" sum="Received"/>
                <field name="isp_bill_actual_amount" string="Bill Actual" optional="show" sum="Bill Actual"/>
                <field name="isp_budget_reserved_amount" string="Budget Reserve" optional="show" sum="Budget Reserve"/>
                <field name="isp_actual_budget_amount" string="Actual Budget" optional="show" sum="Actual Budget"/>
                <field name="isp_available_amount" string="Available Budget" optional="show" sum="Available Budget"/>
'''
        # Prefer insert after achieved/committed fields in a list view.
        for marker in [
            '<field name="achieved_amount"',
            '<field name="committed_amount"',
            '<field name="planned_amount"',
            '<field name="budget_amount"',
        ]:
            pos = arch.find(marker)
            if pos >= 0:
                end = arch.find('/>', pos)
                if end >= 0:
                    return arch[:end + 2] + fields_block + arch[end + 2:]
        if '</list>' in arch:
            return arch.replace('</list>', fields_block + '            </list>', 1)
        return arch

    def _patch_parent_budget_views(self):
        View = self.env['ir.ui.view'].sudo()
        # The Budget form in Odoo 18 uses an embedded <list> for budget.line,
        # so patch parent views too, not only model=budget.line views.
        candidates = View.search([
            ('type', '=', 'form'),
            '|', '|',
            ('arch_db', 'ilike', 'budget_line'),
            ('arch_db', 'ilike', 'committed_amount'),
            ('arch_db', 'ilike', 'achieved_amount'),
        ])
        for view in candidates:
            arch = view.arch_db or ''
            hidden_arch = self._hide_odoo_committed_columns(arch)
            if hidden_arch != arch:
                try:
                    view.write({'arch_db': hidden_arch})
                    arch = hidden_arch
                except Exception:
                    pass
            if 'isp_pr_reserved_amount' in arch:
                new_arch = self._ensure_inline_action_buttons(arch)
                new_arch = self._ensure_budget_coa_field(new_arch)
                new_arch = self._ensure_budget_totals_fields(new_arch)
                if new_arch != arch:
                    try:
                        view.write({'arch_db': new_arch})
                    except Exception:
                        pass
                continue
            if not (('<list' in arch and '</list>' in arch) and ('committed_amount' in arch or 'achieved_amount' in arch or 'budget_line' in arch)):
                continue
            try:
                new_arch = self._inject_into_budget_line_list_arch(arch)
                if new_arch != arch:
                    view.write({'arch_db': new_arch})
            except Exception:
                pass

    def _patch_purchase_order_line_color_views(self):
        """Neutralize red row/field decoration on Purchase Order lines caused by budget UI.

        Budget exceeded is already shown by the explicit field `isp_budget_exceeded` and
        by server-side validation. In Odoo list views, any `decoration-danger` on the
        embedded order_line list can turn the whole PO line red even when
        Amount <= Available Budget, which is misleading for this budget workflow.
        """
        View = self.env['ir.ui.view'].sudo()
        candidates = View.search([
            ('type', '=', 'form'),
            ('model', '=', 'purchase.order'),
            ('arch_db', 'ilike', 'order_line'),
        ])
        for view in candidates:
            arch = view.arch_db or ''
            if 'decoration-danger' not in arch:
                continue
            new_arch = re.sub(r'\s+decoration-danger="[^"]*"', ' decoration-danger="False"', arch)
            if new_arch != arch:
                try:
                    view.write({'arch_db': new_arch})
                except Exception:
                    pass

