# Design: S&OP Cockpit, Copilot and Working-Capital Engines

Status: draft for approval · 2026-11-29 · builds on `2026-11-29-fmcg-sop-integrity-design.md`

## 1. Intent

The controls in `fmcg_sop_integrity` work, but nothing on screen shows their value. The audience is an
**HR lead or General Manager watching a 2–3 minute demo video**. They will not install Odoo; they judge
from what the screen shows. The goal is a screen that reads as a Rp100M consulting deliverable:
one executive cockpit that says, in Rupiah, what the controls protected this month, lets the presenter
click any number down to the real Odoo record, and answers plain-language questions in a chat panel.

Success = in the video, within 10 seconds of the cockpit opening, a GM understands
"this system stopped Rp X of bad business this month", and every number survives a click-through.

## 2. Goals / non-goals / anti-goals

**Goals**
- Bento-style cockpit inside the Odoo backend (OWL client action), visual language from the user's
  reference images: soft pastel mesh background, 24px rounded containers, dark pill navigation rail,
  KPI strip with pill trend badges, colour-blocked exception cards, calendar, funnel.
- iMessage-style "S&OP Copilot" panel answering a fixed set of question types from live ORM data.
- Two engines that feed the cockpit: dynamic safety stock / reorder point, and Rupiah protected /
  working capital at risk.
- `docs/RESEARCH_FOUNDATION.md` with ≥5 verified citations; `docs/DEMO_SCRIPT.md` shot list.

**Non-goals**
- No LLM, no external API, no data leaving the machine (Copilot option A, chosen by the user).
- No automatic change of replenishment behaviour: safety stock is a recommendation; applying it to a
  reorder rule is an explicit button.
- No real people photos, no Salesforce or other brand marks (initial-letter avatars only).
- No mobile layout beyond "doesn't break" (video is recorded on a laptop screen).

**Anti-goals**
- Calling the Copilot "AI" (it is a rule-based query assistant; label: "S&OP Copilot").
- A number on the cockpit that cannot be reproduced from records it links to.
- Free-text → raw SQL. Every Copilot answer is a fixed ORM query under the current user's rights.
- External CDN/fonts/images; everything ships in the module (Chart.js comes from Odoo's own
  `web.chartjs_lib` bundle).

## 3. Constraints

- Odoo 18 Community, OWL 2, `ir.actions.client`; assets in `web.assets_backend`.
- 8 GB RAM, ~3.3 GB free SSD, single DB `fmcg_dev`; user's Odoo on :8069, ours on :8070.
- Demo users exist (`sales.demo`, `salesmgr.demo`, `finance.demo`, password `demo`); the cockpit is
  visible to sales users and above (same groups as the root menu).

## 4. Approaches considered

| | Approach | Trade-off | Verdict |
|---|---|---|---|
| 1 | OWL client action in the Odoo backend, data via model methods (`orm.call`) | Looks like Odoo in the video, rights enforced by ORM, least code | **Chosen** |
| 2 | Same UI, data via a custom JSON-RPC controller | More code, must re-implement auth/rights | Dropped |
| 3 | Standalone web page (website/portal) | Doesn't read as "the ERP" in a demo | Dropped |
| Copilot A | Local intent engine (keyword/regex → ORM query) | Reliable in recording, offline, free; limited question set | **Chosen by user** |
| Copilot B | LLM via API | Answers anything; cost, data egress, can misfire on camera | Dropped |

## 5. Design

### 5.1 Engines (Python, `models/`)

**a) Dynamic safety stock** — on `product.template` (storable products with a vendor):
- Demand: daily quantities of done `stock.move` to customer locations over the last **84 days**
  (12 weeks), zero-filled → mean `d̄` and sample std `σd` (units/day).
- Lead time: from the main vendor's `product.supplierinfo` (first by sequence): `L = fmcg_actual_lead_time`
  if `fmcg_delivery_count > 0` else `delay`; `σL = sqrt(fmcg_lead_time_variance)` (days).
- `SS = z · sqrt(L·σd² + d̄²·σL²)` with `z = 1.65` (95% cycle service level; `ir.config_parameter`
  `fmcg_sop_integrity.service_level_z`), `ROP = d̄·L + SS`.
- Non-stored computed fields: `fmcg_daily_demand`, `fmcg_demand_std`, `fmcg_safety_stock`,
  `fmcg_reorder_point`, `fmcg_stock_alert` (`qty_available < ROP`).
  `shortcut: computed on read, fine for hundreds of SKUs; store via cron if catalogue grows`.
- Button "Apply to reorder rule": creates/updates the product's `stock.warehouse.orderpoint` for the
  main warehouse with `product_min_qty = ROP` (rounded up). Stock manager only.

**b) Rupiah protected & working capital** — one model method `fmcg.sop.exception._cockpit_money(date_from, date_to)`:
- **Margin gap blocked** = Σ over SOs with a margin/zero_cost row created in the period:
  `max(0, 0.08·amount_untaxed − margin)` (company currency).
- **Over-forecast excess blocked** = Σ forecast rows: `(measured − threshold) × product standard_price`.
- **Credit exposure held** = Σ pickings with an open overdue/credit row: value of their moves at SO line
  price (fallback `standard_price`).
- **Shelf-life chargeback avoided** = Σ pickings with a shelf_life row: value of short-dated move lines
  at cost.
- **Rp Protected (period)** = sum of the four. Each part is listed under the KPI so it's auditable.
- **Working capital at risk (now)** = overdue receivable of all customers (`fmcg_overdue_amount`) +
  value at cost of on-hand lots expiring within 30 days.
- Every figure returns with the record ids it was built from, for drill-down.

### 5.2 Cockpit (OWL, `static/src/cockpit/`)

Client action `fmcg_sop_integrity.cockpit` (menu "Cockpit", first item under FMCG S&OP Control).
One server call `fmcg.sop.exception.cockpit_data(period)` returns all blocks; period toggle
"This month / Last 30 days".

Layout (16:9 laptop, matches reference image 1):
- **Left**: floating dark pill rail (`#18181B`, radius 999px), inline SVG icons: Overview, Margin &
  Forecast, Shelf-Life, Credit & Working Capital, Vendors & Safety Stock. Overview shows everything;
  the others filter the cards and open the matching native list on second click.
- **Header**: title "S&OP Control Cockpit" + KPI strip: Rp Protected (with % vs previous period pill),
  Exceptions blocked (count + delta pill), Awaiting approval (count), Working capital at risk (Rp).
- **Exception cards (3×2 bento)**: Royal blue `#2563EB` Margin gap blocked · Teal slate `#4B8396`
  Shelf-life SLA holds · Obsidian `#141414` Credit exposure held (white ↗ button) · Canary `#FDE047`
  Forecast spikes blocked · Alabaster `#F4F4F5` Safety-stock alerts + vendor lead-time corrections ·
  white card: Approvals queue (requested rows, oldest first). Each card: label, big Rp/number, small
  caption, initials avatars of involved customers/vendors, ↗ opens the filtered native list
  (`fmcg.sop.exception` / `sale.order` / `stock.picking` / `product.template`).
- **Bottom grid**: Expiry & replenishment calendar (month view; lot expiries red dots, incoming receipts
  blue dots; clicking a day opens those records) · S&OP protection funnel (rounded stepped pills:
  Quotations → Margin & forecast cleared → Credit & SLA cleared → Delivered; Value Rp | Count toggle) ·
  stage definitions over SOs created in the period: *Quotations* = all non-cancelled; *Margin & forecast
  cleared* = no open margin/zero_cost/forecast row; *Credit & SLA cleared* = confirmed and none of its
  pickings has an open overdue/credit/shelf_life row; *Delivered* = all its customer pickings done.
  Value = `amount_untaxed`. Deltas compare with the previous period of equal length ·
  small Chart.js bar: exceptions by rule over the last 6 months.
- Background: mesh gradient `#E8EEF5 → #F5F2EB → #DCE6F2`; type: Odoo's bundled font stack
  (no external fonts); numbers formatted `Rp 1.234.567` (id-ID).
- Empty state: if a block has no data, it says so plainly ("No margin blocks this month").

### 5.3 Copilot (iMessage panel)

- Right-side panel inside the cockpit, toggled by a chat button (open by default at ≥1440px width).
- Frosted header: "S&OP Copilot" + initials avatar + green dot "Live data". Outgoing bubbles `#007AFF`
  white text with tail; incoming `#E9E9EB` dark text with tail; "Delivered" under the last outgoing;
  typing indicator (•••) for ~600 ms before an answer (purely visual).
- 4 quick-ask pills above the input: "Berapa margin & piutang yang ditahan bulan ini?",
  "Batch mana yang hampir expired?", "Vendor mana paling sering telat?", "Audit order S00790"
  (last one uses the newest blocked SO's name, not a hard-coded number).
- Server: `fmcg.sop.copilot` (AbstractModel) `ask(text) -> {answer_html, links:[{label, model, ids}]}`.
  Intent matching: lowercase, strip, ordered list of (regex/keywords ID+EN → handler). Handlers:
  1. held money summary · 2. near-expiry lots · 3. late vendors (lead time vs promised, variance) ·
  4. audit an order (regex `S\d{3,}`) or a picking (`WH/OUT/\d+`) · 5. overdue customers ·
  6. pending approvals · 7. safety-stock alerts · 8. working capital at risk · 9. help (lists what it
  can answer) · fallback: "Belum bisa menjawab itu" + help list.
- Answers are short Indonesian sentences with Rp figures and up to 5 linked records; links open the
  record in the main Odoo view. All queries run as the current user (no sudo beyond what the
  existing models already do for accounting reads).
- Conversation is not stored (refresh clears it).

### 5.4 Research & demo docs

- `docs/RESEARCH_FOUNDATION.md`: the 4 verified references + ≥2 new ones found via Consensus/web and
  checked against DOI and abstract: safety stock with lead-time variability, perishable/FEFO or
  working-capital (cash-to-cash) — each with "what it shows" and "where it is used in the module".
- `docs/DEMO_SCRIPT.md`: a 2–3 minute shot list (cockpit open → KPI → click blue card → blocked SO →
  request/approve as two users → Copilot quick asks → calendar → close on Rp Protected), with which
  demo user to log in as, and how to reset demo data before recording.
- README: new "Cockpit" section with screenshots taken from the running app.

### 5.5 Tests

- Python `TransactionCase`: safety-stock math (known demand series and lead-time stats → exact SS/ROP),
  Rp-protected parts on constructed exceptions, working capital at risk, each Copilot intent
  (including order regex and fallback), access (sales user can't apply reorder rule).
- JS: a Hoot test (cockpit renders KPI + 6 cards from mocked data; Copilot renders a reply) **only if a
  headless Chrome is available** for Odoo's JS test runner; otherwise the browser check below is the UI
  gate and the README says JS unit tests are not included.
- Visual check in the browser pane on :8070 logged in as `salesmgr.demo` (demo credentials from the
  project's demo data), screenshots saved for README.

## 6. Left to the builder

SVG icon drawings, exact spacing, animation timing, chart colours within the palette, Copilot wording.

## 7. Calls I made (please check)

- Margin gap uses the 8% policy line, not full revenue, so the Rp figure is defensible.
- Demand window 84 days, z = 1.65 (95%), main vendor = first supplierinfo by sequence.
- Safety stock never changes reorder rules unless someone clicks "Apply".
- Copilot quick-ask "Audit order" targets the newest blocked SO dynamically.
- Demo data gets ~12 weeks of done customer deliveries (validated through a demo-only function, then
  `date` back-dated) so demand statistics and the calendar are non-zero; these go to a customer with
  no holds so validation passes.
