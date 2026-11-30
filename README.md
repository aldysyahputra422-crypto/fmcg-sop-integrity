# FMCG S&OP Integrity Controls for Odoo 18

`fmcg_sop_integrity` is an Odoo 18 Community addon that turns Sales & Operations Planning policy into controls at the moment a transaction happens. A sales order that breaks margin or forecast policy cannot be confirmed. A delivery that breaks customer credit or shelf-life terms cannot be validated. Every block is written to an Exception Register, where it is requested, approved or rejected by the right role, with segregation of duties and a full audit trail. It reuses native Odoo flows (sales, stock, purchasing, accounting, product expiry) instead of building parallel screens, and it ships with an executive cockpit, a rule-based Copilot, a connected suite theme with calendar, To-Do, playbook and report features, 175 automated tests (174 in `fmcg_sop_integrity`, 1 in `fmcg_backend_theme`) and East Java demo data.

## Cockpit & Copilot

The module adds an executive **S&OP Control Cockpit** (an OWL client action under **FMCG S&OP Control > Cockpit**). It states, in Rupiah, what the controls held back this month. Every card and calendar day opens the real Odoo records behind the number; the KPI tiles are not clickable, and the Rupiah protected KPI is the sum of the four money cards. Beside it sits the **S&OP Copilot**, an iMessage-style panel that answers a fixed set of questions from live data.

![Cockpit overview](docs/img/cockpit-overview.png)
![Copilot panel](docs/img/cockpit-copilot.png)
![Calendar and funnel](docs/img/cockpit-bottom.png)

Demo video script (Indonesian voice-over): [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md). Sources behind the design: [docs/RESEARCH_FOUNDATION.md](docs/RESEARCH_FOUNDATION.md).

### Rupiah protected and working capital at risk

Rupiah protected is the sum of four parts, computed for the selected period (this month, or the last 30 days) over the register rows created in it. Each block is **valued at the moment of the block** (the guard stores the amount on the register row, field `amount_at_block`, and a repeated attempt updates it to the latest attempt); **approved overrides are excluded**, because an approved override is a risk the business accepted, not money protected. A document counts once per part. Each part lists the records it was built from.

| Part | Definition (valued at the moment of the block) |
|---|---|
| Margin gap vs 8% floor | For each blocked margin or zero-cost sales order: `max(0, 8% x untaxed amount - margin)` |
| Forecast excess at cost | For each forecast block: `(measured quantity - threshold) x product standard cost` |
| Credit exposure held | Value of the delivery held for overdue or credit, at the sales-order price (cost if there is no order line), cancelled moves excluded. Only deliveries that are still not done or cancelled count |
| Shelf-life chargeback avoided | Value, at cost, of the short-dated lines on deliveries blocked by the shelf-life hold |

The funnel also reads the documents' current state: an order with an open register row is only stopped at "Margin cleared" while it is still a quotation, and a delivery is only held while it is not done or cancelled.

**Working capital at risk** (a snapshot of now, not a period total) is the overdue receivables of all customers plus the on-hand stock at cost of lots that expire within 30 days. It is a count of cash that is stuck or threatened. It is not a cash conversion cycle.

### Dynamic safety stock

Per storable product with a vendor, on `product.template`:

```
SS  = z * sqrt( L * sigma_d^2  +  dbar^2 * sigma_L^2 )
ROP = dbar * L + SS
```

| Symbol | Meaning | Unit | Source |
|---|---|---|---|
| dbar, sigma_d | Mean and sample standard deviation of daily customer deliveries, zero-filled, last 84 days | units/day | Done stock moves to customer locations |
| L | Lead time | days | Vendor's measured mean if it has receipts, otherwise the promised delay |
| sigma_L | Standard deviation of lead time | days | Square root of the Welford variance of vendor receipts; 0 while the vendor has 1 receipt or none |
| z | Service factor, default 1.65 (95% cycle service level) | none | System parameter `fmcg_sop_integrity.service_level_z` |

A product with on-hand stock below its reorder point is flagged as a safety-stock alert. The result is a **recommendation**. The button "Apply to reorder rule" (stock manager only) writes it into the product's reorder rule. Nothing changes a reorder rule automatically.

### What the Copilot can answer

It is a **rule-based query assistant over live ORM data. There is no LLM, and no data leaves the server.** It matches the question against a fixed list of intents (Indonesian and English keywords) and runs a fixed, read-only query. It is not AI, and it cannot answer outside this list. Rights: the Copilot and the cockpit are open to sales, inventory and accounting users only (the same groups as the menu, also enforced on the server). Totals, counts and the lists behind them (overdue customers, near-expiry batches, vendors, approvals) are read with elevated read rights (`sudo()`, read-only), so a sales user sees company-wide figures. A document audit ("Audit order ...") looks the order or delivery up under the user's own rights, so record rules apply: a salesman who may only see his own orders gets "tidak ditemukan" for another rep's order.

- Berapa margin & piutang yang ditahan bulan ini?
- Batch mana yang hampir expired?
- Vendor mana lead time-nya paling lama?
- Audit order S00790 (or a delivery such as WH/OUT/00012)
- Pelanggan mana yang piutangnya overdue?
- Approval apa yang masih menunggu?
- Produk mana yang di bawah safety stock?
- Berapa modal kerja yang berisiko?

Anything else gets "Belum bisa menjawab itu" and the list above. The conversation is not stored.

### Limits of the cockpit and Copilot

- The calendar opens on the current month. On the day the demo was generated (2026-11-30) that month had no events, so the demo uses the next-month button.
- The demo history is generated relative to the day it was loaded. Lots expire and receipts arrive a fixed number of days later, so dates drift and the scenarios go stale after about 90 days. The generator is idempotent per database. See [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) to regenerate.
- Safety stock is a recommendation based on 84 days of history and a normal approximation. It will be off for short histories, skewed demand or new products.
- The Copilot answers a fixed set of question types. Wording outside them may fall back to the help list.
- Cockpit and Copilot read aggregates with `sudo()` so sales users can see them. Those reads are read-only. Card captions therefore count all orders, while the drill-down list shows only the records the user may open.
- The exception trend chart only has data for months in which register rows exist. The demo generator creates real blocked attempts (through the guards, then requested and rejected) in each of the previous five months and back-dates them with demo-only SQL, so the demo chart has six months of history.
- The cockpit has no JavaScript unit tests. Python tests check the engines, the payload and that the asset bundle compiles. The calendar month buttons were only syntax-checked and covered by the payload test, not clicked through in a browser at the time of writing.

## Suite

The suite work adds a second addon, `fmcg_backend_theme`, and extends `fmcg_sop_integrity` so the S&OP controls sit inside the normal Odoo apps instead of beside them.

![Themed sales order form](docs/img/suite-sales-form.png)
![Project seeded with S&OP work (generated demo content)](docs/img/suite-project.png)
![Dashboards with the Kaggle-based sales data](docs/img/suite-dashboards.png)
![Discuss channel quoting seeded figures](docs/img/suite-discuss.png)
![S&OP Calendar](docs/img/suite-calendar.png)
![S&OP Playbook](docs/img/suite-playbook.png)
![Executive report (HTML)](docs/img/suite-report.png)
![Executive report (PDF, A4)](docs/img/suite-report-pdf.png)


**Odoo Knowledge and Appointments are Enterprise-only.** They are not available in Community. The S&OP Playbook and the Kunjungan Distributor calendar below are native Community replacements built on `calendar`, `mail` and plain models, not copies of those apps.

### Suite theme (`fmcg_backend_theme`)

- One addon restyles every backend app (Sales, Inventory, Purchase, Accounting, Contacts and the rest) in the cockpit's visual language: palette, radii, buttons, badges, list and form chrome. It changes the look only. No model, view or menu is touched.
- It overrides the Odoo primary SCSS variables, so **PDF reports and the customer portal pick up the brand colours and radii too. This is intentional**, to keep the suite consistent. If you do not want it on customer documents, do not install the theme.
- **Dark mode is not supported.** Odoo 18 Community has no dark-mode toggle, so the theme ships no dark palette. If a dark bundle is enabled by other means, text contrast is not guaranteed.
- **Dashboards** (spreadsheet list as a white panel with pill items, canvas in a rounded card) and **Discuss** (sidebar and thread as white panels, pill channel items, rounded composer; message bubbles untouched) are wrapped too, see `docs/img/suite-dashboards.png` and `suite-discuss.png`.
- The cockpit is its own scroll container: Odoo 18 sets `overflow: hidden` on client actions, so the cockpit overrides it with a more specific selector (otherwise content below the fold and the right edge when zoomed in cannot be reached).
- In Odoo Community the app switcher is a **dropdown** in the navbar. The Enterprise home-screen grid does not exist here, so the demo shows the dropdown.

### S&OP Calendar

Under **FMCG S&OP Control > S&OP Calendar**, built on the native calendar:

- **Lot Expiries**: lots with an expiration date.
- **Incoming Receipts**: open incoming pickings. This menu is hidden from finance-only users, who have no read access to pickings (visible to salespeople and stock users).
- **S&OP Reviews**: meetings. The demo has a recurring monthly review (first Monday, 10:00 Jakarta, six occurrences).
- **Kunjungan Distributor**: distributor visits. A **Jadwalkan kunjungan** button on a customer opens a new visit for that customer (it acts on the commercial partner and is hidden on vendors and unsaved records).

### Approver To-Do flow

When a salesperson requests an override, the eligible approvers (members of the rule's approver group, active, not portal, never the requester or the user whose action created the row) get a To-Do (due today) in the activity menu. No email is sent. The To-Do is created on request, closed on approve or reject, and cancelled when the row goes back to Blocked or when the document closes (order confirmed or cancelled, delivery done or cancelled). In the demo `admin` is also a sale manager, so it receives these To-Dos too. The cockpit caption "overrides waiting" adds the number of To-Dos assigned. Manual To-Dos are never touched.

### S&OP Playbook

**FMCG S&OP Control > S&OP Playbook** holds 8 short Indonesian articles (one per rule, the delivery holds, the override and segregation-of-duties process, and FEFO). Sales users read; managers edit. A **Playbook** smart button on each exception opens the article for that rule. The Copilot answers "Apa SOP approval?" (or a question with the word "SOP" or "playbook"; "panduan" works only when no other topic word is in the question) with the matching articles and a link. Register names such as `SOP/2026/0581` are not treated as the word.

### Reports

- The cockpit header has **PDF** (executive one-pager: KPIs, the four Rupiah parts, funnel, top open exceptions, near-expiry lots, vendor lead times) and **CSV** (exception register for the selected period) buttons.
- The CSV is stored as a private attachment: only the user who exported it can download it, and **each new export replaces that user's previous one**. Text cells that start with `=`, `+`, `-`, `@`, tab or carriage return are prefixed with `'` so spreadsheets cannot run them as formulas.
- Any list view also has the native **Actions > Export**.
- **PDF printing requires `wkhtmltopdf` 0.12.6** (the Odoo-patched Qt build). Without it Odoo cannot render PDFs at all. On macOS install `wkhtmltox-0.12.6-2.macos-cocoa.pkg` from the wkhtmltopdf packaging releases (`sudo installer -pkg … -target /`; the package is unsigned). Verified on 2026-11-30 on macOS 14.8 (Intel): the **S&OP Executive Report prints reliably** (6/6 renders, first page in `docs/img/suite-report-pdf.png`), but the macOS build of wkhtmltopdf **segfaults intermittently on Odoo's standard documents** (sales order 2/6 through Odoo; 3/10 on the bare HTML even without CSS, images or scripts) — a known instability of the archived macOS build, not caused by this module or the theme. Retrying usually works; for dependable customer PDFs run Odoo on Linux/Docker, whose wkhtmltopdf build is stable. Odoo fetches report CSS from `web.base.url` (or `report.url`), so print from the server instance that URL points to.

### Install notes

```sh
# New addon: install once
venv/bin/python odoo/odoo-bin -c odoo.conf -d fmcg_dev -i fmcg_backend_theme --stop-after-init
# Existing addon: upgrade. This also pulls in `calendar` and `project_todo` as new dependencies.
venv/bin/python odoo/odoo-bin -c odoo.conf -d fmcg_dev -u fmcg_sop_integrity --stop-after-init
```

Demo data is `noupdate`, so on an existing database `-u` does not load the new calendar, To-Do and playbook demo records. Load only the missing ones with `convert_file` in `mode='update'` (verified on `fmcg_dev`: with `noupdate=True` it skips every record whose XML id already exists and skips every `<function>` tag, so stock is not moved and invoices are not posted twice; a second run changes nothing, and a deleted demo record is recreated alone):

```sh
cd /Users/mac/projects/fmcg-erp && cat <<'PY' | venv/bin/python odoo/odoo-bin shell -c odoo.conf -d fmcg_dev --no-http
from odoo.tools.convert import convert_file
for f in ('data/demo_fmcg.xml', 'data/demo_playbook.xml'):
    convert_file(env, 'fmcg_sop_integrity', f, {}, mode='update', noupdate=True, kind='demo')
env['fmcg.sop.exception'].sudo()._fmcg_schedule_missing_todos()
env.cr.commit()
PY
```

The last line creates To-Dos for rows that are already Requested. Do not use `mode='init'` for this: that is the one-time first load below and fails on the stock quants if run again.

## Live demo data (Kaggle)

The demo database is filled from the Kaggle dataset **"FMCG Daily Sales Data (2022–2024)"** by
Beata Faron (licence CC0, <https://www.kaggle.com/datasets/beatafaron/fmcg-daily-sales-data-to-2022-2024>).
The dataset is itself **synthetic** (its author says it is "inspired by real-world scenarios"); it is
not data of any real company.

| Dataset | In Odoo |
|---|---|
| 2024, 12 months | the 12 months ending this month |
| 30 SKUs, 5 categories, 14 brands | 30 storable products (internal reference = SKU), price = `price_unit` × Rp 4.000, cost = 76% of price |
| regions PL-North / PL-Central / PL-South | Jawa Timur / Jawa Tengah / Jawa Barat |
| channels Retail / Discount / E-commerce | customer tags General Trade / Modern Trade / E-commerce |
| region × channel | 3 fictional customers each (27), each carrying a third of the SKUs; totals equal the dataset |
| `delivery_days` | vendor lead time, measured by real receipts (Welford fields) |
| category | 5 fictional vendors |

Every month is replayed through the normal flows with all S&OP guards active: PO → receipt →
vendor bill → payment, SO → delivery → invoice → payment. The last month keeps some quotations,
undelivered orders and open invoices; two General Trade customers pay late, so their next delivery
is held by the overdue rule for real. Projects (4, with tasks) and Discuss channels (3) are
**generated**, not from Kaggle; the figures quoted in Discuss are computed from the seeded records.
The Discuss **Inbox** of the admin and demo users gets ~8 internal notes from other divisions
(Gudang, Purchasing, Finance, QA, Trade Marketing, Logistik, Sales), each posted on the real record
it is about (held delivery, overdue invoice, late PO, receipt, product, promo task, open order,
register row). The authors are company contacts without a login. The seeder switches those users to
"Handle in Odoo" notifications (otherwise Odoo e-mails them instead of using the Inbox); the notes
are internal, so nothing is e-mailed to customers or vendors.

```sh
# 1. aggregate the raw CSV (not committed) into data/kaggle/*.csv — already done in the repo
venv/bin/python tools/kaggle_prepare.py ~/Downloads/FMCG_2022_2024.csv
# 2. replay into the demo database (resumable, commits month by month; ~minutes on a laptop)
echo "env['fmcg.kaggle.seed']._kaggle_seed(commit=True)" | \
  venv/bin/python odoo/odoo-bin shell -c odoo.conf -d fmcg_dev --no-http
```

## Problem and control

| Supply-chain problem | Control | Where it fires |
|---|---|---|
| Over-ordering and bullwhip: customers order far above their forecast | Monthly forecast cap per customer and product | Sales order confirm |
| Margin leakage and zero-cost lines that hide a costing gap | Minimum margin guard and zero-cost block | Sales order confirm |
| Bad debt: deliveries to customers with overdue invoices or over their credit limit | Overdue and credit holds on the delivery | Delivery validate |
| Modern Trade shelf-life rejections at the store door | Shelf-life hold against each customer's minimum remaining life | Delivery validate |
| Static vendor lead times that drift from reality | Self-correcting lead time (running mean and variance from actual receipts) | Receipt done |
| Exceptions handled off-system, with no owner and no audit trail | Exception Register with request, approval, segregation of duties | All of the above |

## Architecture

```mermaid
flowchart LR
    SO["Sales order confirm"] --> SG["Sale guard: margin, zero cost, forecast cap"]
    DV["Delivery validate to a customer"] --> DG["Delivery holds: overdue, credit, shelf life"]
    RC["Receipt done"] --> LT["Lead time: Welford mean and variance on supplierinfo"]
    SG -- breach --> REG["Exception Register (separate cursor, survives rollback)"]
    DG -- breach --> REG
    REG --> REQ["Override requested by the document owner"]
    REQ --> SM["Sales Manager approves: margin, zero cost, forecast"]
    REQ --> AM["Accounting Manager approves: overdue, credit"]
    DG -. "shelf life: no override" .-> HARD["Hard block"]
    SM --> FS["Approved flag on the sale order"]
    AM --> FP["Credit released flag on the delivery"]
    FS -- bypasses --> SG
    FP -- bypasses --> DG
    SG -- breach --> UE["UserError: the action is rolled back"]
    DG -- breach --> UE
```

The rule checks run before the native action, so the outer transaction holds no locks that the logging cursor could wait on. Register rows are written on a fresh cursor and committed, so they survive the rollback that the `UserError` causes.

## Rules and thresholds

| Rule | Triggered on | Block when | Who can override |
|---|---|---|---|
| Margin | Sales order confirm | Margin below 8% (native `sale_margin`, tax excluded) | Sales Manager |
| Zero cost | Sales order confirm | A goods line has zero purchase cost | Sales Manager |
| Forecast cap | Sales order confirm | Customer's confirmed quantity for the product in the calendar month, plus this order and any other order in the same batch, exceeds 150% of the product's monthly cap. Cap 0 means no cap | Sales Manager |
| Overdue invoices | Delivery validate to a customer | Posted, unpaid invoices are past due by more than the customer's limit (default 14 days) | Accounting Manager |
| Credit limit | Delivery validate to a customer | Receivable exceeds the credit limit, when the customer's credit limit is enabled | Accounting Manager |
| Shelf life | Delivery validate to a customer | A lot has less than the customer's minimum remaining life (default 30 days), or the lot or expiry date is missing | Nobody. Hard block |

Notes:
- Holds apply to any transfer whose destination is a customer location. Vendor returns are never held. Dropship and internal transfers to a customer are held by design.
- Customer checks use the commercial partner, so child addresses share one credit and overdue position.
- Forecast checks are per customer (commercial partner), per product and per calendar month, in the user's timezone (Asia/Jakarta in the demo).
- An approved sale order is released on the rules of that approver's group only. Editing the order lines or the customer after approval resets the flag, and a pending request goes back to Blocked.

## Approval and segregation of duties

1. A block creates one register row per failed rule, product and document. Repeated attempts on the same open row increase its attempt counter instead of adding rows.
2. The document owner (anyone with write access to the document) clicks **Request Override**.
3. An approver in the rule's group clicks **Approve** or **Reject**.
4. The approver must not be the requester, and must not be the user whose action was blocked.
5. Approval sets the flag on the document (sale order or delivery). Every open rule of the same group on that document is released together, and each row keeps its own decision in the chatter.
6. The flag can only be set through the approval path. Managers cannot tick it directly.

Shelf-life rows cannot be requested, approved or rejected.

## Demo walkthrough

The demo uses fictional East Java companies and products:

- **Products:** UHT Milk 200 ml, Chilled Yogurt 150 g, Ice Cream Cup 100 ml. All are lot-tracked with expiry dates and use FEFO removal.
- **Vendors:** KUD Susu Sejahtera Pasuruan (milk and yogurt) and PT Kemasan Prima Sidoarjo (ice cream cups). Their lead-time statistics are stored demo values (there are no receipt documents behind them): UHT 4 receipts, mean 6.5 days, sigma 1.5; yogurt 5 receipts, mean 8.2 days, sigma 2.6; ice cream 6 receipts, mean 4.1 days, sigma 0.7.
- **Customers:** PT Minimarket Nusantara Surabaya (Modern Trade, 30-day shelf-life minimum, credit limit set) and UD Grosir Arjuna Malang (General Trade, 7-day minimum, with a posted invoice of about 4.44M that is 30 days overdue).

| Scenario | Object | Expected result |
|---|---|---|
| Low-margin order | Sales order S00790 (yogurt at 5.17% margin) | Confirm blocked: margin rule |
| Over-forecast order | Sales order S00791 (UHT, 800 units against a 750 limit) | Confirm blocked: forecast cap rule |
| Near-expiry delivery | WH/OUT/00546 (yogurt lot YOG-NEAR, 10 days left, Modern Trade needs 30) | Validate blocked: shelf-life hold, no override |
| Overdue delivery | WH/OUT/00547 (UHT, UD Grosir Arjuna) | Validate blocked: overdue hold |
| Vendor lead time | Vendor Lead Time menu | Three supplier rows: UHT delay 7, mean 6.50, 4 receipts, variance 2.25; yogurt delay 8, mean 8.20, 5 receipts, variance 6.76; ice cream delay 4, mean 4.10, 6 receipts, variance 0.49 |

Demo users (local demo only, password `demo`):

| Login | Name | Role |
|---|---|---|
| `sales.demo` | Sari (Sales) | Salesperson, also stock user |
| `salesmgr.demo` | Budi (Sales Manager) | Sales Manager |
| `finance.demo` | Rina (Finance Manager) | Accounting Manager |

**Try it:**
1. Log in as `sales.demo`. Open S00790 and confirm. The block message appears, and a register row is created.
2. Open **FMCG S&OP Control > Exception Register** (the Open filter is on). Open the row and click **Request Override**.
3. Log in as `salesmgr.demo`. Open the same row and click **Approve**. The row is approved, and S00790 is flagged as approved.
4. As `sales.demo`, confirm S00790 again. It now confirms.
5. As `sales.demo`, open WH/OUT/00546 and click Validate. It is blocked by the shelf-life hold, and the row has no Request Override button.
6. As `sales.demo`, open WH/OUT/00547 and click Validate. It is blocked by the overdue hold. Request an override from the register, then log in as `finance.demo` and approve. The delivery now shows Credit Released, and Validate succeeds.
7. Open **Margin Watch**, **Credit & Overdue Holds**, **Shelf-Life Watch** and **Vendor Lead Time** to see each watch list.

Full step-by-step cases are in [docs/UAT_TEST_CASES.md](docs/UAT_TEST_CASES.md).

## Install and test

Odoo 18 Community source lives in `odoo/` and the Python environment in `venv/`. Both are gitignored, as is `odoo.conf`, which holds the local admin password.

Install into a new database:

```sh
venv/bin/python odoo/odoo-bin -c odoo.conf -d fmcg_dev -i fmcg_sop_integrity --stop-after-init
```

Run the test suite (174 tests in `fmcg_sop_integrity`; add `fmcg_backend_theme` and its tag for its 1 test):

```sh
venv/bin/python odoo/odoo-bin -c odoo.conf -d fmcg_dev -u fmcg_sop_integrity --test-tags /fmcg_sop_integrity --http-port 8070 --stop-after-init
```

Expected summary: `0 failed, 0 error(s) of 174 tests` for `/fmcg_sop_integrity` (the exact number printed also counts tests of modules loaded in the same run).

**Loading the demo data.**
- A database created with demo data loads the demo file through the manifest's `demo` key on install. This path is not tested on a fresh install (see limitations).
- A database created without demo data (the local `fmcg_dev` used for development) needs a one-time load. Run this once:

```sh
cd /Users/mac/projects/fmcg-erp && cat <<'PY' | venv/bin/python odoo/odoo-bin shell -c odoo.conf -d fmcg_dev --no-http
from odoo.tools.convert import convert_file
convert_file(env, 'fmcg_sop_integrity', 'data/demo_fmcg.xml', {}, mode='init', noupdate=True, kind='demo')
env.cr.commit()
PY
```

  The load is **not idempotent**. A second run fails on the stock quants. Do not re-run it on the same database.
- Demo dates are relative to the load day. Lots expire 120 and 10 days after the load, and the overdue invoice is 30 days past due. The scenarios stay valid for about 90 days. Reload on a fresh database before presenting.
- `force_demo` does not work on this database because a native module's demo data fails (see engineering notes). Do not use it.

## Engineering notes

- **Native first.** The module reuses `sale_margin` (margin percent), the native credit limit and receivable, and `product_expiry` (lot expiry and FEFO removal). It adds no parallel margin or expiry fields.
- **Separate-cursor logging.** Register rows are written on `registry.cursor()` and committed before the `UserError` is raised, following the `ir.logging` pattern. In tests the cursor is switched to test mode with `registry.enter_test_mode`, so rows are visible in the same transaction.
- **Sudo, read-only where it matters.** Warehouse users cannot read invoices or receivables, so the holds read them with `sudo()`. Register writes also run under `sudo()`, but only after explicit permission checks on the requester, the approver and the document.
- **Timezone.** Month boundaries and "today" use the user's timezone (Asia/Jakarta in the demo), converted to UTC for stored datetimes.
- **Lead time.** Each receipt is one sample. The mean and variance are updated with Welford's method, and the vendor's native `delay` is set to the mean rounded half up. Receipts of a vendor return are excluded.
- **Tests.** 174 tests in `fmcg_sop_integrity` and 1 in `fmcg_backend_theme` (`TransactionCase` and HTTP asset checks) cover every rule, the register, the approval rules, the views, the cockpit and Copilot engines, the safety-stock math and the demo generator. Blocked actions are asserted with a helper that keeps the register row visible.

## Known limitations

- **Suite limits.** No dark mode. The Playbook kanban, the cockpit PDF and CSV buttons, the S&OP calendar and the executive report HTML were checked in a browser by the controller (screenshots in `docs/img`). The executive PDF was printed and checked; a styled sales-order PDF renders with Odoo's normal layout (the theme does not break it). The portal and login page look of the theme remain unverified, as does the theme on Settings and To-Do. Finance-only users do not see Incoming Receipts. The **Kunjungan** button on a partner shows only when the record is saved, the commercial partner already has a customer rank (a brand-new customer has none before its first order or invoice) and the user is in the salesman group. Copilot routing: "SOP" (as a word or a code with `/` or `-`) is checked before the other intents, so "margin sesuai SOP?" goes to the Playbook and does not reach the margin answer. "playbook" and "panduan" only win when no other topic word matches. Playbook access: read for salesman, stock user and invoicing user; edit for sales manager and accounting manager. Approvers get To-Dos (due today, shown in the activity menu) and no email. A fresh install logs one harmless traceback: the native `sale_project` demo order is stopped by the margin guard and Odoo installs that module without its demo. The guards intentionally do not skip during install, so do not install apps with demo data on the demo database before recording (or clear `ir.demo_failure` first). The CSV formula guard ignores leading whitespace before `=`, `+`, `-`, `@`.
- **Caps are per product, not per customer.** Per-customer forecast caps are not supported. The cap sits on the product and applies to every customer.
- **Multi-company and multi-currency are not tuned.** The register has no multi-company record rule. Credit reads use the current company. Overdue totals sum `amount_residual` without currency conversion.
- **Overdue list performance.** The overdue amount is computed per row, and the overdue search loads all matching invoices. This is fine at demo scale only.
- **Fresh-install paths are untested.** A fresh install with demo data, and posting the demo invoice on a fresh database (which depends on the chart of accounts loading first), have not been run.
- **Demo load is one-time.** The demo load is not idempotent, and its dates are relative to the load day.
- **UI not yet checked in a browser.** Menus, the pivot and graph views, and the form buttons have not been clicked through in a browser. Tests only check that the views load and their domains evaluate. A form onchange that fails would not be caught.
- **Dropship and internal transfers to customers are held by design.** This is intentional, but it can surprise operations teams.
- **Shelf life cannot be overridden.** This is intentional. Operations must fix the stock or the order.
- **Blocker record keeps only the first user.** The segregation check uses the user who first triggered the block. Later users who hit the same open row are not recorded, so they could still approve it.
- **Register rows for sale rules store the raw partner.** Delivery rules store the commercial partner, so grouping by customer can split one customer across branches.
- **Timezone source differs.** The sale-month rule uses the user's timezone, while the delivery rules use the context timezone. They can disagree in a cron or with a context override.
- **Menu visibility.** The root menu is restricted by group, but the child menus are not. A user who can see the root can open Shelf-Life Watch and get an access error if they lack stock rights.
- **Decision note is always empty.** It has no write path, because the rationale is recorded in the chatter.
- **Some messages are rough.** The "cannot be overridden" message shows the raw rule key (`shelf_life`). The block messages say nothing about the next step. A missing-lot scan logs a non-approvable shelf-life row.
- **Stale help text.** The help text on `is_sop_manager_approved` says it is "Set by a sales manager". It is now set only through the approval path.
- **Same-transaction records.** If server code creates a partner or product and confirms in one uncommitted transaction, the register row cannot be written, because the logging cursor cannot see the uncommitted parent. The block message still reaches the user, and the error is logged.
- **Test tags are mixed.** Two test files are `post_install` and the rest are `at_install`. The tag filter still works.

## References

Four bullwhip and expiry references are listed here. The full list (8 sources, with what each shows and where it is used in the module) is in [docs/RESEARCH_FOUNDATION.md](docs/RESEARCH_FOUNDATION.md). The first four were checked against the publisher page and full-text PDF on 2026-11-29; the safety-stock, perishable and working-capital sources were checked against their publisher pages on 2026-11-30. Each line says what the source actually shows, so the figures are not stretched beyond their scope.

1. **Bidari, A. P., Robbani, I., Yulvania, F., & Setiafindari, W. (2025).** Analisis Variabilitas Permintaan dan Bullwhip Effect dalam Rantai Pasok Sayur Organik: Implikasi bagi Manajemen Persediaan. *Jurnal Teknologi dan Manajemen Industri Terapan (JTMIT)*, 4(I), 52–62. https://doi.org/10.55826/jtmit.v4iI.414
   Case study of an organic-vegetable supply chain: bullwhip effect of **25% at distributor** and 11% at retailer level, driven by over-ordering to hedge spoilage. → motivates the forecast cap.
2. **Al-khazan, B. A. A. Y. A., & Mansur, A. (2026).** Simulation-Based Analysis of the Bullwhip Effect in a Multi-Echelon Bottled Water Supply Chain. *JTMIT*, 5(4), 1872–1878. https://doi.org/10.55826/jtmit.v5i4.1980
   Simulation of a *hypothetical* three-echelon chain (1,000 replications): cumulative distributor-to-customer variability ratio **5.175** (95% interval 4.570–5.936). The authors state it models policy behaviour, not a real company.
3. **Ghania, A., Permana, T., & Okitasari, H. (2026).** Bullwhip Effect in Logistics: Bibliometric Analysis and Multi-Criteria Decision-Making Approaches. *Simetris: Jurnal Teknik Mesin, Industri, Elektro dan Ilmu Komputer*, 17(1), 305–327. https://doi.org/10.24176/simet.v17i1.16723
   Review of **494 articles** (from 1,081, period 2020–2025) plus fuzzy-AHP expert ranking: policy & coordination is the top mitigation priority, then inventory management, information sharing (VMI) and demand forecasting. → supports enforcing policy inside the ERP.
4. **Zahira, A. D., & Setyawan, E. B. (2025).** Implementasi Model Persediaan Multi-Item Probabilistik Berbasis Kadaluwarsa untuk Menurunkan Total Biaya pada Industri FMCG. *Jurnal Ilmiah Teknik Industri (Universitas Tarumanagara)*, 13(3), 163–174. https://doi.org/10.24912/jitiuntar.v13i3.37281
   Numerical study, 7 FMCG products over 12 months: total inventory cost **−71%** (Rp200,928,000 → Rp58,220,000) and **expiration cost −100%** (Rp25,773,000 → Rp0) versus the initial condition. → motivates expiry-aware stock control and the shelf-life hold.

Not cited: practitioner discussions about "shadow spreadsheets" (r/ERP, r/supplychain, r/logistics) are anecdotal and are not used as evidence.
