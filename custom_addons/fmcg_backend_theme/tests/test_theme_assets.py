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

    def test_backend_bundle_styles_dashboards_and_discuss(self):
        bundle = self.env['ir.qweb']._get_asset_bundle('web.assets_backend', css=True, js=False)
        css = bundle.preprocess_css()
        self.assertFalse(bundle.css_errors, "SCSS errors: %s" % bundle.css_errors)
        # Selector pairs only the theme produces (Odoo never prefixes these
        # app classes with .o_web_client .o_action_manager).
        for needle in (
            '.o_web_client .o_action_manager .o_spreadsheet_dashboard_action',
            '.o_spreadsheet_dashboard_search_panel .o_search_panel_category_value.active',
            '.o_web_client .o_action_manager .o-mail-Discuss:not(.flex-column)',
            '.o_web_client .o-mail-DiscussSidebar .o-mail-DiscussSidebar-item.o-active',
            '.o_web_client .o-mail-Discuss .o-mail-Composer .o-mail-Composer-coreMain > .o-mail-Composer-bg',
        ):
            self.assertIn(needle, css, "theme selector %r missing from web.assets_backend" % needle)

    def test_pivot_card_scrolls_instead_of_clipping(self):
        """Regression: the rounded pivot card used overflow: hidden, which cut off the
        right-hand columns of wide pivot tables with no way to scroll to them."""
        bundle = self.env['ir.qweb']._get_asset_bundle('web.assets_backend', css=True, js=False)
        css = bundle.preprocess_css().replace('\n', ' ')
        import re
        rules = re.findall(r'([^{}]*\.o_pivot_view > \.o_content \.o_pivot\s*)\{([^}]*)\}', css)
        self.assertTrue(rules, "theme pivot rule missing")
        theme = [(sel, body) for sel, body in rules if '.o_web_client' in sel]
        for selector, body in theme:
            self.assertNotIn('overflow: hidden', body, selector)
        self.assertTrue(any('overflow: auto' in body for _sel, body in theme),
                        "the theme's pivot card must scroll (overflow: auto)")
