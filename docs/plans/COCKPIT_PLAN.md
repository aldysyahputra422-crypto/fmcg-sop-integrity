# S&OP Cockpit, Copilot & Working-Capital Engines — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an executive Bento cockpit (OWL client action), an iMessage-style rule-based S&OP Copilot, and two engines (dynamic safety stock, Rupiah protected / working capital at risk) to `fmcg_sop_integrity`, plus research and demo-video docs.

**Architecture:** Engines are Python methods/computed fields on existing models; one aggregate method `fmcg.sop.exception.cockpit_data(period)` feeds the UI; `fmcg.sop.copilot` (AbstractModel) maps text to fixed ORM queries. UI is one OWL client action (`static/src/cockpit/`) with a child Copilot component, Chart.js loaded from Odoo's `web.chartjs_lib`.

**Tech Stack:** Odoo 18 Community, Python 3, OWL 2, SCSS, `odoo.tests.TransactionCase`.

**Spec:** `docs/superpowers/specs/2026-11-29-fmcg-cockpit-copilot-design.md` (read it; this plan argues from it).

## Global Constraints

- Branch `feat/cockpit-copilot`; addon `custom_addons/fmcg_sop_integrity`; bump version to `18.0.1.1.0`.
- Run from `/Users/mac/projects/fmcg-erp`: `venv/bin/python odoo/odoo-bin -c odoo.conf -d fmcg_dev -u fmcg_sop_integrity --test-tags /fmcg_sop_integrity --http-port 8070 --stop-after-init`. Focused: `/fmcg_sop_integrity:ClassName`. The user's Odoo holds :8069 — never stop it. One Odoo process at a time (8 GB RAM).
- Keep `FmcgCommon` (registry test mode) and its helpers; use `_assert_blocked`, `_exceptions`, `self.env.flush_all()` before cross-cursor checks.
- Policy constants: margin target `0.08`; demand window `84` days; `z` default `1.65` from `ir.config_parameter` `fmcg_sop_integrity.service_level_z`; near-expiry window `30` days; trend window 6 months.
- Money in company currency; Python format helper output `Rp 1.234.567` (dot thousands, no decimals, minus sign before `Rp` for negatives).
- No LLM/external API/CDN/fonts/images. No real-person photos or third-party brand marks; avatars are initials. The Copilot is never labelled "AI".
- Copilot never runs raw SQL; every answer is a fixed ORM query. Aggregate reads for cockpit/Copilot may use `sudo()` **read-only**; drill-down opens records under the user's own rights.
- XML: `<list>` not `<tree>`, no `attrs`. OWL templates `t-name="fmcg_sop_integrity.<Name>"`.
- Palette (exact): rail `#18181B`; cards Royal `#2563EB`, Teal `#4B8396`, Obsidian `#141414`, Canary `#FDE047`, Alabaster `#F4F4F5`, white; background mesh `#E8EEF5 → #F5F2EB → #DCE6F2`; container radius `24px`; iMessage out `#007AFF`, in `#E9E9EB`.
- Commits: conventional, ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; stage only module/docs paths, never `odoo/`, `venv/`, `odoo.conf`, `.superpowers/`.

## Review Focus

1. **Sales user opens the cockpit** (no stock/accounting groups) → renders with numbers, no AccessError. → Task 2 `test_cockpit_data_as_salesman`.
2. **Empty period** (no exceptions now or before) → zeros and `delta_pct = None`, no ZeroDivisionError. → Task 2 `test_cockpit_data_empty_period`.
3. **Product without vendor or without demand history** → SS 0, ROP 0, no alert, no crash. → Task 1 `test_no_vendor_no_demand`.
4. **Copilot input that names an unknown order, or SQL-looking text** → polite not-found/fallback, no exception. → Task 3 `test_unknown_order_and_injection_text`.
5. **Rupiah formatting** of 0, 1.234.567,89 and negative values → exact strings. → Task 2 `test_rp_format`.

---

## File Structure

```
models/product_template.py   + safety-stock fields, demand stats, apply-reorder action   (Task 1)
models/sop_cockpit.py        + fmcg.sop.exception: _fmcg_rp, _cockpit_money, cockpit_data (Task 2)
models/sop_copilot.py        + fmcg.sop.copilot AbstractModel                          (Task 3)
views/native_views.xml       + safety-stock fields/button on product form               (Task 1)
views/cockpit_action.xml     + ir.actions.client + menu item                            (Task 4)
static/src/cockpit/cockpit.{js,xml,scss}                                                (Task 4)
static/src/cockpit/copilot.{js,xml,scss}                                                (Task 5)
data/demo_fmcg.xml           + history generator call, incoming POs                     (Task 6)
docs/RESEARCH_FOUNDATION.md, docs/DEMO_SCRIPT.md, README.md, docs/img/*.png             (Task 7)
tests/test_safety_stock.py, test_cockpit.py, test_copilot.py, test_cockpit_assets.py
```

---

### Task 1: Dynamic safety stock engine

**Files:** Modify `models/product_template.py`, `views/native_views.xml`, `security/ir.model.access.csv` (if needed). Create `tests/test_safety_stock.py`.

**Interfaces — Produces:**
- `product.template` non-stored computed Float fields `fmcg_daily_demand`, `fmcg_demand_std`, `fmcg_lead_time_days`, `fmcg_lead_time_std`, `fmcg_safety_stock`, `fmcg_reorder_point`; Boolean `fmcg_stock_alert` with `search='_search_fmcg_stock_alert'` (supports only `('=', True)`).
- `product.template._fmcg_main_seller() -> product.supplierinfo` (first by `sequence, id`, company-compatible; empty if none).
- `product.template._fmcg_demand_stats(days=84) -> (mean, std)` from done `stock.move` with `location_dest_id.usage == 'customer'`, `date >= now - days`, product in the template's variants, quantities in product UoM, zero-filled per day, sample std (n−1; 0 if no moves).
- `product.template.action_fmcg_apply_reorder_rule()` — stock manager only (`stock.group_stock_manager`, else AccessError); creates/updates one `stock.warehouse.orderpoint` per variant on the company's first warehouse with `product_min_qty = ceil(ROP)`, `product_max_qty = max(existing max, ceil(ROP))`; returns True.

- [ ] **Step 1: Failing tests** (`TestSafetyStock(FmcgCommon)`): helper `_ship(product, qty, days_ago)` creates and validates a delivery to a customer with no holds, then writes `date` on its moves to `now - days_ago`.
```python
def test_safety_stock_formula(self):
    # demand: 10 units on each of 42 days spread so mean/std are known; seller mean 7, variance 4
    # expected: d̄, σd from the zero-filled 84-day series; L=7, σL=2; SS=1.65*sqrt(L*σd²+d̄²*σL²); ROP=d̄*L+SS
    # assertAlmostEqual on fmcg_safety_stock and fmcg_reorder_point (places=2)
def test_uses_delay_when_no_samples(self)        # fmcg_delivery_count 0 → L = delay, σL = 0
def test_no_vendor_no_demand(self)               # SS 0, ROP 0, alert False
def test_stock_alert_and_search(self)            # on-hand below ROP → alert True; search [('fmcg_stock_alert','=',True)] finds it
def test_z_from_config_parameter(self)           # set param 2.33 → SS scales by 2.33/1.65
def test_apply_reorder_rule(self)                # stock manager → orderpoint min = ceil(ROP); salesman → AccessError
```
- [ ] **Step 2: RED** — `--test-tags /fmcg_sop_integrity:TestSafetyStock` fails (fields missing).
- [ ] **Step 3: Implement** in `models/product_template.py`; add a "Safety Stock (S&OP)" group to the product template form (inventory tab) with the six numbers, the alert badge and the Apply button (`groups="stock.group_stock_manager"`).
- [ ] **Step 4: GREEN** + full suite.
- [ ] **Step 5: Commit** `feat(stock): dynamic safety stock and reorder point from demand and lead-time variance`

---

### Task 2: Money engine and cockpit data

**Files:** Create `models/sop_cockpit.py` (inherit `fmcg.sop.exception`), `tests/test_cockpit.py`; register in `models/__init__.py`.

**Interfaces — Consumes:** Task 1 fields; existing `fmcg_overdue_amount`, exception rows, `RULE_GROUPS`.
**Produces (exact keys):**
- `@api.model _fmcg_rp(amount) -> str`.
- `@api.model _cockpit_money(date_from, date_to) -> dict`:
  `{'margin_gap': {'value', 'model': 'sale.order', 'ids'}, 'forecast_excess': {...'sale.order'}, 'credit_held': {...'stock.picking'}, 'shelf_life_avoided': {...'stock.picking'}, 'total': float, 'wc_at_risk': {'value', 'overdue': {'value','model':'res.partner','ids'}, 'near_expiry': {'value','model':'stock.lot','ids'}}}` — formulas exactly as spec §5.1b; rows filtered by `create_date` in `[date_from, date_to)`; wc_at_risk is "now".
- `@api.model cockpit_data(period='month') -> dict` (`period` in `'month'|'30d'`):
  `{'period': {'from','to','label'}, 'kpis': {'protected': {'value','prev','delta_pct'}, 'blocked': {'value','prev','delta_pct'}, 'awaiting': {'value','ids'}, 'wc_at_risk': {'value'}}, 'money': <_cockpit_money>, 'cards': [6 dicts {'key','title','value','display','caption','model','ids','avatars':[initials ≤4]}], 'approvals': [≤5 {'id','name','rule','partner','age_days'}], 'calendar': {'month':'YYYY-MM','days': {'YYYY-MM-DD': {'expiries': [lot ids], 'receipts': [picking ids]}}}, 'funnel': [4 {'stage','count','value','ids'}], 'trend': [6 {'month','counts': {rule: n}}], 'can_apply_reorder': bool}`.
  Card keys/order: `margin`, `shelf_life`, `credit`, `forecast`, `safety`, `approvals`. `delta_pct` = None when prev == 0. Funnel stages exactly as spec §5.2. Callable by sales users; aggregates read with `sudo()`.

- [ ] **Step 1: Failing tests** (`TestCockpit(FmcgCommon)`):
```python
def test_rp_format(self):  # 0 → 'Rp 0'; 1234567.89 → 'Rp 1.234.568'; -5000 → '-Rp 5.000'
def test_margin_gap_value(self)          # blocked SO untaxed 100,000 margin 5,000 → gap 3,000
def test_forecast_excess_value(self)     # measured 160, threshold 150, cost 3,000 → 30,000
def test_credit_held_and_shelf_life(self)# held picking values at SO price / at cost
def test_total_and_period_filter(self)   # rows outside the period excluded; total = sum of 4
def test_wc_at_risk(self)                # overdue receivable + near-expiry lot value at cost
def test_cockpit_data_shape(self)        # keys, 6 cards in order, 4 funnel stages, 6 trend months
def test_cockpit_data_empty_period(self) # zeros, delta_pct None
def test_cockpit_data_as_salesman(self)  # with_user(salesman).cockpit_data() works
```
- [ ] **Step 2: RED.**
- [ ] **Step 3: Implement** `models/sop_cockpit.py`.
- [ ] **Step 4: GREEN** + full suite.
- [ ] **Step 5: Commit** `feat(cockpit): rupiah-protected, working-capital and cockpit data engine`

---

### Task 3: S&OP Copilot engine

**Files:** Create `models/sop_copilot.py`, `tests/test_copilot.py`; ACL not needed (AbstractModel).

**Interfaces — Consumes:** Task 2 `_fmcg_rp`, `_cockpit_money`, `cockpit_data`; Task 1 alert search.
**Produces:** `fmcg.sop.copilot` with `@api.model ask(text: str) -> {'intent': str, 'answer': str, 'links': [{'label','model','ids'}]}` (answer is plain text, Indonesian, `\n` line breaks, ≤5 links) and `@api.model quick_asks() -> list[str]` (4 prompts; the 4th is `"Audit order <name of newest SO with an open row>"`, or `"Apa yang bisa kamu jawab?"` if none). Intents (checked in this order): `audit_document` (regex `\b(S\d{3,}|WH/OUT/\d+)\b`, case-insensitive), `held_summary`, `near_expiry`, `late_vendors`, `overdue_customers`, `pending_approvals`, `safety_alerts`, `working_capital`, `help`, `fallback`. Keywords ID+EN per spec §5.3.

- [ ] **Step 1: Failing tests** (`TestCopilot(FmcgCommon)`): one test per intent asserting `intent`, a key figure substring in `answer` (Rp string or record name) and link model; plus
```python
def test_quick_asks(self)                         # 4 strings; 4th names the newest blocked SO
def test_unknown_order_and_injection_text(self)   # 'Audit order S99999' → audit_document + 'tidak ditemukan'; "'; DROP TABLE sale_order;--" → fallback, no exception
def test_runs_as_user(self)                       # with_user(salesman).ask(...) works
```
- [ ] **Step 2: RED.** - [ ] **Step 3: Implement.** - [ ] **Step 4: GREEN** + full suite.
- [ ] **Step 5: Commit** `feat(copilot): rule-based S&OP copilot over live ORM data`

---

### Task 4: Bento cockpit UI (OWL client action)

**Files:** Create `views/cockpit_action.xml`, `static/src/cockpit/cockpit.js`, `cockpit.xml`, `cockpit.scss`, `tests/test_cockpit_assets.py`. Modify `__manifest__.py` (data + `assets: {'web.assets_backend': ['fmcg_sop_integrity/static/src/cockpit/**/*']}`), `views/menu.xml` (Cockpit menu first, sequence 1).

**Interfaces — Consumes:** `cockpit_data(period)` (Task 2). **Produces:** client action xmlid `fmcg_sop_integrity.action_fmcg_cockpit`, tag `fmcg_sop_integrity.cockpit`; OWL component `FmcgCockpit` exporting a slot/child mount point `<div class="o_fmcg_copilot_slot"/>` for Task 5.

- [ ] **Step 1: Failing test** `TestCockpitAssets`: action xmlid exists with the tag; menu exists; `self.env['ir.qweb']._get_asset_bundle('web.assets_backend')` builds CSS without error and its JS contains `fmcg_sop_integrity.cockpit`.
- [ ] **Step 2: RED.**
- [ ] **Step 3: Implement** layout per spec §5.2 and Global palette: pill rail (5 inline-SVG buttons, active state), header + KPI strip (pills: green ↑ / red ↓ / grey "new" when delta None), 3×2 cards with ↗ buttons calling `action.doAction({type:'ir.actions.act_window', name, res_model, domain:[['id','in',ids]], views:[[false,'list'],[false,'form']]})`, calendar (month grid, today ring, dot colours, click day → drill-down), funnel (stepped pills, Value/Count toggle), Chart.js bar (`await loadBundle('web.chartjs_lib')`, destroy on unmount), period toggle, loading skeleton, empty-state text. Numbers via `Intl.NumberFormat('id-ID')` with `Rp ` prefix.
- [ ] **Step 4: GREEN** (upgrade log clean, no SCSS errors) + full suite.
- [ ] **Step 5: Commit** `feat(cockpit): bento S&OP control cockpit`

*Controller after Task 4:* browser check on :8070 as `salesmgr.demo` (demo credentials from demo data) — screenshot, fix list to the implementer if needed.

---

### Task 5: iMessage Copilot panel

**Files:** Create `static/src/cockpit/copilot.js`, `copilot.xml`, `copilot.scss`. Modify `cockpit.js/xml` to mount it and a header toggle button. Extend `tests/test_cockpit_assets.py` (JS contains `fmcg_sop_integrity.Copilot`).

**Interfaces — Consumes:** `fmcg.sop.copilot.ask/quick_asks` (Task 3), `FmcgCockpit` slot (Task 4).

- [ ] **Step 1: Failing test** (asset contains the Copilot template). - [ ] **Step 2: RED.**
- [ ] **Step 3: Implement** per spec §5.3: frosted header (initials avatar "SC", green dot "Live data"), bubbles with tails (out `#007AFF`, in `#E9E9EB`), "Delivered" under last outgoing, typing dots 600 ms, 4 quick-ask pills from `quick_asks()`, input + send (Enter), answer text rendered with `t-esc` per line (no HTML injection), link chips doing the same doAction drill-down, auto-scroll, panel open by default at ≥1440px.
- [ ] **Step 4: GREEN** + full suite. - [ ] **Step 5: Commit** `feat(copilot): iMessage-style copilot panel in the cockpit`

*Controller after Task 5:* browser check (ask all 4 quick asks + one free-text) and screenshots.

---

### Task 6: Demo history for statistics and calendar

**Files:** Modify `data/demo_fmcg.xml`; add `@api.model _demo_generate_history()` to `models/sop_cockpit.py` (no-op if already generated, detected by a marker `ir.config_parameter` `fmcg_sop_integrity.demo_history_done`).

- [ ] **Step 1:** Implement `_demo_generate_history()`: for each demo product, 12 weekly done deliveries over the last 84 days to a new demo customer "Toko Sumber Rejeki Kediri" (General Trade, no invoices, SLA 7) using healthy lots, quantities varying deterministically (e.g. base ± pattern) so σd > 0; back-date moves' `date` and pickings' `date_done`; plus 2 confirmed POs from the demo vendors with `date_planned` in the current month (calendar receipts). Ensure the healthy lots have enough stock first (inventory adjustment).
- [ ] **Step 2:** Call it from demo XML (`<function model="fmcg.sop.exception" name="_demo_generate_history"/>`); apply to `fmcg_dev` once via `odoo-bin shell` (`convert_xml_import` of a partial file for the new customer + the function call) and commit.
- [ ] **Step 3:** Verify in shell: demo products have `fmcg_daily_demand > 0`, at least one `fmcg_stock_alert`, calendar has receipts this month; `cockpit_data()` has non-zero protected total.
- [ ] **Step 4:** Full suite green. - [ ] **Step 5: Commit** `feat(demo): delivery history and incoming receipts for cockpit demo`

---

### Task 7: Research foundation, demo script, README

**Files:** Create `docs/RESEARCH_FOUNDATION.md`, `docs/DEMO_SCRIPT.md`, `docs/img/` screenshots (taken by the controller). Modify `README.md`, `docs/SECOND_BRAIN.md`.

- [ ] **Step 1:** Find ≥2 new peer-reviewed sources (2018–2026 preferred) via Consensus/web for: safety stock under demand *and* lead-time variability; perishable/FEFO or cash-to-cash/working capital. Verify each against DOI landing page and abstract; record exact claim used. Include the 4 existing verified references. Each entry: citation, DOI, "what it shows", "where used in the module".
- [ ] **Step 2:** `DEMO_SCRIPT.md`: 2–3 min shot list with timings, login per shot, exact clicks, voice-over lines (Indonesian), reset-before-recording steps.
- [ ] **Step 3:** README: "Cockpit & Copilot" section with screenshots, Rp-protected formula table, safety-stock formula, Copilot question list and the note that it is rule-based.
- [ ] **Step 4:** SECOND_BRAIN + Obsidian hub update. - [ ] **Step 5: Commit** `docs: research foundation, demo script and cockpit README`
