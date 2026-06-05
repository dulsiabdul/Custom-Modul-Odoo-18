# -*- coding: utf-8 -*-
{
    'name': 'ISP Budget Control - Inline Odoo Budget Line',
    'version': '18.0.1.0.28',
    'category': 'Accounting/Purchase',
    'summary': 'Extend Odoo Analytic Budget with PR, PO, Receipt and Bill budget control',
    'author': 'dulsiabdul',
    'website': 'https://github.com/dulsiabdul',
    'license': 'LGPL-3',
    'depends': [
        'account_budget',
        'account',
        'analytic',
        'purchase',
        'purchase_stock',
        'purchase_request',
    ],
    'data': [
        'views/account_budget_views.xml',
        'views/purchase_request_views.xml',
        'views/purchase_order_views.xml',
        'views/budget_control_menus.xml',
    ],
    'installable': True,
    'application': True,
    'auto_install': False,
}
