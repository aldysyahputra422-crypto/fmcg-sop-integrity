from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestThemeAssets(TransactionCase):

    def test_backend_bundle_compiles_with_theme(self):
        bundle = self.env['ir.qweb']._get_asset_bundle('web.assets_backend', css=True, js=False)
        css = bundle.preprocess_css()
        self.assertFalse(bundle.css_errors, "SCSS errors: %s" % bundle.css_errors)
        self.assertTrue('o_fmcg_theme_marker' in css, "theme stylesheet is not in web.assets_backend")
        # Navbar colour comes from the theme's primary variables (compiled lowercase).
        self.assertTrue('#18181b' in css, "navbar colour #18181b not in compiled CSS")
        # The cockpit keeps its own stylesheet.
        self.assertTrue('o_fmcg_cockpit' in css, "cockpit stylesheet missing")
