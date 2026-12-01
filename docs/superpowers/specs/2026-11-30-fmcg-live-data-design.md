# Design: live demo data (Kaggle) + Dashboards/Discuss theme

Status: draft for approval · 2026-11-30 · follows the suite theme design (PR #3)

## 1. Intent

The suite looks designed but most apps are nearly empty (0 projects, 3 products, 2 POs, 4 invoices,
6 customers), so Dashboards and lists read as "an empty container". Goal: a GM clicking through any
app sees a year of believable FMCG business — and every number comes from a public dataset or from
records it produced, never typed by hand. Also: Dashboards and Discuss get the suite theme.

## 2. Source dataset

Kaggle **"FMCG Daily Sales Data (2022–2024)"** by Beata Faron, licence **CC0** (public domain),
file `FMCG_2022_2024.csv` (17.7 MB, 190,757 rows): date, sku, brand, segment, category, channel,
region, pack_type, price_unit, promotion_flag, delivery_days, stock_available, delivered_qty,
units_sold. 30 SKUs in 5 categories (Milk, Yogurt, ReadyMeal, Juice, SnackBar), 14 brands,
3 channels, 3 regions (Poland). **The author states the data is itself synthetic** ("inspired by
real-world scenarios") — the README says so; we never call it real company data.

## 3. Approach

| | Approach | Verdict |
|---|---|---|
| A | Commit a small derived file (monthly aggregates of the last 12 months) + a seeder that replays it through normal Odoo flows | **Chosen** — CC0 allows redistribution, reproducible, ~200 KB |
| B | Commit the raw 17.7 MB CSV | Dropped — repo bloat |
| C | Write rows straight into tables (SQL) | Dropped — bypasses accounting/stock logic and our guards |

## 4. Design

### 4.1 Prepare (offline, `tools/kaggle_prepare.py`, not shipped in the addon runtime)
- Input: the raw CSV (path argument, never committed). Output:
  `custom_addons/fmcg_sop_integrity/data/kaggle/fmcg_monthly.csv` — 2024 aggregated by
  month × sku × channel × region: units_sold, avg price_unit, promo share, avg/std delivery_days
  (≈ 30 × 9 × 12 = 3,240 rows), and `fmcg_sku.csv` (sku, brand, segment, category, pack mix).
- Month mapping: 2024-01…2024-12 → the 12 months ending last month (Dec 2025 … Nov 2026).

### 4.2 Mapping to an Indonesian distributor (documented table in README)
- **Products**: 30 storable products, name `"<category in Indonesian> <segment> – <brand>"`
  (e.g. "Yogurt Drink Seg1 – YoBrand3", "Susu UHT Seg2 – MiBrand4"), internal ref = SKU,
  category per dataset category. Price = price_unit × Rp 4.000 rounded to Rp 100;
  cost = 76% of price (margin ≈ 24%, above the 8% rule). `fmcg_forecast_cap` = mean monthly
  units per customer (so the 1.5× guard is live but history passes). No lot tracking on these
  (the existing demo lots stay the expiry showcase).
- **Regions → Java**: PL-North → Jawa Timur, PL-Central → Jawa Tengah/DIY, PL-South → Jawa Barat.
  **Channels**: Retail → General Trade, Discount → Modern Trade, E-commerce → E-commerce.
  3 customers per region×channel = **27 customers** with fictional names and real city names
  (no real retailer brands); a combo's units are split 50/30/20 between its 3 customers.
- **Vendors**: 5 fictional suppliers, one per category; lead time from the dataset's
  delivery_days (mean, std) feeds our Welford lead-time fields through real receipts.

### 4.3 Seeder (`fmcg.sop.exception._kaggle_seed()`, private, idempotent marker param)
Per month, oldest first, as the demo admin with dates back-dated after each step:
1. **Purchase**: one PO per vendor (qty = next month's units + 10% buffer), confirmed, receipt
   validated, vendor bill posted and paid (last month's bills left open).
2. **Sales**: one SO per customer (lines = its units per SKU), confirmed through `action_confirm`
   (guards run), delivery validated, invoice posted; paid within the customer's terms except
   the last 1–2 months and two chronic late payers (gives real aging and real credit holds).
3. Opening stock once at the start so deliveries never go negative.
Expected volume: ≈ 324 SOs / ~4,000 lines, 60 POs, ~380 invoices/bills. Run time on this Mac
estimated 10–20 min; run once from `odoo shell` (README recipe), never on module install or in tests.

### 4.4 Not from Kaggle (generated, labelled as such)
- **Project**: 4 projects with stages and 8–10 tasks each, assigned to the demo users:
  "Peluncuran SKU Baru 2026" (mirrors the dataset's 2024 new SKUs), "Ekspansi Distributor
  Jawa Barat", "Audit FEFO Gudang Surabaya", "Program Promo Ramadan 2027"; some done, some late.
- **Discuss**: channels #sop-mingguan, #sales-jawa-timur, #gudang-logistik with ~8 messages each
  by demo users, quoting figures computed from the seeded records (top SKU last month, overdue
  total) at seed time.

### 4.5 Theme: Dashboards and Discuss (`fmcg_backend_theme`)
- Dashboards (spreadsheet_dashboard): mesh background, white rounded side panel and sheet card,
  pill-styled dashboard list, filter bar like the control panel.
- Discuss: mesh behind the app, sidebar as a white rounded panel with pill channel items, thread
  area white card, composer rounded; message bubbles untouched (readability).
- Same rules as the theme: colours/radii/shadows only, no layout changes.

### 4.6 Tests
- Prepare script: aggregation on a tiny fixture CSV (exact sums).
- Seeder on a 2-SKU / 1-customer / 2-month fixture: creates SO/PO/invoice/payment, guards not
  bypassed, second run is a no-op.
- Theme: asset test extended (selectors present). Visual check in the browser pane.

## 5. Calls I made (please check)
- Last 12 months of 2024 only, monthly orders per customer (not daily) — fits 8 GB RAM.
- Rupiah factor ×4.000 and 24% gross margin are my assumptions, stated in the README.
- Project and Discuss content is generated, not from Kaggle (the dataset has no such data).
- Seeder is run manually once; tests use small fixtures.
