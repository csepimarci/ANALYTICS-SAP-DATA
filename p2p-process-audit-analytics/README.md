# Purchase-to-Pay Process & Audit Analytics

Process mining and audit analytics on **1.6 million real SAP purchase-to-pay events**, plus
classic fraud and control tests on **SAP-style accounts-payable tables**. Everything ends in one
interactive dashboard.

**▶ Live dashboard:** `https://<your-username>.github.io/p2p-process-audit-analytics/` *(see "Publish the dashboard" below)*

![Dashboard summary](docs/img/summary.jpg)

## The business questions

1. **How does purchasing actually run**, from purchase order to payment, compared with how it should run?
2. **Where are controls bypassed?** These are the 3-way-match failures, purchase orders raised after the invoice, and segregation-of-duties conflicts.
3. **Where are time and effort lost?** That means cycle times, rework and manual work.
4. **Which invoices should an auditor look at first?**

## Key findings (Part A: real SAP data)

| | Finding |
|---|---|
| ⏱ | **Order to payment takes a median of 77 days**, and 10% of items take more than 126 days. The longest single wait is from invoice booking to payment (median 42 days). |
| 🔴 | **27.5% of paid items (50,544) had a payment block removed by hand.** It is the largest source of rework, attached to 25% of the total order value. |
| 🔴 | **3,619 purchase orders were created after the vendor had already invoiced** (1.7%). These "after-the-fact" POs are concentrated in *Others* (16.8%), *Logistics* (13.1%) and *Trading & End Products* (7.9%), compared with 0.4% in *Packaging*, the largest spend area. |
| 🟠 | **In 2.8% of items the same person ordered and confirmed the goods receipt.** In the "3-way match, invoice after GR" category it is **31.5%** (2,347 of 7,447). |
| 🟠 | **655 three-way-match items were paid without a goods receipt (566) or before it (89).** |
| ✅ | **Controls enforced by the system hold.** No invoice was booked before goods receipt where SAP requires the receipt first (0 of 11,106), and no user both ordered and booked the invoice for the same item. |
| ℹ️ | **7,415 distinct process paths.** The most common path covers only 20% of items. |
| ℹ️ | **96% of invoice bookings are done by named users.** Invoice capture (e-invoicing or OCR) is the clearest automation candidate. |

> Monetary values in the public log were anonymised by the publisher with a linear transform.
> Relative sizes are meaningful; absolute euro amounts are not.

![Process map and variants](docs/img/process-map.jpg)

## Part B: audit tests on SAP-style tables (synthetic data)

Invoice-level fraud tests need fields the public event log doesn't contain: bank details, invoice
references and entry times. So a seeded generator creates a realistic accounts-payable dataset in
**SAP's own table and field structure**:

| Table | What it is | Key fields used |
|---|---|---|
| `BKPF` / `BSEG` | Accounting document header / line items | `BELNR`, `XBLNR`, `CPUDT`, `CPUTM`, `USNAM`, `LIFNR`, `WRBTR`, `EBELN` |
| `LFA1` / `LFBK` | Vendor master / vendor bank details | `LIFNR`, `ERNAM`, `BANKL`, `BANKN` |
| `EKKO` / `EKPO` | Purchase order header / item | `EBELN`, `LIFNR`, `NETWR` |
| `PA0009` | HR infotype 0009: employee bank details | `PERNR`, `BANKL`, `BANKN` |
| `USR02` | Users (dialog vs. batch) | `BNAME`, `USTYP` |

104 anomalies were planted. Realistic noise was also added: month-end weekend postings, monthly
rent at round amounts, and invoices that share an amount by coincidence. Each test is therefore
scored like a real audit analytic: how many planted issues it caught, and how much it flagged
that wasn't one.

| Test | SAP tables | Flagged | Planted caught | Precision |
|---|---|---|---|---|
| Duplicate invoices (reference normalised, fuzzy match) | BKPF, BSEG | 45 pairs | 45 / 45 | 100% |
| Split purchases just below the 10,000 approval limit | BKPF, BSEG | 56 invoices | 35 / 35 | 63% |
| Manual postings at weekends or at night | BKPF, USR02 | 58 invoices | 18 / 18 | 31% |
| Benford's law by vendor (MAD + chi-square) | BSEG | 1 vendor | 1 / 1 | 100% |
| Vendor paid into an employee's bank account | LFBK, PA0009 | 3 vendors | 3 / 3 | 100% |
| Same user created the vendor and posted its invoices | LFA1, BKPF | 2 vendors | 2 / 2 | 100% |
| Round-number amounts (supporting indicator) | BSEG | 63 invoices | n/a | n/a |

Each invoice then gets a **weighted risk score** from the tests it fails, and the ranked list goes
to [`data/sap/exceptions.csv`](data/sap/exceptions.csv), the worklist an auditor would start from.

*Honest caveat:* the tests were written knowing what was planted, so high recall is expected. The
interesting part is precision. For example, a naive duplicate check (same vendor and amount) flags
551 pairs, 506 of them coincidental. Adding a normalised invoice-reference match brings it down to the 45 real ones.

## Method

**Data cleaning (Part A)**
- The 730 MB XES (XML) log is streamed trace by trace with `lxml`, so it never sits in memory whole, and flattened into a case table and an event table.
- 86 cases are removed because they contain impossible timestamps (1948, 2020). The orders are from 2018.
- 132,748 events repeat the same step within the same minute, mostly service entry sheet lines. They are **kept**: timestamps only have minute precision, so these are separate postings.
- 399,090 events have no user (vendor-side steps, service entry sheets). They are excluded from the segregation-of-duties and automation analysis.

**Process mining**, built from scratch in pandas with no process-mining library:
- *Directly-follows graph*: for every step, which step comes next, how often, and the median waiting time. Drawn as an arc diagram.
- *Variants*: distinct step sequences per item, with immediate repeats merged.
- *Compliance tests*: compare the first timestamp of each milestone per item (PO, goods receipt, invoice receipt, clearing) and the user IDs.
- *Cycle times*: 25th, 50th, 75th and 90th percentiles per stage and per item category.

**Dashboard**: plain HTML, SVG and JavaScript with no chart library. It has a category filter that drives the process map, variants, compliance table and cycle times, plus hover tooltips, table views for every chart, and light and dark mode. The colour palette was checked for colour-blind safety and contrast.

## Run it yourself

```bash
pip install -r requirements.txt
python run_all.py                # downloads the event log (~730 MB) and rebuilds everything
python run_all.py --audit-only   # Part B only, no download
python -m http.server 8000 --directory docs   # then open http://localhost:8000
```

The dashboard reads its data from `docs/data/*.js`, which is already committed. Viewing it needs no
Python, just a browser.

## Publish the dashboard (GitHub Pages)

In the repo: **Settings → Pages → Deploy from a branch → `main` / `/docs` → Save**. After about a minute
it is live at `https://<your-username>.github.io/p2p-process-audit-analytics/`.

## Project structure

```
docs/                  the dashboard (GitHub Pages serves this folder)
  index.html, style.css, app.js
  data/p2p.js          results of the process mining (Part A)
  data/audit.js        results of the audit tests (Part B)
  img/                 screenshots for this README
src/
  download_data.py     fetch the BPI Challenge 2019 log and verify its checksum
  parse_xes.py         stream the XES file into cases.csv / events.csv
  process_mining.py    cleaning, process map, variants, compliance tests, cycle times
  generate_sap_tables.py  synthetic SAP AP tables with planted anomalies (seeded)
  audit_checks.py      audit tests, scoring against the planted anomalies, risk ranking
data/sap/              the generated SAP-style tables, planted anomalies and exceptions.csv
run_all.py             runs the whole pipeline
```

## Data and licence

- **Part A:** van Dongen, B. (2019). *BPI Challenge 2019*. 4TU.ResearchData.
  [doi:10.4121/uuid:d06aff4b-79f0-45e6-8ec8-e19730c248f1](https://doi.org/10.4121/uuid:d06aff4b-79f0-45e6-8ec8-e19730c248f1).
  Licensed CC BY 4.0. The raw file is not included in this repo; `src/download_data.py` fetches it.
- **Part B:** fully synthetic. No real company, vendor or person is represented.
- SAP, S/4HANA and the SAP table names are trademarks or terminology of SAP SE. This is an independent portfolio project, not affiliated with SAP.
