# Demo script: S&OP Control Cockpit and Copilot

Length: about 2 minutes 40 seconds. Voice-over in Indonesian, screen text in English (Odoo UI names). Audience: HR lead or General Manager of an FMCG company. They will not install Odoo, so every number on screen must come from a click-through the viewer can see.

Demo users (local demo only, password `demo`): `sales.demo` (Sari, Sales), `salesmgr.demo` (Budi, Sales Manager), `finance.demo` (Rina, Finance Manager).

## Numbers on screen (demo database, generated 2026-11-30)

These come from the final-fix verification run on `fmcg_dev` (2026-11-30, as `salesmgr.demo`). If the screen differs, the database was regenerated on another day: re-read the screen and adjust the voice-over, do not read these numbers blindly.

| Item | Value |
|---|---|
| Rupiah protected (this month) | Rp 281.400 (previous period Rp 99.504, shown as +182,8%) |
| Parts | margin gap Rp 16.400, shelf-life avoided Rp 55.000, credit held Rp 60.000, forecast excess Rp 150.000 |
| Exceptions blocked / awaiting approval | 4 (previous period 3, +33,3%) / 1 |
| Working capital at risk | Rp 5.155.000 (overdue receivables plus near-expiry stock at cost) |
| Safety-stock alerts | 1 (Ice Cream Cup: 113 on hand, reorder point 117,7) |
| Funnel, count | Quotations 7, Margin cleared 5, Credit cleared 5, Delivered 4 |
| Funnel, value | Quotations Rp 8.599.500, Margin cleared Rp 4.819.500, Credit cleared Rp 4.819.500, Delivered Rp 4.339.500 |
| Exception trend (Jun to Nov 2026) | 1, 2, 3, 2, 3, 4 rows per month (earlier months: demo attempts blocked by the guards and rejected, back-dated) |
| Vendor answer | Yogurt 8,2 days (σ 2,6, 5 receipts), UHT 6,5 (σ 1,5, 4), ice cream 4,1 (σ 0,7, 6) |
| Calendar, December 2026 | Expiry dots 9 Dec (YOG-NEAR) and 18 Dec (YOG-EXP18); receipt dots 3 Dec and 12 Dec |

## Before recording

1. Restart Odoo so assets are rebuilt: `venv/bin/python odoo/odoo-bin -c odoo.conf -d fmcg_dev --http-port 8070` (the user's own Odoo keeps port 8069).
2. Log in once as each of the three users in a normal browser window to warm the asset bundles, then log out. The first load after a restart is slow and shows a blank screen.
3. Browser window 1440 to 1920 px wide, browser zoom 100%, dev tools closed, bookmarks bar hidden, notifications off. The Copilot is docked at 1440 px and wider; below that it is a drawer.
4. Check the cockpit numbers against the table above. The demo dates are relative to the day the demo history was generated (2026-11-30): lots expire and receipts arrive a fixed number of days after that day, and the weekly deliveries are back-dated from it. After roughly 90 days the scenarios go stale.
5. On a fresh database, regenerate the demo (load once, see README "Loading the demo data"). The history generator is idempotent per database: a second run on the same database does nothing, so it cannot double the data. The generator itself is `fmcg.sop.exception._demo_generate_history`, called at the end of `data/demo_fmcg.xml`.
6. The calendar opens on the current month. If the current month has no events (it was empty on 2026-11-30), plan to click the next-month arrow, as the script does.
7. Rehearse once with a screen recorder at the target size. Keep the pointer slow; viewers follow it.

## Shot list

### Shot 1: Open the cockpit (0:00 to 0:15)

- **Login:** `salesmgr.demo`.
- **Clicks:** Apps menu, FMCG S&OP Control, Cockpit. Pause 3 seconds on the full screen.
- **Voice-over:** "Ini S&OP Control Cockpit. Dalam satu layar, kita lihat berapa Rupiah yang berhasil dilindungi sistem bulan ini."

### Shot 2: The KPI strip (0:15 to 0:30)

- **Clicks:** Point (no click) to Rupiah protected, then Exceptions blocked, Awaiting approval, Working capital at risk.
- **Voice-over:** "Bulan ini sistem menahan transaksi senilai dua ratus delapan puluh satu ribu empat ratus Rupiah, empat transaksi diblokir, satu menunggu persetujuan. Modal kerja yang berisiko lima juta seratus lima puluh lima ribu Rupiah." (This is a small demo dataset; say so if asked.)

### Shot 3: Drill down from the blue Margin card (0:30 to 0:50)

- **Login:** still `salesmgr.demo`.
- **Clicks:** Blue Margin card, click the arrow button (the up-right arrow). The filtered list of blocked sales orders opens. Open the blocked order.
- **Voice-over:** "Setiap angka bisa diklik sampai ke dokumen aslinya. Ini pesanan dengan margin di bawah batas delapan persen. Sistem menolak konfirmasinya."

### Shot 4: The block as the salesperson (0:50 to 1:10)

- **Login:** log out, log in as `sales.demo`.
- **Clicks:** Sales, Orders, open the low-margin demo order, click Confirm. The block message appears. Then FMCG S&OP Control, Exception Register (Open filter on), open the row, click Request Override.
- **Voice-over:** "Sales tidak bisa menekan konfirmasi begitu saja. Pelanggaran tercatat di Exception Register, dan Sales hanya bisa meminta override."
- **Note:** In the generated demo, `sales.demo` has already requested an override on the margin row, so the row may already be Requested. If so, only show the row and its status. If the request already exists, skip the Request Override click.

### Shot 5: Approval and segregation of duties (1:10 to 1:35)

- **Login:** log out, log in as `salesmgr.demo`.
- **Clicks:** Exception Register, open the Requested margin row, click Approve. The row turns Approved and the order shows approved.
- **Refusal (optional, check beforehand):** Open a margin or forecast row that this user requested himself (click Request Override on an open row, then Approve). Odoo refuses with the message "Requester cannot approve their own exception". This was not clicked in a browser for this document: rehearse it, and cut it if the demo data has no suitable open row.
- **Note:** Approving the margin row lowers Rupiah protected by Rp 16.400 (an approved override is a risk the business accepted, so it no longer counts as protected). Say so, or film Shot 8 before Shot 5.
- **Voice-over:** "Yang menyetujui harus orang lain, bukan yang meminta. Kalau peminta mencoba menyetujui sendiri, sistem menolak. Jejaknya tersimpan di chatter."

### Shot 6: The Copilot quick asks (1:35 to 2:05)

- **Login:** `salesmgr.demo`. Back to Cockpit.
- **Clicks:** In the right panel, click the four quick-ask pills in order:
  1. "Berapa margin & piutang yang ditahan bulan ini?" (answer lists the four parts and the total)
  2. "Batch mana yang hampir expired?"
  3. "Vendor mana lead time-nya paling lama?" (answer ranks vendors by measured mean lead time, then by its spread)
  4. "Audit order ..." (the pill uses the newest blocked sales order's name)
  Then type one free-text question: `Berapa modal kerja yang berisiko?` and press Enter. Click one linked record in an answer to show it opens the real record.
- **Voice-over:** "Copilot ini bukan AI. Ini asisten berbasis aturan yang membaca data Odoo langsung, di server sendiri, tidak ada data yang keluar. Jawabannya selalu bisa ditelusuri ke dokumennya."
- **Do not say:** "AI", "LLM", "machine learning".

### Shot 7: Calendar and funnel (2:05 to 2:30)

- **Clicks:** Scroll to the bottom row. In the calendar click the next-month arrow. The red expiry dots (9 and 18 Dec) and the blue receipt dots (3 and 12 Dec) appear. Click one day to open its records. Then, in the funnel, click Value, then Count.
- **Voice-over:** "Kalender menunjukkan batch yang akan kedaluwarsa dan penerimaan barang yang datang. Corong ini menunjukkan berapa pesanan yang lolos tiap tahap, dari penawaran sampai terkirim, dalam Rupiah atau jumlah."

### Shot 8: Close on Rupiah protected (2:30 to 2:40)

- **Clicks:** Scroll to the top. Rest on the Rupiah protected tile for 3 seconds.
- **Voice-over:** "Intinya: kebijakan S&OP dijalankan saat transaksi terjadi, dan hasilnya terlihat dalam Rupiah."

## After recording

- Log out of the demo users.
- Do not publish the `demo` password anywhere outside the local demo.
- The numbers are demo data. In any caption, say "demo data".
