# fmcg_sop_integrity Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An Odoo 18 Community addon that blocks risky FMCG transactions (margin, forecast, credit/overdue, shelf-life), self-corrects vendor lead times, and records every block in an approvable Exception Register.

**Architecture:** Inherit native models (`sale.order`, `stock.picking`, `res.partner`, `product.template`, `product.supplierinfo`) for the four rules; one new model `fmcg.sop.exception` (with `mail.thread`) logs blocks on a separate cursor and carries the override workflow. Executive menu reuses native list/form/pivot/graph views.

**Tech Stack:** Odoo 18 Community, Python 3, PostgreSQL (Postgres.app), `odoo.tests.TransactionCase`.

**Spec:** `docs/superpowers/specs/2026-11-29-fmcg-sop-integrity-design.md`

## Global Constraints

- Addon path: `custom_addons/fmcg_sop_integrity`; technical name `fmcg_sop_integrity`; version `18.0.1.0.0`; license `LGPL-3`.
- `depends`: `sale_management`, `sale_margin`, `sale_stock`, `stock`, `purchase`, `account`, `product_expiry`, `mail`.
- XML: `<list>` never `<tree>`; `invisible=`/`readonly=` expressions, never `attrs`.
- Field prefix `fmcg_` on every new field on a native model (except the spec's `is_sop_manager_approved`).
- Thresholds: margin `0.08` (fraction, block when `< 0.08` via `float_compare(..., precision_digits=4) < 0`); forecast factor `1.5`; `fmcg_max_overdue_days` default `14`; `fmcg_min_shelf_life_days` default `30`.
- Groups: Sales approvals `sales_team.group_sale_manager`; credit/overdue approvals `account.group_account_manager`.
- One DB only (`fmcg_dev`, ~3 GB free SSD). Never commit `odoo/`, `venv/`, `odoo.conf`.
- Run from `/Users/mac/projects/fmcg-erp`. First run uses `-i`, later runs `-u`:
  `venv/bin/python odoo/odoo-bin -c odoo.conf -d fmcg_dev -i fmcg_sop_integrity --test-tags /fmcg_sop_integrity --stop-after-init`
  Single class: `--test-tags /fmcg_sop_integrity:TestSaleGuard`. Pass = log has `0 failed, 0 error(s)` and no `ERROR` lines for the module.
- Tests never use `assertRaises(UserError)` around a blocked action whose register row is asserted (its savepoint rolls the row back); use `self._assert_blocked(func)` from `tests/common.py`.
- Commits: conventional commits, end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Return to vendor of expired stock** (outgoing, destination usage `supplier`) must validate; shelf-life and credit holds apply only when `location_dest_id.usage == 'customer'`. → Task 3 `test_vendor_return_not_held`.
2. **Batch confirm from list view** (two SOs, one bad) must raise and log only the bad one. → Task 2 `test_batch_confirm_logs_only_bad_order`.
3. **Salesman sets `is_sop_manager_approved` via RPC** must get `AccessError`. → Task 2 `test_salesman_cannot_self_approve`.
4. **Repeated clicks on a blocked button** must not spam the register: one open row, `attempt_count` grows. → Task 1 `test_repeat_block_increments_attempts`.
5. **Delivery to a branch address** of an overdue customer must be held (commercial partner). → Task 3 `test_child_address_inherits_hold`.

---

## File Structure

```
custom_addons/fmcg_sop_integrity/
  __init__.py, __manifest__.py
  models/__init__.py
  models/sop_exception.py        # fmcg.sop.exception: logging + override workflow
  models/sale_order.py           # rule 1 + approval write guard
  models/stock_picking.py        # rules 2, 3 (outgoing) and 4 (incoming)
  models/res_partner.py          # SLA fields + fmcg_overdue_amount
  models/product_template.py     # fmcg_forecast_cap
  models/product_supplierinfo.py # lead-time stats + Welford update
  security/ir.model.access.csv
  data/ir_sequence.xml
  data/demo_fmcg.xml
  views/sop_exception_views.xml  # list/form/pivot/graph/search + action
  views/native_views.xml         # inherited forms/lists + watch actions
  views/menu.xml
  tests/__init__.py, tests/common.py
  tests/test_exception_register.py, test_sale_guard.py,
  tests/test_delivery_holds.py, test_lead_time.py, test_override.py
```

---

### Task 1: Scaffold + Exception Register logging

**Files:**
- Create: `__init__.py`, `__manifest__.py`, `models/__init__.py`, `models/sop_exception.py`, `security/ir.model.access.csv`, `data/ir_sequence.xml`, `tests/__init__.py`, `tests/common.py`, `tests/test_exception_register.py`
- Modify: `.gitignore` (add `*.orig`, `.vscode/`, `.idea/`)

**Interfaces:**
- Produces:
  - Model `fmcg.sop.exception` (`_inherit = ['mail.thread']`, `_order = 'id desc'`). Fields: `name` (Char, sequence code `fmcg.sop.exception`, prefix `SOP/%(year)s/`, padding 4), `rule` (Selection `margin, zero_cost, forecast, overdue, credit, shelf_life`), `res_model` (Char), `res_id` (Integer), `document_ref` (Reference, computed from res_model/res_id), `partner_id`, `product_id`, `measured_value` (Float), `threshold` (Float), `message` (Text), `state` (Selection `blocked, requested, approved, rejected`, default `blocked`, tracking), `attempt_count` (Integer, default 1), `last_attempt` (Datetime), `requested_by`, `approved_by` (Many2one `res.users`), `approved_on` (Datetime), `decision_note` (Text), `company_id`.
  - Module constant `OPEN_STATES = ('blocked', 'requested')`.
  - `fmcg.sop.exception._log_failures(record, failures: list[dict]) -> None` — `@api.model`, writes rows on a fresh cursor, no raise.
  - `fmcg.sop.exception._log_and_raise(record, failures: list[dict]) -> None` — `@api.model`. No-op when `failures` is empty; else `_log_failures` then `UserError`. Each dict has keys `rule, message, measured_value, threshold, partner_id, product_id` (ids or False). Writes on a fresh cursor, then raises `UserError("\n".join(messages))`.
  - `tests/common.py`: class `FmcgCommon(TransactionCase)` with `setUpClass` fixtures used by all later tasks: `cls.uom_unit`, `cls.uom_dozen` (`uom.product_uom_dozen`); users `cls.salesman` (`sales_team.group_sale_salesman`), `cls.sale_manager` (`sales_team.group_sale_manager`), `cls.sale_manager2`, `cls.accountant` (`account.group_account_manager`), `cls.stock_user` (`stock.group_stock_user`) — set via `groups_id`; `cls.product_uht` (consu, `is_storable=True`, `tracking='lot'`, `use_expiration_date=True`, `standard_price=3000`, `list_price=4000`, `fmcg_forecast_cap=100`); `cls.customer_mt` (company, `fmcg_min_shelf_life_days=30`) with child contact `cls.customer_mt_branch`; `cls.vendor` with `product.supplierinfo` `cls.seller` on `product_uht`. Helpers: `_assert_blocked(func) -> str` (calls func, fails the test if no `UserError`, returns the message, no savepoint); `_exceptions(record) -> fmcg.sop.exception` (search by res_model/res_id).

- [ ] **Step 1: Write failing tests in `tests/test_exception_register.py`** (`@tagged('post_install', '-at_install')`, class `TestExceptionRegister(FmcgCommon)`)

```python
def test_block_is_logged_and_raised(self):
    so = self.env['sale.order'].create({'partner_id': self.customer_mt.id})
    fail = {'rule': 'margin', 'message': 'Margin 5.00% < 8.00%', 'measured_value': 0.05,
            'threshold': 0.08, 'partner_id': self.customer_mt.id, 'product_id': False}
    msg = self._assert_blocked(lambda: self.env['fmcg.sop.exception']._log_and_raise(so, [fail]))
    self.assertIn('Margin 5.00%', msg)
    row = self._exceptions(so)
    self.assertEqual((len(row), row.rule, row.state, row.attempt_count), (1, 'margin', 'blocked', 1))
    self.assertTrue(row.name.startswith('SOP/'))

def test_repeat_block_increments_attempts(self):
    # same call twice -> still 1 row, attempt_count == 2
def test_empty_failures_is_noop(self):
    # _log_and_raise(so, []) returns None, no row
def test_rejected_row_not_reused(self):
    # row.state='rejected' (sudo write), block again -> 2 rows, new one 'blocked'
```

- [ ] **Step 2: Run, expect FAIL** — `-i fmcg_sop_integrity --test-tags /fmcg_sop_integrity:TestExceptionRegister` → install or `KeyError: 'fmcg.sop.exception'` failure.

- [ ] **Step 3: Implement manifest, ACL, sequence and `_log_and_raise`**

ACL: `base.group_user` read only on `fmcg.sop.exception`; `base.group_system` full. `_log_failures` body (the non-obvious part):

```python
with self.env.registry.cursor() as cr:  # survives the UserError rollback (ir.logging pattern)
    Exc = self.env(cr=cr, su=True)['fmcg.sop.exception']
    for f in failures:
        row = Exc.search([('res_model', '=', record._name), ('res_id', '=', record.id),
                          ('rule', '=', f['rule']), ('state', 'in', OPEN_STATES)], limit=1)
        if row:
            row.write({'attempt_count': row.attempt_count + 1, 'last_attempt': fields.Datetime.now(),
                       'message': f['message'], 'measured_value': f['measured_value']})
        else:
            Exc.create({**f, 'res_model': record._name, 'res_id': record.id,
                        'last_attempt': fields.Datetime.now(), 'company_id': record.company_id.id})
```

`name` default from `ir.sequence.next_by_code` in `create`.

- [ ] **Step 4: Run, expect PASS** (same command).
- [ ] **Step 5: Commit** — `feat(register): add SOP exception register with separate-cursor logging`

---

### Task 2: Sale guard — margin, zero cost, monthly forecast, approval guard

**Files:**
- Create: `models/product_template.py`, `models/sale_order.py`, `tests/test_sale_guard.py`

**Interfaces:**
- Consumes: `_log_and_raise`, `FmcgCommon`.
- Produces: `product.template.fmcg_forecast_cap` (Float, digits `Product Unit of Measure`); `sale.order.is_sop_manager_approved` (Bool, `copy=False`, tracking); `sale.order._fmcg_sop_failures() -> list[dict]`.

- [ ] **Step 1: Write failing tests** (class `TestSaleGuard(FmcgCommon)`; helper `_so(qty, price, uom=None, product=None)` creates a draft SO for `customer_mt` as `salesman`)

```python
def test_low_margin_blocked(self):            # cost 3000, price 3200 (6.25%) -> blocked, row rule 'margin'
def test_margin_exactly_8_passes(self):       # product cost 92, price 100 -> confirms, state 'sale'
def test_zero_cost_blocked(self):             # standard_price 0 -> row rule 'zero_cost'
def test_service_line_ignored(self):          # extra service line cost 0 -> no zero_cost
def test_forecast_month_sum_blocked(self):    # confirmed 100 this month + new 60 -> 'forecast', measured 160, threshold 150
def test_forecast_at_limit_passes(self):      # 100 + 50 = 150 -> confirms
def test_forecast_uom_converted(self):        # 13 dozen (156) blocked; 12 dozen (144) confirms (price per dozen keeps margin)
def test_forecast_other_month_excluded(self): # confirmed 100 with date_order moved to last month + new 100 -> confirms
def test_forecast_other_customer_excluded(self)
def test_manager_approval_skips_guard(self):  # sale_manager writes is_sop_manager_approved=True -> low-margin SO confirms
def test_salesman_cannot_self_approve(self):  # with_user(salesman).write({'is_sop_manager_approved': True}) -> AccessError
def test_line_edit_resets_approval(self):     # approved, then write order_line qty -> flag False
def test_batch_confirm_logs_only_bad_order(self):  # (good|bad).action_confirm() blocked; rows only for bad; good still draft
```

- [ ] **Step 2: Run, expect FAIL** — `-u ... --test-tags /fmcg_sop_integrity:TestSaleGuard`.

- [ ] **Step 3: Implement in `models/sale_order.py`**
  - `action_confirm`: for each order not approved, `failures = order._fmcg_sop_failures()`; if any, `_log_failures(order, failures)` and keep the messages. After the loop, if any messages → one `UserError("\n".join(messages))`. Then `super()`.
  - `_fmcg_sop_failures`: margin on `self.margin_percent`; zero cost per line where `product_id.type == 'consu'` and `purchase_price == 0` and not `display_type`; forecast per product: qty in product UoM (`line.product_uom._compute_quantity(qty, product.uom_id)`) + `search` on `sale.order.line` with domain `state='sale'`, `order_id.partner_id` `child_of` commercial partner, `order_id.date_order` in [first day of month of `fields.Date.context_today(self)`, first day of next month), then sum in Python with each line's qty converted to product UoM (a `search`, not `read_group`, because lines may use different UoMs).
  - Messages: `"%(order)s: margin %.2f%% < 8.00%%"`, `"%(order)s: %(product)s has no cost"`, `"%(order)s: %(product)s %(qty)s exceeds 150%% of monthly forecast cap (%(limit)s)"`.
  - `write`: if `'is_sop_manager_approved' in vals` and `not self.env.su` and user lacks `sales_team.group_sale_manager` → `AccessError`; if `'order_line' in vals` → `vals['is_sop_manager_approved'] = False`.

- [ ] **Step 4: Run, expect PASS**.
- [ ] **Step 5: Commit** — `feat(sale): block low-margin, zero-cost and over-forecast orders`

---

### Task 3: Delivery holds — overdue, credit, shelf-life

**Files:**
- Create: `models/res_partner.py`, `models/stock_picking.py`, `tests/test_delivery_holds.py`

**Interfaces:**
- Consumes: `_log_and_raise`, `FmcgCommon`.
- Produces: `res.partner.fmcg_max_overdue_days` (Integer, default 14), `fmcg_min_shelf_life_days` (Integer, default 30), `fmcg_overdue_amount` (Float, non-stored, `search='_search_fmcg_overdue_amount'`, supports only `('>', 0)`); `res.partner._fmcg_overdue_invoices() -> account.move` (sudo); `stock.picking.fmcg_credit_released` (Bool, `copy=False`, readonly); `stock.picking._fmcg_delivery_failures() -> list[dict]`.

- [ ] **Step 1: Write failing tests** (class `TestDeliveryHolds(FmcgCommon)`; helpers: `_invoice(partner, amount, due_days)` creates + posts `out_invoice` with `invoice_date_due = today + due_days`; `_lot(days)` creates lot with `expiration_date = now + days` and puts 10 units in stock; `_delivery(partner, lot, qty=1)` creates outgoing picking (warehouse out type, dest `stock.stock_location_customers`), confirms, assigns, sets move line `lot_id`, `quantity`, `picked=True`. Validate as `stock_user`.)

```python
def test_overdue_blocked(self):            # invoice due -20 days, max 14 -> rule 'overdue'
def test_overdue_within_tolerance_passes(self)  # due -10 days -> validates (state 'done')
def test_partial_paid_overdue_blocked(self)     # register half payment, due -20 -> blocked
def test_child_address_inherits_hold(self)      # delivery to customer_mt_branch -> blocked 'overdue'
def test_credit_limit_blocked(self):       # credit_limit 1_000_000 (use_partner_credit_limit), invoice 1_500_000 due +30 -> 'credit'
def test_shelf_life_short_blocked(self):   # lot expires in 10 days, SLA 30 -> 'shelf_life', measured 10, threshold 30
def test_shelf_life_ok_passes(self):       # 40 days -> done
def test_lot_without_expiry_blocked(self)  # lot expiration_date False -> 'shelf_life'
def test_vendor_return_not_held(self):     # outgoing to stock.stock_location_suppliers with 10-day lot -> done
def test_credit_released_skips_credit_rules_only(self)  # fmcg_credit_released=True + overdue + short lot -> still 'shelf_life'
def test_overdue_amount_search(self):      # partner search [('fmcg_overdue_amount','>',0)] returns customer_mt
```

- [ ] **Step 2: Run, expect FAIL** — `--test-tags /fmcg_sop_integrity:TestDeliveryHolds`.

- [ ] **Step 3: Implement**
  - `_fmcg_overdue_invoices`: `self.env['account.move'].sudo().search([('move_type','=','out_invoice'), ('state','=','posted'), ('payment_state','in',('not_paid','partial')), ('partner_id','child_of', commercial.id), ('invoice_date_due','<', today - timedelta(days=commercial.fmcg_max_overdue_days))])` with `today = fields.Date.context_today(self)`.
  - `fmcg_overdue_amount` = sum `amount_residual` of those; search method returns `[('id','in', partners with overdue)]` from one grouped search over all overdue candidates (compare due date per partner in Python).
  - `button_validate`: for pickings with `picking_type_code == 'outgoing'` and `location_dest_id.usage == 'customer'`, collect `_fmcg_delivery_failures()`, `_log_failures` per failing picking, raise one combined `UserError` after the loop (same pattern as Task 2); then `super()`.
  - `_fmcg_delivery_failures`: credit/overdue (skipped when `fmcg_credit_released`) on `partner_id.commercial_partner_id.sudo()`; shelf-life per `move_line_ids` with `product_id.use_expiration_date` and `quantity > 0`: no lot or no `expiration_date` → fail; `(lot.expiration_date.date() - today).days < sla` → fail.

- [ ] **Step 4: Run, expect PASS**.
- [ ] **Step 5: Commit** — `feat(stock): hold deliveries on overdue, credit and shelf-life breaches`

---

### Task 4: Self-correcting vendor lead time

**Files:**
- Create: `models/product_supplierinfo.py`, `tests/test_lead_time.py`
- Modify: `models/stock_picking.py` (add `_action_done`)

**Interfaces:**
- Produces: `product.supplierinfo.fmcg_actual_lead_time` (Float, digits (16,2)), `fmcg_delivery_count` (Integer), `fmcg_lead_time_variance` (Float, digits (16,2)); `product.supplierinfo._fmcg_register_lead_time(days: float) -> None` (per record).

- [ ] **Step 1: Write failing tests** (class `TestLeadTime(FmcgCommon)`)

```python
def test_welford_three_samples(self):
    for d in (4.0, 6.0, 8.0):
        self.seller._fmcg_register_lead_time(d)
    self.assertEqual(self.seller.fmcg_delivery_count, 3)
    self.assertAlmostEqual(self.seller.fmcg_actual_lead_time, 6.0)
    self.assertAlmostEqual(self.seller.fmcg_lead_time_variance, 4.0)
    self.assertEqual(self.seller.delay, 6)

def test_single_sample_zero_variance(self)  # one 5.0 -> variance 0.0, delay 5
def test_receipt_updates_seller(self):      # PO confirm, write date_approve = now - 5 days, validate receipt -> count 1, lead ≈ 5.0 (places=1), delay 5
def test_backorder_counts_as_sample(self)   # receive 5 of 10, create backorder, validate backorder -> count 2
def test_no_seller_row_creates_nothing(self) # vendor2 without supplierinfo -> supplierinfo count unchanged
```

- [ ] **Step 2: Run, expect FAIL** — `--test-tags /fmcg_sop_integrity:TestLeadTime`.
- [ ] **Step 3: Implement**
  - `_fmcg_register_lead_time`: Welford using stored variance: `n0 = count; m0 = mean; M2 = var * (n0 - 1) if n0 > 1 else 0; n = n0 + 1; m = m0 + (x - m0) / n; M2 += (x - m0) * (x - m); var = M2 / (n - 1) if n > 1 else 0.0`; write `count, mean, var, delay = round(m)`.
  - `_action_done`: `res = super()`; for done pickings with `picking_type_code == 'incoming'`, `purchase_id.date_approve`, no `return_id`: `x = (date_done - date_approve).total_seconds() / 86400`; sellers = `product.supplierinfo` with `partner_id = purchase_id.partner_id` and `product_tmpl_id in moves.product_id.product_tmpl_id` → `sudo()._fmcg_register_lead_time(x)` once per seller row. Return `res`.
- [ ] **Step 4: Run, expect PASS**.
- [ ] **Step 5: Commit** — `feat(purchase): self-correct vendor lead time from actual receipts`

---

### Task 5: Override workflow with segregation of duties

**Files:**
- Modify: `models/sop_exception.py`
- Create: `tests/test_override.py`

**Interfaces:**
- Consumes: Tasks 1–3.
- Produces: `RULE_GROUPS = {'margin': 'sales_team.group_sale_manager', 'zero_cost': ..., 'forecast': ..., 'overdue': 'account.group_account_manager', 'credit': ..., 'shelf_life': False}`; buttons `action_request_override()`, `action_approve()`, `action_reject()` (each `-> True`).

- [ ] **Step 1: Write failing tests** (class `TestOverride(FmcgCommon)`)

```python
def test_salesman_requests_manager_approves_then_confirms(self)  # row 'approved', approved_by manager, SO confirms
def test_self_approval_refused(self)        # sale_manager requests and approves own -> UserError
def test_wrong_group_refused(self)          # accountant approves margin row -> AccessError
def test_shelf_life_not_approvable(self)    # request on shelf_life row -> UserError
def test_credit_release_by_accountant(self) # overdue row approved by accountant -> picking.fmcg_credit_released, validates
def test_reject_closes_row(self)            # reject -> 'rejected', SO still draft; next confirm opens a new row
def test_approve_requires_requested_state(self)  # approve on 'blocked' -> UserError
```

- [ ] **Step 2: Run, expect FAIL** — `--test-tags /fmcg_sop_integrity:TestOverride`.
- [ ] **Step 3: Implement**
  - `action_request_override`: state must be `blocked`, rule approvable; `self.env[res_model].browse(res_id).check_access('write')`; `sudo().write(state='requested', requested_by=uid)`; `message_post` note.
  - `_check_decider()`: user has `RULE_GROUPS[rule]` else `AccessError`; `env.user != requested_by` else `UserError("Requester cannot approve their own exception")`; state `requested` else `UserError`.
  - `action_approve`: `_check_decider()`; sudo write `approved`, `approved_by`, `approved_on`; set `is_sop_manager_approved=True` (sale.order) or `fmcg_credit_released=True` (stock.picking) on the document with sudo; `message_post`. `action_reject`: same check, state `rejected`.
- [ ] **Step 4: Run, expect PASS**; then full suite `--test-tags /fmcg_sop_integrity`, expect `0 failed, 0 error(s)`.
- [ ] **Step 5: Commit** — `feat(register): add override workflow with segregation of duties`

---

### Task 6: Views and "FMCG S&OP Control" menu

**Files:**
- Create: `views/sop_exception_views.xml`, `views/native_views.xml`, `views/menu.xml`
- Modify: `__manifest__.py` (`data` order: security, sequence, views, menu)

**Interfaces:**
- Produces: actions `action_fmcg_sop_exception`, `action_fmcg_margin_watch`, `action_fmcg_overdue_holds`, `action_fmcg_shelf_life_watch`, `action_fmcg_lead_time`; root menu `menu_fmcg_sop_root` ("FMCG S&OP Control", groups `sales_team.group_sale_salesman,stock.group_stock_user,account.group_account_invoice`).

- [ ] **Step 1:** Register views: list (name, rule, document_ref, partner, measured, threshold, state badge, attempt_count), form (header buttons Request/Approve/Reject with `invisible` on state, statusbar, chatter), pivot (rows `rule`, cols `create_date:month`), graph (bar, count by rule), search (filters Open = `state in (blocked, requested)` default, group by rule/state/partner).
- [ ] **Step 2:** Native inherits: product template form (`fmcg_forecast_cap` in Sales tab), partner form (`fmcg_max_overdue_days`, `fmcg_min_shelf_life_days`, `fmcg_overdue_amount` in Sales & Purchase tab), SO form (`is_sop_manager_approved` readonly unless `sales_team.group_sale_manager`), picking form (`fmcg_credit_released` readonly), supplierinfo list (three lead-time fields).
- [ ] **Step 3:** Watch actions: SO list domain `[('margin_percent','<',0.08),('state','in',('draft','sent'))]`; partner list domain `[('fmcg_overdue_amount','>',0)]`; `stock.lot` list domain `[('expiration_date','<=', (context_today() + relativedelta(days=30)).strftime('%Y-%m-%d'))]`; supplierinfo list sorted by `fmcg_lead_time_variance desc`.
- [ ] **Step 4: Verify** — `-u fmcg_sop_integrity --test-tags /fmcg_sop_integrity --stop-after-init` → no `ParseError`/`ValueError`, tests still `0 failed`; then start server (`venv/bin/python odoo/odoo-bin -c odoo.conf -d fmcg_dev`) and open each menu at `http://localhost:8069` once without client errors.
- [ ] **Step 5: Commit** — `feat(views): add FMCG S&OP Control menu, register and watch views`

---

### Task 7: East Java demo data

**Files:**
- Create: `data/demo_fmcg.xml` (manifest `demo` key)

**Interfaces:**
- Consumes: all fields above. Fictional companies only.

- [ ] **Step 1:** Records: products UHT Milk 200 ml (cost 3000, price 4000, cap 500), Chilled Yogurt 150 g (cost 5500, price 7500, cap 300), Ice Cream Cup 100 ml (cost 4000, price 6000, cap 400), all `tracking='lot'`, `use_expiration_date=True`; vendors "KUD Susu Sejahtera Pasuruan" and "PT Kemasan Prima Sidoarjo" with supplierinfo history (count 4, mean 6.5, variance 2.25, delay 7); customers "PT Minimarket Nusantara Surabaya" (Modern Trade, SLA 30, credit limit 50,000,000 with `use_partner_credit_limit`) and "UD Grosir Arjuna Malang" (General Trade, SLA 7).
- [ ] **Step 2:** Scenarios: posted `out_invoice` for UD Grosir Arjuna dated and due 30 days ago (`<function model="account.move" name="action_post">`); lot `YOG-NEAR` expiring in 10 days with 50 units on hand (quant `inventory_quantity` + `action_apply_inventory`); draft SO low margin (yogurt at 5800); draft SO over forecast (UHT 800 units for PT Minimarket); a draft delivery of `YOG-NEAR` to PT Minimarket.
- [ ] **Step 3: Load demo into the existing DB once** (DB was created without demo):
  `echo "from odoo.modules.loading import force_demo; force_demo(env); env.cr.commit()" | venv/bin/python odoo/odoo-bin shell -c odoo.conf -d fmcg_dev --no-http`
  then `-u fmcg_sop_integrity --stop-after-init`. Expect no errors; the four scenarios exist in the UI.
- [ ] **Step 4: Verify live demo** — confirm each demo SO / validate demo delivery in the UI: each raises the expected block and adds a register row.
- [ ] **Step 5: Commit** — `feat(demo): add East Java FMCG demo scenarios`

---

### Task 8: QA, audit and documentation

**Files:**
- Create: `README.md` (repo root), `docs/UAT_TEST_CASES.md`
- Modify: `docs/SECOND_BRAIN.md`

- [ ] **Step 1:** Full suite → `0 failed, 0 error(s)`; paste the summary line into SECOND_BRAIN.
- [ ] **Step 2:** Run `/ponytail-audit` on `custom_addons/fmcg_sop_integrity`; apply removals; rerun suite.
- [ ] **Step 3:** `docs/UAT_TEST_CASES.md`: one table row per demo scenario and per override path (ID, role, steps, expected result).
- [ ] **Step 4:** `README.md`: problem → control mapping table, architecture diagram (Mermaid: SO/Picking/Receipt → rules → Register → approvers), install/test commands, screenshots placeholder list, references section with only verified citations (DOI/URL); unverified figures from the brief omitted or flagged.
- [ ] **Step 5:** Update SECOND_BRAIN milestones + Obsidian hub `00_Hubs/fmcg-sop-integrity.md`; commit `docs: add README, UAT cases and second brain update`; push only after the user has confirmed the GitHub repo name and visibility.
