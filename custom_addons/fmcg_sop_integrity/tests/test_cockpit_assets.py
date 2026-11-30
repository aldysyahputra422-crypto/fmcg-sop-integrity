from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestCockpitAssets(TransactionCase):

    def test_action_and_menu(self):
        action = self.env.ref('fmcg_sop_integrity.action_fmcg_cockpit')
        self.assertEqual(action._name, 'ir.actions.client')
        self.assertEqual(action.tag, 'fmcg_sop_integrity.cockpit')
        menu = self.env.ref('fmcg_sop_integrity.menu_fmcg_cockpit')
        root = self.env.ref('fmcg_sop_integrity.menu_fmcg_sop_root')
        self.assertEqual(menu.parent_id, root)
        self.assertEqual(menu.action, action)
        siblings = root.child_id.sorted('sequence')
        self.assertEqual(siblings[0], menu, "Cockpit must be the first entry")
        self.assertEqual(menu.groups_id, root.groups_id)

    def test_backend_bundle_compiles(self):
        bundle = self.env['ir.qweb']._get_asset_bundle('web.assets_backend', css=True, js=True)
        cockpit_js = [a for a in bundle.javascripts if 'fmcg_sop_integrity/static/src/cockpit' in a.url]
        self.assertTrue(cockpit_js, "cockpit JS is not in web.assets_backend")
        self.assertIn('fmcg_sop_integrity.cockpit', ''.join(a.content for a in cockpit_js))
        cockpit_xml = [t for t in bundle.templates if 'fmcg_sop_integrity/static/src/cockpit' in t.url]
        self.assertTrue(cockpit_xml, "cockpit templates are not in web.assets_backend")
        css = bundle.preprocess_css()
        self.assertFalse(bundle.css_errors, "SCSS errors: %s" % bundle.css_errors)
        self.assertIn('o_fmcg_cockpit', css)

    def test_export_buttons_in_bundle(self):
        bundle = self.env['ir.qweb']._get_asset_bundle('web.assets_backend', css=True, js=True)
        js = ''.join(a.content for a in bundle.javascripts
                     if 'fmcg_sop_integrity/static/src/cockpit' in a.url)
        self.assertIn('action_cockpit_pdf', js)
        self.assertIn('action_cockpit_csv', js)

    def test_copilot_in_bundle(self):
        bundle = self.env['ir.qweb']._get_asset_bundle('web.assets_backend', css=True, js=True)
        js = ''.join(a.content for a in bundle.javascripts
                     if 'fmcg_sop_integrity/static/src/cockpit' in a.url)
        self.assertTrue('fmcg_sop_integrity.Copilot' in js, "Copilot component missing from the bundle")
        xml = ''.join(t.content for t in bundle.templates
                      if 'fmcg_sop_integrity/static/src/cockpit/copilot' in t.url)
        self.assertTrue('t-name="fmcg_sop_integrity.Copilot"' in xml, "Copilot template missing")
        # Plain-text answers only: no t-out/t-raw in the Copilot template.
        self.assertNotIn('t-out', xml)
        self.assertNotIn('t-raw', xml)
        css = bundle.preprocess_css()
        self.assertFalse(bundle.css_errors, "SCSS errors: %s" % bundle.css_errors)
        self.assertIn('o_fmcg_copilot', css)
        self.assertIn('#007AFF', css.upper())
        self.assertIn('#E9E9EB', css.upper())
