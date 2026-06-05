# -*- coding: utf-8 -*-
from odoo import fields, models


class StockMove(models.Model):
    _inherit = 'stock.move'

    isp_budget_currency_id = fields.Many2one(
        'res.currency',
        string='Budget Currency',
        related='company_id.currency_id',
        readonly=True,
        store=False,
    )
    isp_budget_line_id = fields.Many2one(
        'budget.line',
        string='Budget Line',
        compute='_compute_isp_budget',
    )
    isp_received_budget_amount = fields.Monetary(
        string='Received Budget Amount',
        compute='_compute_isp_budget',
        currency_field='isp_budget_currency_id',
    )

    def _compute_isp_budget(self):
        for move in self:
            po_line = move.purchase_line_id if 'purchase_line_id' in move._fields else False
            move.isp_budget_line_id = po_line.isp_budget_line_id if po_line else False
            if po_line:
                qty = move.quantity if 'quantity' in move._fields else move.product_uom_qty
                move.isp_received_budget_amount = qty * (po_line.price_unit or 0.0)
            else:
                move.isp_received_budget_amount = 0.0
