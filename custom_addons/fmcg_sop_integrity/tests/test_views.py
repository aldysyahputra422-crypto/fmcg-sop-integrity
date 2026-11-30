import datetime as dt

from dateutil.relativedelta import relativedelta

from odoo.tools.safe_eval import datetime as safe_datetime, safe_eval

from odoo.tests import Form

from .common import FmcgCommon

ACTIONS = [
    'fmcg_sop_integrity.action_fmcg_sop_exception',
    'fmcg_sop_integrity.action_fmcg_margin_watch',
    'fmcg_sop_integrity.action_fmcg_overdue_holds',
    'fmcg_sop_integrity.action_fmcg_shelf_life_watch',
    'fmcg_sop_integrity.action_fmcg_lead_time',
    'fmcg_sop_integrity.action_fmcg_playbook',
]


class TestViews(FmcgCommon):

    def _check_action(self, env, xmlid):
        action = env.ref(xmlid)
        Model = env[action.res_model]
        views = [(view_id, vtype) for view_id, vtype in action.views]
        views.append((action.search_view_id.id or False, 'search'))
        Model.get_views(views)
        # get_views tolerates unknown fields in a stored arch: re-run the view validator.
        for view_id, _vtype in views:
            if view_id:
                env['ir.ui.view'].sudo().browse(view_id)._check_xml()
        domain = safe_eval(action.domain or '[]', {
            'context_today': dt.date.today,
            'relativedelta': relativedelta,
            'datetime': safe_datetime,
        })
        Model.search_count(domain)

    def test_actions_views_and_menus(self):
        for xmlid in ACTIONS:
            self._check_action(self.env, xmlid)
        self._check_action(self.env(user=self.salesman), ACTIONS[2])
        root = self.env.ref('fmcg_sop_integrity.menu_fmcg_sop_root')
        self.assertEqual(root.name, "FMCG S&OP Control")
        self.assertEqual(len(root.child_id), 8)  # Cockpit + 5 lists + S&OP Calendar + Playbook

    def test_new_partner_form_opens_and_saves(self):
        self.assertEqual(self.env['res.partner'].new({'name': 'x'}).fmcg_overdue_amount, 0)
        with Form(self.env['res.partner']) as form:
            form.name = 'Brand New Customer'
        self.assertEqual(form.record.fmcg_overdue_amount, 0)
