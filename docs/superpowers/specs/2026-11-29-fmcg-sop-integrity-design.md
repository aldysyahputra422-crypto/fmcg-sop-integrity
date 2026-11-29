# Design: `fmcg_sop_integrity` (Odoo 18 Community)

Status: draft for approval · 2026-11-29

## 1. Intent

A portfolio module that reads like a Rp100M consulting deliverable for Indonesian FMCG
recruiters (Wings, Indofood, Nestlé, Unilever, Mayora, Yakult, Aice, Paragon). It shows
that the author can turn S&OP policy into ERP controls: block risky transactions at the
moment they happen, route exceptions to the right approver, and leave an audit trail an
internal auditor would sign off on.

Success = a recruiter can open the demo database, click through four live block scenarios,
see who approved what, and read a README that ties each control to a supply-chain failure.

## 2. Goals / non-goals / anti-goals

**Goals**
- Four controls on native flows: margin + forecast guard (SO confirm), credit/overdue hold
  and shelf-life SLA hold (delivery validate), self-correcting vendor lead time (receipt done).
- Exception Register: every block is recorded, can be requested for override, and is
  approved/rejected by the right role with segregation of duties.
- Executive menu "FMCG S&OP Control" with list, form, pivot and graph views.
- East Java demo data with ready-to-click scenarios.
- `TransactionCase` tests for every rule, the register, and the approval rules.

**Non-goals (this version)**
- Per-customer forecast caps (cap lives on `product.template`, same for every customer).
- Multi-company / multi-currency tuning beyond what native fields already handle.
- Shelf-life override: the Modern Trade SLA block is hard (no approval path).
- New dashboards in OWL/JS. Native pivot/graph only.

**Anti-goals (failure even if it "works")**
- A block that a normal user can bypass via RPC or by editing a field.
- Fabricated research citations in README.
- Committing `odoo/`, `venv/` or `odoo.conf` (contains `admin_passwd`).
- Reimplementing what Odoo already computes (margin, receivable, expiry).

## 3. Constraints

- MacBook Air 2019, 8 GB RAM, **3.0 GB free SSD**: one DB (`fmcg_dev`), no extra DBs/filestores.
- Odoo 18 rules: `<list>` not `<tree>`, `invisible=`/`readonly=` expressions (no `attrs`).
- Depends: `sale_management`, `sale_margin`, `sale_stock`, `stock`, `purchase`, `account`, `product_expiry`.
  (`sale_margin` and `product_expiry` are added on purpose: they own the margin and lot
  expiration fields.)

## 4. Approaches considered

| | Approach | Trade-off | Verdict |
|---|---|---|---|
| A | Inherit native models only, filtered native views | Least code; no history of blocks | Kept as the core |
| B | A + `fmcg.sop.exception` log | Audit trail; `UserError` rolls back the log unless written on a separate cursor | Kept as the governance layer |
| C | Soft warnings only (status fields, no block) | Easy, but doesn't stop the risky transaction | Dropped: contradicts the goal |

**Chosen: A + B.** The user asked to combine them. The rollback problem is solved with
Odoo's own pattern (`ir.logging` style): the register row is written on a fresh cursor from
`self.env.registry.cursor()` and committed, then the `UserError` is raised.

## 5. Design

### 5.1 Fields on native models

| Model | Field | Notes |
|---|---|---|
| `product.template` | `fmcg_forecast_cap` (Float, product UoM, per customer per calendar month) | 0 = no cap |
| `sale.order` | `is_sop_manager_approved` (Bool, readonly in view, `copy=False`) | Write allowed only to `sales_team.group_sale_manager`, enforced in `write()` too |
| `res.partner` | `fmcg_max_overdue_days` (Int, default 14), `fmcg_min_shelf_life_days` (Int, default 30) | Read from `commercial_partner_id` |
| `res.partner` | reuse native `credit_limit` + `use_partner_credit_limit` | No `fmcg_credit_limit` field |
| `stock.picking` | `fmcg_credit_released` (Bool, `copy=False`) | Set only by an approved credit/overdue exception |
| `product.supplierinfo` | `fmcg_actual_lead_time` (Float, days), `fmcg_delivery_count` (Int), `fmcg_lead_time_variance` (Float) | Native `delay` is auto-synced |

### 5.2 Rule 1 — Margin & bullwhip guard (`sale.order.action_confirm`)

Skipped when `is_sop_manager_approved`. Otherwise for each order:
- **Margin:** block if `margin_percent < 0.08` (native field is a fraction, tax-excluded,
  UoM- and currency-converted). Also block any line whose `purchase_price == 0` on a
  storable/consumable product: a zero cost makes margin read 100% and hide a costing gap.
  Service/section/note lines are ignored.
- **Forecast (per month):** for each product on the order, sum `product_uom_qty` (converted
  to product UoM) of confirmed `sale.order.line`s (`state = 'sale'`) for the same
  `commercial_partner_id` whose order `date_order` is in the same calendar month, plus this
  order's qty. Block if total > 1.5 × `fmcg_forecast_cap` (cap > 0 only). One `read_group`.
  The month for the order being confirmed is the confirmation month (`context_today`),
  because native `action_confirm` rewrites `date_order` to now.
- Approval resets: any write touching `order_line` sets `is_sop_manager_approved = False`,
  so an approved order can't be inflated afterwards.

### 5.3 Rule 2 — Credit & overdue hold (outgoing `stock.picking.button_validate`)

Only `picking_type_code == 'outgoing'` with `location_dest_id.usage == 'customer'` (so returns to vendors are never held); skipped when
`fmcg_credit_released`. Checks on `partner_id.commercial_partner_id`, read with `sudo()`
(the warehouse user cannot read accounting fields; sudo is read-only here):
- **Overdue:** any `account.move` with `move_type='out_invoice'`, `state='posted'`,
  `payment_state in ('not_paid','partial')`, `invoice_date_due < today - fmcg_max_overdue_days`,
  partner `child_of` the commercial partner. (`in_payment` counts as paid.)
- **Credit:** `use_partner_credit_limit` and `credit > credit_limit` (posted receivable only).

### 5.4 Rule 3 — Shelf-life SLA (outgoing `button_validate`)

For move lines whose product has `use_expiration_date`:
- block if the lot is missing or the lot has no `expiration_date` (fail-safe);
- block if `(expiration_date.date() − today) < fmcg_min_shelf_life_days` of the commercial
  partner. `today` = `fields.Date.context_today` (user tz, Asia/Jakarta in demo).
No override path.

### 5.5 Rule 4 — Self-correcting vendor lead time (`stock.picking._action_done`)

After `super()`, for each done picking with `picking_type_code == 'incoming'`, a
`purchase_id` with `date_approve`, and not a return (`return_id` empty):
- `x = (date_done − date_approve)` in days (float, 2 decimals);
- for each distinct product in its moves, the `product.supplierinfo` rows with
  `partner_id = PO vendor` and that template (all quantity tiers);
- Welford update: `n += 1; mean += (x − mean)/n`, sample variance from stored variance
  (`M2 = var·(n−1)` before, `M2 += (x − old_mean)(x − new_mean)` after, `var = M2/(n−1)`, 0 when n=1);
- `delay = round(mean)`.
No supplierinfo row → nothing is created (no surprise vendor records).
Hooked on `_action_done`, not `button_validate`, so backorder-wizard paths count too.
Each receipt (including backorders) is one sample.

### 5.6 Exception Register (`fmcg.sop.exception`, `mail.thread`)

Fields: `name` (sequence), `rule` (margin / forecast / zero_cost / overdue / credit /
shelf_life), `res_model`, `res_id`, `document_ref` (Reference, computed), `partner_id`,
`product_id`, `measured_value`, `threshold`, `message`, `state`
(`blocked → requested → approved | rejected`), `attempt_count`, `last_attempt`,
`requested_by`, `approved_by`, `approved_on`, `decision_note`.

- **Logging:** each rule failure calls `_log_block()` on a new cursor. If an open row
  (`blocked`/`requested`) exists for the same document + rule, it increments
  `attempt_count` instead of creating a new one. Then `UserError` lists every failed rule.
- **Checks run before `super()`** in `action_confirm` / `button_validate`, so the outer
  transaction holds no row locks the logging cursor could wait on.
- One row per failed rule. "Open" = `blocked`/`requested`; `approved`/`rejected` are closed,
  and a later block after a rejection opens a new row.
- Users have read-only ACL on the register; logging, request and decision methods check
  the caller's rights and then write with `sudo()`.
- `fmcg_credit_released` is `copy=False`, so a backorder needs its own release.
- **Request:** the document owner clicks "Request override" (normal transaction) → `requested`.
- **Approve / reject:** margin, forecast, zero_cost → `sales_team.group_sale_manager`;
  overdue, credit → `account.group_account_manager`; shelf_life → not approvable.
  **Segregation of duties:** approver ≠ `requested_by`. Approving sets
  `is_sop_manager_approved` on the SO or `fmcg_credit_released` on the picking.
- Access: users read/create via the logging method only; no unlink for non-admins.

### 5.7 Executive menu "FMCG S&OP Control"

- **Exception Register:** list, form (with chatter and approve/reject buttons), pivot
  (rule × month), graph (count by rule). Default filter: open.
- **Margin Watch:** `sale.order` list filtered `margin_percent < 0.08`.
- **Credit & Overdue Holds:** `res.partner` list with computed `fmcg_overdue_amount`
  (non-stored, with `search` method for the filter).
- **Shelf-Life Watch:** `stock.lot` list, filter on `expiration_date` within 30 days.
- **Vendor Lead Time:** `product.supplierinfo` list with mean, count, variance, `delay`.

### 5.8 Demo data (`data/demo_fmcg.xml`, demo only)

Fictional East Java companies (no real retailer names):
- Products: UHT Milk 200 ml, Chilled Yogurt 150 g, Ice Cream Cup 100 ml (lot + expiry
  tracked, caps set).
- Vendors: a dairy cooperative (Pasuruan) and a packaging supplier (Sidoarjo), with
  supplierinfo rows seeded with lead-time history.
- Customers: a Modern Trade minimarket chain (Surabaya; 30-day SLA, credit limit), a
  General Trade wholesaler (Malang; 7-day SLA) with a posted invoice due 30 days ago.
- Scenarios: a low-margin quotation, an over-forecast quotation, a near-expiry lot
  (10 days) with stock on hand, a delivery to the overdue customer.

### 5.9 Tests (`tests/`, `TransactionCase`, tag `fmcg_sop_integrity`)

One file per rule plus `test_exception_register.py`: pass and block cases, zero cost,
UoM conversion in the forecast sum, cross-month orders excluded, child-address delivery,
`in_payment` not overdue, missing lot/expiry, return receipts ignored, Welford values for
three receipts, approval reset on line edit, segregation of duties, non-manager cannot
write `is_sop_manager_approved`.

## 6. Left to the builder

- How tests assert register rows written on the separate cursor (in test mode the registry
  returns a `TestCursor` on the same transaction; `assertRaises` uses a savepoint that may
  roll the row back, so catch `UserError` manually where the row is asserted).
- Sequence prefix, field labels, menu icons, view layout details.
- How demo lead-time history and the overdue invoice are produced (XML `function` calls).

## 7. Documentation & honesty

README and `docs/SECOND_BRAIN.md` cite only references with a full citation the user
provides or that can be verified (DOI/URL). Unverified figures are marked as such or left out.
