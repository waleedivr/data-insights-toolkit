# Data Insights Toolkit

Turn a CSV of transactions into a business report you can act on: summary statistics, monthly trends, best and worst performers, customer concentration, charts and a Markdown report — in one command.

[![tests](https://github.com/waleedivr/data-insights-toolkit/actions/workflows/tests.yml/badge.svg)](https://github.com/waleedivr/data-insights-toolkit/actions/workflows/tests.yml)

Built for the questions a business owner actually asks: *Is revenue growing? Which product carries the month? Which customer are we too dependent on? Where is the money leaking?*

![Monthly revenue](chart-monthly-trend.png)

---

## Quick start

```bash
git clone https://github.com/waleedivr/data-insights-toolkit.git
cd data-insights-toolkit

python3 analyze.py sales_sample.csv
```

The demo dataset is included, so this runs immediately with no setup. Output:

```text
  file        sales_sample.csv
  columns     date=order_date  value=revenue  group=product  customer=customer
  rows        260
  total       4,573,217.86
  average     17,589.30
  top group   Analytics Pro licence (640,091.79, 14.0%)
  months      12 (2026-01 → 2026-12)

  report      report/report.md
  chart       report/chart-monthly-trend.png
  chart       report/chart-top-groups.png
```

Open `report/report.md` — it contains the tables and the findings:

```markdown
## 5. What the numbers say

- Revenue trend is up: 2026-01 closed at 100,134.28 and 2026-12 at 846,192.82 (+745.1%).
- Strongest month is 2026-12 with 846,192.82; weakest is 2026-01 with 100,134.28.
- Top performer is 'Analytics Pro licence' with 640,091.79 (14.0% of revenue).
- The top 5 of 12 groups generate 66.2% of total revenue.
- 28 customers, 100.0% of them repeat buyers.
```

A complete example report is in [`example-report.md`](example-report.md).

---

## What you get

| Output | Contents |
| --- | --- |
| Terminal summary | Rows, total, average, top group, month range |
| `report.md` | Overview table, monthly trend with change %, top and weakest performers, top customers, plain-language findings |
| `chart-monthly-trend.png` | Monthly revenue line with value labels |
| `chart-top-groups.png` | Horizontal bar chart of the leading products or categories |

---

## Using your own data

The script needs a CSV with a header row. Point it at the file:

```bash
python3 analyze.py my_sales.csv
```

Column names are detected automatically:

- **date** — a column named `date`, `order_date`, `created_at`, … or any column whose values parse as dates.
- **value** — a numeric column named `revenue`, `total`, `amount`, `sales`, … or the last numeric column found.
- **group** — a low-cardinality text column named `product`, `category`, `plan`, `channel`, … (this is what gets ranked).
- **customer** — a column named `customer`, `client`, `account`, … (optional).

Every guess can be overridden:

```bash
python3 analyze.py orders.csv \
  --date-col created_at \
  --value-col grand_total \
  --group-col sku \
  --customer-col company \
  --top 8 \
  --out reports/december
```

### Options

| Flag | Default | Meaning |
| --- | --- | --- |
| `csv_path` | — | CSV file to analyse |
| `--out` | `report` | Output folder for the report and charts |
| `--top` | `5` | How many top and bottom rows to show |
| `--date-col` | auto | Column holding the date |
| `--value-col` | auto | Column holding the amount |
| `--group-col` | auto | Column to rank |
| `--customer-col` | auto | Column holding the customer |
| `--quantity-col` | auto | Column holding units, if you have one |
| `--no-charts` | off | Skip the PNG charts (report still works) |

Numbers are parsed leniently: `1,250.50`, `EGP 3200`, `(400)` for negatives, `12.5%`-style strings and European `1.234,56` all work.

---

## Tests

The suite uses the standard library `unittest` module, so it needs nothing beyond
Python itself. Run it from the repository root:

```bash
python3 -m unittest discover -s tests -v
```

```text
test_charts_are_embedded_only_when_generated (test_analyze.ReportTests) ... ok
test_monthly_totals_are_sorted_and_summed (test_analyze.AggregateTests) ... ok
test_runs_on_the_bundled_sample (test_analyze.EndToEndTests) ... ok
...
----------------------------------------------------------------------
Ran 57 tests in 0.45s

OK
```

What is covered:

| Area | Tests |
| --- | --- |
| `clean_number()` | thousands separators, currency prefixes, `(400)` negatives, percent strings, European `1.234,56`, blanks and junk |
| `parse_date()` | ISO, slashes, day-first dates, timestamps with `Z`, invalid values |
| `read_csv()` | delimiter sniffing, BOM headers, blank lines, missing file, header without rows |
| Column detection | hint names, value fallback, date detection from values, explicit overrides, missing columns |
| Aggregation | monthly totals, group ranking, customer ranking, trend slope |
| Report | every section, totals, date span, weakest performers, chart embedding |
| End to end | the bundled sample CSV through `main()`, column flags, `--top` validation |
| Charts | both PNGs written (skipped automatically when matplotlib is missing) |

The chart tests skip themselves when matplotlib is not installed, so the suite is
green on a bare Python 3.8+ checkout.

GitHub Actions runs the same suite on Python 3.10, 3.12 and 3.13 for every push and
pull request, then runs the sample report end to end and checks the report and both
charts were written (`.github/workflows/tests.yml`).

---

## Requirements

- Python 3.8 or newer.
- `matplotlib` for charts only: `pip install -r requirements.txt`. Without it, the script prints a note and still writes the Markdown report.

No pandas, no other dependencies. The CSV parsing, statistics and report generation use the standard library.

---

## Project structure

```text
data-insights-toolkit/
├── analyze.py               # the analyser and report writer
├── generate_sample_data.py  # rebuilds sales_sample.csv (seeded, reproducible)
├── sales_sample.csv         # 260 demo orders across 2026
├── example-report.md        # a real report generated from the sample data
├── tests/test_analyze.py    # 57 unit and end-to-end tests (stdlib unittest)
├── .github/workflows/tests.yml  # CI: tests + a real end-to-end run on every push
├── chart-monthly-trend.png  # chart written by analyze.py
├── chart-top-groups.png     # chart written by analyze.py
├── requirements.txt
├── LICENSE
└── README.md
```

---

## How it works

1. **Load** — reads the CSV, sniffs the delimiter, drops blank rows.
2. **Detect** — scores each column as date, numeric or categorical and picks the date, value, group and customer columns.
3. **Aggregate** — monthly totals with month-over-month change, group ranking with share of revenue, customer ranking with repeat-buyer rate.
4. **Explain** — turns the numbers into sentences: trend direction, strongest and weakest month, concentration in the top few groups, dependence on the top 10% of customers.
5. **Write** — renders `report.md` and the charts.

Extending it is a single function: add a metric to `build_insights()` and a row to `write_report()`.

### Rebuilding the demo data

```bash
python3 generate_sample_data.py --rows 400 --seed 7
```

The generator produces a realistic B2B reseller: twelve products, four categories, twenty-eight customers, four regions, a summer dip and a strong fourth quarter.

---

## License

MIT — see [LICENSE](LICENSE).
