{
    'name': 'FMCG S&OP Integrity Controls',
    'version': '18.0.1.2.0',
    'category': 'Sales/Sales',
    'summary': 'Preventive controls and exception register for FMCG sales, stock and purchasing',
    'license': 'LGPL-3',
    'depends': [
        'sale_management', 'sale_margin', 'sale_stock', 'stock',
        'purchase', 'account', 'product_expiry', 'mail',
        'calendar', 'project_todo',
    ],
    'data': [
        'security/ir.model.access.csv',
        'data/ir_sequence.xml',
        'data/calendar_data.xml',
        'views/sop_exception_views.xml',
        'views/native_views.xml',
        'views/cockpit_action.xml',
        'views/calendar_views.xml',
        'views/playbook_views.xml',
        'views/menu.xml',
        'report/executive_report.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'fmcg_sop_integrity/static/src/cockpit/**/*',
        ],
    },
    'demo': [
        'data/demo_fmcg.xml',
        'data/demo_playbook.xml',
    ],
    'installable': True,
    'application': False,
}
