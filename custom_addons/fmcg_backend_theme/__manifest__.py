{
    'name': 'FMCG Backend Theme',
    'version': '18.0.1.0.0',
    'category': 'Hidden/Tools',
    'summary': "Suite-wide backend look in the S&OP Control Cockpit's visual language",
    'license': 'LGPL-3',
    'depends': ['web', 'mail'],
    'data': [],
    'assets': {
        'web._assets_primary_variables': [
            ('prepend', 'fmcg_backend_theme/static/src/scss/primary_variables.scss'),
        ],
        'web.assets_backend': [
            'fmcg_backend_theme/static/src/scss/backend.scss',
        ],
    },
    'installable': True,
    'application': False,
}
