from .common import FmcgCommon
from .test_views import TestViews

CAL_ACTIONS = [
    'fmcg_sop_integrity.action_fmcg_calendar_expiries',
    'fmcg_sop_integrity.action_fmcg_calendar_receipts',
    'fmcg_sop_integrity.action_fmcg_sop_meetings',
    'fmcg_sop_integrity.action_fmcg_distributor_visits',
]


class TestCalendarVisits(FmcgCommon):

    def test_actions_have_calendar_and_valid_views(self):
        check = TestViews._check_action
        for xmlid in CAL_ACTIONS:
            action = self.env.ref(xmlid)
            self.assertIn('calendar', action.view_mode, xmlid)
            check(self, self.env, xmlid)
            check(self, self.env(user=self.salesman), xmlid)

    def test_event_types_and_filters(self):
        meeting = self.env.ref('fmcg_sop_integrity.event_type_sop_meeting')
        visit = self.env.ref('fmcg_sop_integrity.event_type_distributor_visit')
        self.assertEqual(meeting.name, "S&OP Review")
        self.assertEqual(visit.name, "Kunjungan Distributor")
        act = self.env.ref('fmcg_sop_integrity.action_fmcg_distributor_visits')
        self.assertIn('categ_ids', act.domain)
        self.assertIn('default_categ_ids', act.context)

    def test_schedule_visit_action(self):
        visit = self.env.ref('fmcg_sop_integrity.event_type_distributor_visit')
        user = self.salesman
        action = self.customer_mt.with_user(user).action_fmcg_schedule_visit()
        self.assertEqual(action['res_model'], 'calendar.event')
        ctx = action['context']
        self.assertEqual(ctx['default_categ_ids'], [(6, 0, [visit.id])])
        self.assertEqual(
            ctx['default_partner_ids'], [(6, 0, [self.customer_mt.id, user.partner_id.id])])
        self.assertEqual(ctx['default_name'], "Kunjungan: Modern Trade Customer")
        self.assertEqual(ctx['default_user_id'], user.id)
        self.assertEqual(ctx['default_duration'], 1.0)

    def test_receipts_domain_excludes_done_and_cancel(self):
        act = self.env.ref('fmcg_sop_integrity.action_fmcg_calendar_receipts')
        self.assertIn('done', act.domain)
        self.assertIn('cancel', act.domain)
        pick_in = self.env.ref('stock.picking_type_in')
        make = lambda: self.env['stock.picking'].create({
            'picking_type_id': pick_in.id, 'partner_id': self.vendor.id,
            'location_id': self.suppliers.id, 'location_dest_id': self.stock_location.id})
        draft, cancelled = make(), make()
        cancelled.action_cancel()
        from odoo.tools.safe_eval import safe_eval
        found = self.env['stock.picking'].search(safe_eval(act.domain))
        self.assertIn(draft, found)
        self.assertNotIn(cancelled, found)

    def test_menu_under_fmcg_root(self):
        root = self.env.ref('fmcg_sop_integrity.menu_fmcg_sop_root')
        parent = self.env.ref('fmcg_sop_integrity.menu_fmcg_calendar')
        self.assertEqual(parent.name, "S&OP Calendar")
        self.assertEqual(parent.parent_id, root)
        self.assertEqual(len(parent.child_id), 4)
