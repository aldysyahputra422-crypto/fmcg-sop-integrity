# Research foundation

Each claim below was taken from the source's abstract (and, for sources 1 to 4, its full text). Nothing here is quoted from memory. Each entry has a **Verified** line that says how that source was checked: sources 1 to 4 on 2026-11-29 (publisher page and full-text PDF); sources 5 to 8 on 2026-11-30 (the publisher's abstract page was opened, and the bibliographic details of sources 6 to 8 were cross-checked against the DOI record on Crossref). Where a detail could not be verified, the entry says so. Where a source is a simulation, a numerical study or a case study, the entry says so, because that limits what it can show.

The sources support the design choices of the module. They do not prove that this module produces a given saving. The Rupiah figures in the cockpit come from the demo database, not from any paper.

## A. Bullwhip, forecast discipline and expiry (verified 2026-11-29)

### 1. Bidari, Robbani, Yulvania & Setiafindari (2025)

- **Citation:** Bidari, A. P., Robbani, I., Yulvania, F., & Setiafindari, W. (2025). Analisis Variabilitas Permintaan dan Bullwhip Effect dalam Rantai Pasok Sayur Organik: Implikasi bagi Manajemen Persediaan. *Jurnal Teknologi dan Manajemen Industri Terapan (JTMIT)*, 4(I), 52–62.
- **DOI:** https://doi.org/10.55826/jtmit.v4iI.414
- **Verified:** publisher page and full-text PDF opened, 2026-11-29.
- **What it shows:** A case study of an organic-vegetable supply chain. The bullwhip effect is 25% at the distributor and 11% at the retailer, driven by over-ordering to hedge against spoilage.
- **Where used in the module:** Motivates the monthly forecast cap (Forecast Spikes card, forecast rule) and the "forecast excess at cost" part of Rupiah protected.

### 2. Al-khazan & Mansur (2026)

- **Citation:** Al-khazan, B. A. A. Y. A., & Mansur, A. (2026). Simulation-Based Analysis of the Bullwhip Effect in a Multi-Echelon Bottled Water Supply Chain. *JTMIT*, 5(4), 1872–1878.
- **DOI:** https://doi.org/10.55826/jtmit.v5i4.1980
- **Verified:** publisher page and full-text PDF opened, 2026-11-29.
- **What it shows:** A simulation of a hypothetical three-echelon chain (1,000 replications). The cumulative distributor-to-customer variability ratio is 5.175 (95% interval 4.570–5.936). The authors state it models policy behaviour, not a real company.
- **Where used in the module:** Background for why order amplification is worth capping at the order desk. Not used for any number in the cockpit.

### 3. Ghania, Permana & Okitasari (2026)

- **Citation:** Ghania, A., Permana, T., & Okitasari, H. (2026). Bullwhip Effect in Logistics: Bibliometric Analysis and Multi-Criteria Decision-Making Approaches. *Simetris: Jurnal Teknik Mesin, Industri, Elektro dan Ilmu Komputer*, 17(1), 305–327.
- **DOI:** https://doi.org/10.24176/simet.v17i1.16723
- **Verified:** publisher page and full-text PDF opened, 2026-11-29.
- **What it shows:** A review of 494 articles (selected from 1,081, period 2020–2025) plus a fuzzy-AHP expert ranking. Policy and coordination is the top mitigation priority, followed by inventory management, information sharing (VMI) and demand forecasting.
- **Where used in the module:** Supports enforcing policy inside the ERP transaction (the guard and the Exception Register) rather than in a spreadsheet.

### 4. Zahira & Setyawan (2025)

- **Citation:** Zahira, A. D., & Setyawan, E. B. (2025). Implementasi Model Persediaan Multi-Item Probabilistik Berbasis Kadaluwarsa untuk Menurunkan Total Biaya pada Industri FMCG. *Jurnal Ilmiah Teknik Industri (Universitas Tarumanagara)*, 13(3), 163–174.
- **DOI:** https://doi.org/10.24912/jitiuntar.v13i3.37281
- **Verified:** publisher page and full-text PDF opened, 2026-11-29.
- **What it shows:** A numerical study of 7 FMCG products over 12 months. Total inventory cost falls 71% (Rp200,928,000 to Rp58,220,000) and expiration cost falls 100% (Rp25,773,000 to Rp0) versus the initial condition.
- **Where used in the module:** Motivates expiry-aware stock control: the shelf-life hold, the near-expiry part of working capital at risk, and the expiry dots on the calendar.

## B. Safety stock under demand and lead-time variability (verified 2026-11-30)

### 5. Eppen & Martin (1988)

- **Citation:** Eppen, G. D., & Martin, R. K. (1988). Determining Safety Stock in the Presence of Stochastic Lead Time and Demand. *Management Science*, 34(11), 1380–1390.
- **DOI:** https://doi.org/10.1287/mnsc.34.11.1380
- **Verified:** abstract page opened on the publisher site (pubsonline.informs.org/doi/10.1287/mnsc.34.11.1380), 2026-11-30. Volume and pages taken from the reference list of source 6 on the Wiley site.
- **What it shows:** The abstract treats safety stock when both per-period demand and lead time are random, with known or estimated parameters. It says the standard procedure from the literature can give results "far from the desired result" in examples, presents a corrected procedure, and notes that the calculation is simplified when certain normality assumptions hold (checked by simulation in the appendix).
- **Where used in the module:** The safety-stock engine on `product.template` combines demand variance and lead-time variance in one formula, `SS = z * sqrt(L * sigma_d^2 + dbar^2 * sigma_L^2)`. This is the usual normal-approximation form. The abstract does not print this formula, and it warns that simple procedures can miss the target. That is why the module only recommends a safety stock and never changes a reorder rule without a click on "Apply to reorder rule".

### 6. Chopra, Reinhardt & Dada (2004)

- **Citation:** Chopra, S., Reinhardt, G., & Dada, M. (2004). The Effect of Lead Time Uncertainty on Safety Stocks. *Decision Sciences*, 35(1), 1–24.
- **DOI:** https://doi.org/10.1111/j.1540-5414.2004.02332.x
- **Verified:** abstract page opened on the publisher site (onlinelibrary.wiley.com/doi/10.1111/j.1540-5414.2004.02332.x) and DOI record checked on Crossref, 2026-11-30.
- **What it shows:** Building on Eppen and Martin (1988), the paper shows that the normal approximation of lead-time demand can mislead about whether cutting lead time or cutting lead-time variability lowers reorder points, especially at the service levels where most firms operate. It finds a service-level threshold above 50% below which reorder points rise as lead-time variability falls. The abstract does not state the threshold value. It is an analytical paper, not a field study.
- **Where used in the module:** Justifies carrying the vendor's measured lead-time variance (`sigma_L`, from the Welford statistics on receipts) in the safety-stock formula instead of a fixed lead time, and showing late vendors in the cockpit. It is also a reason to read the number as a recommendation: the sign of the lead-time-variability effect depends on the service level.

## C. Perishables with lead-time uncertainty, and working capital (verified 2026-11-30)

### 7. Hansen, Transchel & Friedrich (2023)

- **Citation:** Hansen, O., Transchel, S., & Friedrich, H. (2023). Replenishment strategies for lost sales inventory systems of perishables under demand and lead time uncertainty. *European Journal of Operational Research*, 308(2), 661–675. (Available online 24 November 2022.)
- **DOI:** https://doi.org/10.1016/j.ejor.2022.11.041
- **Verified:** abstract page opened on ScienceDirect (sciencedirect.com/science/article/abs/pii/S0377221722008980) and DOI record checked on Crossref, 2026-11-30.
- **What it shows:** An inventory model for perishable products with random demand and random lead time in a lost-sales retail setting, compared under first-expired-first-out (FEFO) and last-expired-first-out (LEFO) issuing. Planning with the expected lead time significantly undershoots the target service level, especially under LEFO. Under FEFO the achieved service level overshoots the target, which creates unnecessary waste. A more reliable lead time can significantly reduce waste. This is a model with numerical analysis, set in B2C retail, not a measurement of a distributor.
- **Where used in the module:** Supports using both demand and lead-time variability for perishable SKUs (milk, yogurt, ice cream), keeping FEFO as the removal strategy on lot-tracked products, and treating vendor lead-time reliability as a waste driver. This is the nearest source to the module's setting. Its context (lost sales, retail shelf) differs from the demo's distributor-to-store flow.

### 8. Grosse-Ruyken, Wagner & Jönke (2011)

- **Citation:** Grosse-Ruyken, P. T., Wagner, S. M., & Jönke, R. (2011). What is the right cash conversion cycle for your supply chain? *International Journal of Services and Operations Management*, 10(1), 13 (first page; the last page was not verified).
- **DOI:** https://doi.org/10.1504/IJSOM.2011.041987
- **Verified:** abstract page opened on the publisher site (inderscienceonline.com/doi/abs/10.1504/IJSOM.2011.041987) and DOI record checked on Crossref, 2026-11-30. The page range was not verified.
- **What it shows:** The abstract reports a significant negative relationship between the cash conversion cycle (CCC) and return on capital employed (ROCE), and argues that the right level of CCC depends on the business model, supply-chain design and risk, and must be judged across upstream and downstream partners.
- **Where used in the module:** Frames the "working capital at risk" figure. The module does not compute a CCC. It shows two components of cash that are stuck or threatened right now: overdue receivables and near-expiry stock at cost. The paper supports treating working capital as a performance measure, not the specific figure.

## Not used as evidence: practitioner forum claims

Discussions about "shadow spreadsheets" and ERP workarounds on r/ERP, r/supplychain and r/logistics are anecdotal. They were read for context and are not cited as evidence anywhere in this repository.

## Candidates seen but not used

These appeared in searches and were not verified (no publisher page, full text or DOI record checked), so they are not cited: several supply-chain-finance and working-capital papers returned by the search tool (for example on payment-term extensions and system-dynamics models), and two perishable-issuing papers (blood-bank issuing; maximum shipping age). They can be added later if someone verifies them.
