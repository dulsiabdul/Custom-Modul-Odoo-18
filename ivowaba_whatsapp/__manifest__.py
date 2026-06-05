{
    'name': 'iVoWaba WhatsApp Integration',
    'version': '18.0.1.0.0',
    'category': 'Marketing/WhatsApp',
    'summary': 'Integrasi WhatsApp Business API iVoWaba untuk Odoo 18 EE',
    'images': ['static/description/icon.png'],
    'description': """
        Modul ini mengintegrasikan WhatsApp Business API dari iVoWaba 
        ke dalam Odoo 18 Enterprise Edition untuk:
        - Mengirim pesan teks, template, media, lokasi, dan kontak
        - Menerima pesan masuk via webhook
        - Manajemen template pesan WhatsApp
        - Validasi kontak WhatsApp (deprecated di IVOWBA; hanya legacy)
        - Tracking status pesan (sent, delivered, read, failed)
        - Conversion API /api/v1/events
    """,
    'author': 'dulsiabdul',
    'website': 'https://gitlab.com/dulsiabdul',
    'license': 'OPL-1',
    'depends': [
        'base',
        'mail',
        'contacts',
        'account',
    ],
    'data': [
        # SECURITY FIRST
        'security/ivowaba_security.xml',
        'security/ir.model.access.csv',

        # BASE DATA
        'data/ivowaba_sequence.xml',

        # MODELS VIEWS (harus sebelum cron kalau cron pakai model_id)
        'views/ivowaba_config_views.xml',
        'views/ivowaba_notification_views.xml',
        'views/ivowaba_template_views.xml',
        'views/ivowaba_message_views.xml',
        'views/ivowaba_contact_views.xml',
        'views/ivowaba_broadcast_views.xml',
        'views/ivowaba_conversion_event_views.xml',
        'views/res_partner_inherit.xml',
        'views/account_move_inherit.xml',
        'views/res_company_view.xml',
        'views/ivowaba_conversation_views.xml',

        # WIZARD
        'wizard/ivowaba_send_message_wizard_views.xml',
        'wizard/ivowaba_send_wa_invoice_wizard_views.xml',

        # CRON LAST (IMPORTANT)
        'data/ir_cron_data.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'ivowaba_whatsapp/static/src/css/whatsapp_chat.css',
            'ivowaba_whatsapp/static/src/js/whatsapp_chat.js',
        ],
    },
    'external_dependencies': {
        'python': ['requests'],
    },
    'installable': True,
    'application': True,
    'auto_install': False,
}