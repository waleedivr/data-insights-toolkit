#!/usr/bin/env python3
"""Tests for analyze.py.

Run from the repository root:

    python3 -m unittest discover -s tests -v

Only the standard library is required. The chart tests skip themselves when
matplotlib is not installed, so the suite passes on a bare Python 3.8+.
"""

from __future__ import annotations

import os
import statistics
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from io import StringIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import analyze  # noqa: E402  (path set up above)

SAMPLE_CSV = ROOT / "sales_sample.csv"


def write_temp(directory: str, name: str, text: str) -> str:
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    return path


def sample_rows():
    return [
        {"order_date": "2026-01-05", "product": "POS Terminal", "customer": "Delta Foods", "revenue": "1,000.00"},
        {"order_date": "2026-01-20", "product": "Training workshop", "customer": "Delta Foods", "revenue": "500.00"},
        {"order_date": "2026-02-03", "product": "POS Terminal", "customer": "Nile Retail", "revenue": "2,000.00"},
        {"order_date": "2026-02-18", "product": "Support plan", "customer": "", "revenue": "250.50"},
    ]


def records_from(rows, date_col="order_date", value_col="revenue", group_col="product", customer_col="customer"):
    dataset = analyze.Dataset(
        path="memory.csv",
        rows=rows,
        columns=list(rows[0].keys()),
        date_col=date_col,
        value_col=value_col,
        group_col=group_col,
        customer_col=customer_col,
        quantity_col=None,
    )
    return analyze.to_records(dataset)


class CleanNumberTests(unittest.TestCase):
    def test_plain_number(self):
        self.assertEqual(analyze.clean_number("3200"), 3200.0)
        self.assertEqual(analyze.clean_number("3200.75"), 3200.75)

    def test_currency_prefix_and_spaces(self):
        self.assertEqual(analyze.clean_number("EGP 3200"), 3200.0)
        self.assertEqual(analyze.clean_number("  EGP  3,200.50 "), 3200.5)

    def test_thousands_separator(self):
        self.assertEqual(analyze.clean_number("1,250.50"), 1250.5)
        self.assertEqual(analyze.clean_number("1,234,567.89"), 1234567.89)

    def test_parentheses_mean_negative(self):
        self.assertEqual(analyze.clean_number("(400)"), -400.0)
        self.assertEqual(analyze.clean_number("(1,200.25)"), -1200.25)

    def test_minus_sign(self):
        self.assertEqual(analyze.clean_number("-1,000"), -1000.0)

    def test_single_comma_is_decimal(self):
        self.assertEqual(analyze.clean_number("4,5"), 4.5)

    def test_european_format_uses_last_separator_as_decimal(self):
        # 1.234,56 is one thousand two hundred thirty four and 56 cents.
        self.assertEqual(analyze.clean_number("1.234,56"), 1234.56)
        self.assertEqual(analyze.clean_number("1.234.567,89"), 1234567.89)

    def test_percent_sign_is_stripped(self):
        self.assertEqual(analyze.clean_number("12.5%"), 12.5)

    def test_blank_and_junk_return_none(self):
        for raw in ("", "   ", "-", "abc", None, "n/a"):
            self.assertIsNone(analyze.clean_number(raw), raw)


class ParseDateTests(unittest.TestCase):
    def test_iso_date(self):
        self.assertEqual(analyze.parse_date("2026-03-01"), date(2026, 3, 1))

    def test_slash_forms(self):
        self.assertEqual(analyze.parse_date("2026/03/01"), date(2026, 3, 1))
        self.assertEqual(analyze.parse_date("01/03/2026"), date(2026, 3, 1))

    def test_day_first_is_used_for_ambiguous_values(self):
        # DATE_FORMATS lists %d/%m/%Y before %m/%d/%Y.
        self.assertEqual(analyze.parse_date("03/04/2026"), date(2026, 4, 3))

    def test_timestamp_forms(self):
        self.assertEqual(analyze.parse_date("2026-03-01 10:22:00"), date(2026, 3, 1))
        self.assertEqual(analyze.parse_date("2026-03-01T10:22:00Z"), date(2026, 3, 1))

    def test_invalid_and_blank(self):
        self.assertIsNone(analyze.parse_date("not a date"))
        self.assertIsNone(analyze.parse_date(""))
        self.assertIsNone(analyze.parse_date(None))


class ReadCsvTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def test_reads_header_and_rows(self):
        path = write_temp(self.tmp, "a.csv", "date,revenue\n2026-01-01,10\n2026-01-02,20\n")
        columns, rows = analyze.read_csv(path)
        self.assertEqual(columns, ["date", "revenue"])
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]["revenue"], "20")

    def test_blank_lines_are_dropped(self):
        path = write_temp(self.tmp, "b.csv", "date,revenue\n2026-01-01,10\n,\n2026-01-02,20\n")
        _, rows = analyze.read_csv(path)
        self.assertEqual(len(rows), 2)

    def test_semicolon_delimiter_is_sniffed(self):
        path = write_temp(self.tmp, "c.csv", "date;revenue\n2026-01-01;10\n2026-01-02;20\n")
        columns, rows = analyze.read_csv(path)
        self.assertEqual(columns, ["date", "revenue"])
        self.assertEqual(rows[0]["revenue"], "10")

    def test_utf8_bom_header_is_stripped(self):
        path = os.path.join(self.tmp, "d.csv")
        with open(path, "w", encoding="utf-8-sig", newline="") as handle:
            handle.write("date,revenue\n2026-01-01,10\n")
        columns, _ = analyze.read_csv(path)
        self.assertEqual(columns[0], "date")

    def test_missing_file_exits(self):
        with self.assertRaises(SystemExit) as caught:
            analyze.read_csv(os.path.join(self.tmp, "nope.csv"))
        self.assertIn("file not found", str(caught.exception))

    def test_header_without_rows_exits(self):
        path = write_temp(self.tmp, "e.csv", "date,revenue\n")
        with self.assertRaises(SystemExit) as caught:
            analyze.read_csv(path)
        self.assertIn("no data rows", str(caught.exception))

    def test_empty_file_exits(self):
        path = write_temp(self.tmp, "f.csv", "")
        with self.assertRaises(SystemExit):
            analyze.read_csv(path)


class DetectTests(unittest.TestCase):
    def setUp(self):
        self.columns = ["order_date", "customer", "product", "units", "unit_price", "revenue"]
        self.rows = sample_rows()
        for row in self.rows:
            row["units"] = "2"
            row["unit_price"] = "500.00"

    def test_detects_by_hint_names(self):
        self.assertEqual(analyze.detect(self.columns, self.rows, None, "date"), "order_date")
        self.assertEqual(analyze.detect(self.columns, self.rows, None, "value"), "revenue")
        self.assertEqual(analyze.detect(self.columns, self.rows, None, "group"), "product")
        self.assertEqual(analyze.detect(self.columns, self.rows, None, "customer"), "customer")
        self.assertEqual(analyze.detect(self.columns, self.rows, None, "quantity"), "units")

    def test_detects_date_from_values_when_name_is_odd(self):
        rows = [dict(row, when=row.pop("order_date")) for row in self.rows]
        columns = ["when", "product", "revenue"]
        self.assertEqual(analyze.detect(columns, rows, None, "date"), "when")

    def test_value_falls_back_to_last_numeric_column(self):
        columns = ["day", "qty", "amount_x"]
        rows = [{"day": "2026-01-01", "qty": "2", "amount_x": "10.5"}]
        self.assertEqual(analyze.detect(columns, rows, None, "value"), "amount_x")

    def test_no_numeric_column_exits(self):
        columns = ["day", "note"]
        rows = [{"day": "2026-01-01", "note": "hello"}]
        with self.assertRaises(SystemExit) as caught:
            analyze.detect(columns, rows, None, "value")
        self.assertIn("no numeric column", str(caught.exception))

    def test_explicit_override_is_used(self):
        self.assertEqual(analyze.detect(self.columns, self.rows, "unit_price", "value"), "unit_price")

    def test_explicit_unknown_column_exits(self):
        with self.assertRaises(SystemExit) as caught:
            analyze.detect(self.columns, self.rows, "turnover", "value")
        self.assertIn("turnover", str(caught.exception))

    def test_customer_is_optional(self):
        columns = ["order_date", "product", "revenue"]
        rows = [{"order_date": "2026-01-01", "product": "A", "revenue": "10"}]
        self.assertIsNone(analyze.detect(columns, rows, None, "customer"))


class RecordTests(unittest.TestCase):
    def test_maps_every_field(self):
        records = records_from(sample_rows())
        self.assertEqual(len(records), 4)
        first = records[0]
        self.assertEqual(first.when, date(2026, 1, 5))
        self.assertEqual(first.value, 1000.0)
        self.assertEqual(first.group, "POS Terminal")
        self.assertEqual(first.customer, "Delta Foods")

    def test_rows_without_a_number_are_skipped(self):
        rows = sample_rows()
        rows[1]["revenue"] = "n/a"
        records = records_from(rows)
        self.assertEqual(len(records), 3)
        self.assertNotIn(500.0, [record.value for record in records])

    def test_missing_group_becomes_unknown(self):
        rows = sample_rows()
        rows[0]["product"] = ""
        self.assertEqual(records_from(rows)[0].group, "Unknown")

    def test_missing_customer_column_leaves_customer_empty(self):
        records = records_from(sample_rows(), customer_col=None)
        self.assertEqual({record.customer for record in records}, {""})

    def test_no_usable_rows_exits(self):
        rows = [{"order_date": "2026-01-05", "product": "A", "customer": "", "revenue": "n/a"}]
        with self.assertRaises(SystemExit) as caught:
            records_from(rows)
        self.assertIn("no usable rows", str(caught.exception))


class AggregateTests(unittest.TestCase):
    def setUp(self):
        self.records = records_from(sample_rows())

    def test_monthly_totals_are_sorted_and_summed(self):
        monthly = analyze.monthly_totals(self.records)
        self.assertEqual([key for key, _, _ in monthly], ["2026-01", "2026-02"])
        self.assertAlmostEqual(monthly[0][1], 1500.0)
        self.assertEqual(monthly[0][2], 2)
        self.assertAlmostEqual(monthly[1][1], 2250.5)
        self.assertEqual(monthly[1][2], 2)

    def test_monthly_totals_skip_rows_without_a_date(self):
        records = [analyze.Record(when=None, value=99.0, group="A", customer="", quantity=None)]
        self.assertEqual(analyze.monthly_totals(records), [])

    def test_group_totals_are_ranked_by_revenue(self):
        groups = analyze.group_totals(self.records)
        self.assertEqual([name for name, _, _ in groups], ["POS Terminal", "Training workshop", "Support plan"])
        self.assertAlmostEqual(groups[0][1], 3000.0)
        self.assertEqual(groups[0][2], 2)

    def test_customer_totals_skip_blank_customers(self):
        customers = analyze.customer_totals(self.records)
        self.assertEqual([name for name, _, _ in customers], ["Nile Retail", "Delta Foods"])
        self.assertAlmostEqual(customers[0][1], 2000.0)
        self.assertAlmostEqual(customers[1][1], 1500.0)

    def test_slope_direction(self):
        self.assertAlmostEqual(analyze.slope([1, 2, 3, 4]), 1.0)
        self.assertAlmostEqual(analyze.slope([4, 3, 2, 1]), -1.0)
        self.assertEqual(analyze.slope([5, 5, 5]), 0.0)
        self.assertEqual(analyze.slope([5]), 0.0)


class FormatTests(unittest.TestCase):
    def test_money(self):
        self.assertEqual(analyze.money(1234.5), "1,234.50")
        self.assertEqual(analyze.money(-99.005 + 0.0), "-99.00")

    def test_pct(self):
        self.assertEqual(analyze.pct(12.345), "12.3%")
        self.assertEqual(analyze.pct(12.345, 2), "12.35%")

    def test_share(self):
        self.assertEqual(analyze.share(25, 100), "25.0%")
        self.assertEqual(analyze.share(5, 0), "0.0%")


class InsightTests(unittest.TestCase):
    def setUp(self):
        self.records = records_from(sample_rows())
        self.monthly = analyze.monthly_totals(self.records)
        self.groups = analyze.group_totals(self.records)
        self.customers = analyze.customer_totals(self.records)

    def test_reports_growth_direction(self):
        insights = analyze.build_insights(self.records, self.monthly, self.groups, self.customers, 5)
        text = " ".join(insights)
        self.assertIn("Revenue trend is up", text)
        self.assertIn("2026-01", text)
        self.assertIn("2026-02", text)

    def test_reports_best_and_worst_month(self):
        insights = analyze.build_insights(self.records, self.monthly, self.groups, self.customers, 5)
        self.assertTrue(any(line.startswith("Strongest month is 2026-02") for line in insights), insights)

    def test_reports_top_and_weakest_group(self):
        insights = analyze.build_insights(self.records, self.monthly, self.groups, self.customers, 5)
        top_line = [line for line in insights if line.startswith("Top performer is")][0]
        self.assertIn("POS Terminal", top_line)
        self.assertIn("Support plan", top_line)

    def test_reports_customer_concentration(self):
        insights = analyze.build_insights(self.records, self.monthly, self.groups, self.customers, 5)
        line = [line for line in insights if "customers" in line][0]
        self.assertIn("2 customers", line)
        self.assertIn("50.0%", line)

    def test_reports_average_and_median(self):
        insights = analyze.build_insights(self.records, self.monthly, self.groups, self.customers, 5)
        values = [record.value for record in self.records]
        line = [line for line in insights if line.startswith("Average transaction is")][0]
        self.assertIn(analyze.money(statistics.mean(values)), line)
        self.assertIn(analyze.money(statistics.median(values)), line)


class ReportTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.out = self._tmp.name
        self.records = records_from(sample_rows())
        self.dataset = analyze.Dataset(
            path="memory.csv",
            rows=sample_rows(),
            columns=["order_date", "customer", "product", "revenue"],
            date_col="order_date",
            value_col="revenue",
            group_col="product",
            customer_col="customer",
            quantity_col=None,
        )
        self.monthly = analyze.monthly_totals(self.records)
        self.groups = analyze.group_totals(self.records)
        self.customers = analyze.customer_totals(self.records)

    def tearDown(self):
        self._tmp.cleanup()

    def build(self, charts=(), top=5):
        path = analyze.write_report(
            self.dataset, self.records, self.monthly, self.groups, self.customers, list(charts), top, self.out
        )
        with open(path, encoding="utf-8") as handle:
            return path, handle.read()

    def test_report_has_every_section(self):
        path, text = self.build()
        self.assertTrue(os.path.exists(path))
        for heading in ("# Business Insights Report", "## 1. Overview", "## 2. Monthly trend",
                        "## 3. Top", "## 4. Customers", "## 5. What the numbers say"):
            self.assertIn(heading, text)

    def test_report_totals_are_correct(self):
        _, text = self.build()
        self.assertIn("| Transactions | 4 |", text)
        self.assertIn("| Total revenue | 3,750.50 |", text)

    def test_report_lists_source_and_span(self):
        _, text = self.build()
        self.assertIn("memory.csv", text)
        self.assertIn("2026-01-05 → 2026-02-18", text)

    def test_weakest_performers_appear_only_when_groups_exceed_top(self):
        _, text = self.build(top=1)
        self.assertIn("### Weakest performers", text)
        _, text = self.build(top=5)
        self.assertNotIn("### Weakest performers", text)

    def test_charts_are_embedded_only_when_generated(self):
        _, text = self.build()
        self.assertNotIn("![Monthly revenue]", text)
        _, text = self.build(charts=["chart-monthly-trend.png"])
        self.assertIn("![Monthly revenue](chart-monthly-trend.png)", text)


class EndToEndTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.out = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def run_main(self, argv):
        buffer = StringIO()
        with redirect_stdout(buffer):
            code = analyze.main(argv)
        return code, buffer.getvalue()

    def test_runs_on_the_bundled_sample(self):
        code, output = self.run_main([str(SAMPLE_CSV), "--out", self.out, "--no-charts"])
        self.assertEqual(code, 0)
        self.assertIn("rows", output)
        report = os.path.join(self.out, "report.md")
        self.assertTrue(os.path.exists(report))
        with open(report, encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("| Transactions | 260 |", text)
        self.assertIn("Analytics Pro licence", text)

    def test_explicit_column_flags_change_the_mapping(self):
        code, output = self.run_main([
            str(SAMPLE_CSV), "--out", self.out, "--no-charts",
            "--value-col", "revenue", "--group-col", "category", "--customer-col", "customer",
        ])
        self.assertEqual(code, 0)
        self.assertIn("group=category", output)

    def test_top_must_be_positive(self):
        with self.assertRaises(SystemExit):
            analyze.main([str(SAMPLE_CSV), "--out", self.out, "--no-charts", "--top", "0"])

    def test_unknown_column_is_reported(self):
        with self.assertRaises(SystemExit) as caught:
            analyze.main([str(SAMPLE_CSV), "--out", self.out, "--no-charts", "--value-col", "nope"])
        self.assertIn("nope", str(caught.exception))


class ChartTests(unittest.TestCase):
    def setUp(self):
        try:
            import matplotlib  # noqa: F401
        except ImportError:
            self.skipTest("matplotlib is not installed")

    def test_writes_both_charts(self):
        monthly = [("2026-01", 100.0, 2), ("2026-02", 200.0, 3)]
        groups = [("A", 200.0, 3), ("B", 100.0, 2)]
        with tempfile.TemporaryDirectory() as out:
            written = analyze.make_charts(monthly, groups, 5, out)
            self.assertEqual(written, ["chart-monthly-trend.png", "chart-top-groups.png"])
            for name in written:
                path = os.path.join(out, name)
                self.assertTrue(os.path.exists(path))
                self.assertGreater(os.path.getsize(path), 1000)

    def test_single_month_skips_the_trend_chart(self):
        monthly = [("2026-01", 100.0, 2)]
        with tempfile.TemporaryDirectory() as out:
            written = analyze.make_charts(monthly, [], 5, out)
            self.assertEqual(written, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
