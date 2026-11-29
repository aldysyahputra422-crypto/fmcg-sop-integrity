import datetime as dt

from dateutil.relativedelta import relativedelta

from odoo.tools.safe_eval import datetime as safe_datetime, safe_eval

from .common import FmcgCommon

ACTIONS = [
    'fmcg_sop_integrity.action_fmcg_sop_exception',
    'fmcg_sop_integrity.action_fmcg_margin_watch',
    'fmcg_sop_integrity.action_fmcg_overdue_holds',
    'fmcg_sop_integrity.action_fmcg_shelf_life_watch',
    'fmcg_sop_integrity.action_fmcg_lead_time',
]


class TestViews(FmcgCommon):

    def test_actions_views_and_menus(self):
        for xmlid in ACTIONS:
            action = self.env.ref(xmlid)
            Model = self.env[action.res_model]
            Model.get_views([(False, m) for m in action.view_mode.split(',')])
            domain = safe_eval(action.domain or '[]', {
                'context_today': dt.date.today,
                'relativedelta': relativedelta,
                'datetime': safe_datetime,
            })
            Model.search_count(domain)
        root = self.env.ref('fmcg_sop_integrity.menu_fmcg_sop_root')
        self.assertEqual(root.name, "FMCG S&OP Control")
        self.assertEqual(len(root.child_id), 5)
