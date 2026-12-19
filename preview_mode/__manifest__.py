{
    'name': 'Preview Mode',
    'summary': 'Shows what a button click will create, change or delete, and where, before you confirm it',
    'version': '17.0.1.1.1',
    'category': 'Productivity',
    'author': 'Samy Mostafa Shaawat',
    'website': 'https://github.com/SamyShaawat/preview_mode',
    'maintainer': 'Samy Mostafa Shaawat',
    'maintainers': ['SamyShaawat'],
    'license': 'LGPL-3',
    'depends': ['base', 'web'],
    # PORT: Odoo 20 has one ACL file with a domain (ir.access.csv); 16 to 19 use ir.model.access + an ir.rule.
    'data': ['security/ir.model.access.csv', 'security/preview_mode_security.xml'],
    'assets': {
        'web.assets_backend': [
            'preview_mode/static/src/**/*',
        ],
        'web.assets_tests': [
            'preview_mode/static/tests/tours/**/*',
        ],
    },
    # The Store shows the first image on the module page and the first one ending in
    # _screenshot on the listing card: the animated demo (2:1) is both.
    'images': [
        'static/description/main_screenshot.gif',
        'static/description/banner.png',
        'static/description/main_screenshot.png',
        'static/description/popup-create.png',
        'static/description/popup-journal.png',
        'static/description/popup-archive.png',
        'static/description/popup-fails.png',
        'static/description/popup-arabic.png',
        'static/description/toast-created.png',
    ],
    'post_load': 'post_load',
    'installable': True,
    # A background tool, not an app of its own: no menu, no entry in the Apps filter "Applications".
    'application': False,
}
