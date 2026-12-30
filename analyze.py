#!/usr/bin/env python3
"""Turn a CSV of transactions into a business report you can act on.

The script reads a CSV (sales, orders, invoices, any table with a date, a value
and a grouping column), then prints a summary and writes:

    report.md              a Markdown report with tables and findings
    chart-monthly-trend.png
    chart-top-groups.png

Column names are detected automatically, and every detection can be overridden
from the command line.

Examples
--------
    python3 analyze.py sales_sample.csv
    python3 analyze.py data.csv --top 8
    python3 analyze.py data.csv --date-col order_date --value-col revenue \\
        --group-col product --customer-col customer --out my-report
    python3 analyze.py data.csv --no-charts
"""

from __future__ import annotations

import argparse
import csv
import os
import re
import statistics
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y-%m-%d %H:%M:%S")

DATE_HINTS = ("date", "day", "month", "created", "order_date", "invoice_date", "timestamp")
VALUE_HINTS = ("revenue", "total", "amount", "sales", "value", "net", "price_total", "grand_total")
GROUP_HINTS = ("product", "item", "service", "category", "plan", "sku", "segment", "channel")
CUSTOMER_HINTS = ("customer", "client", "account", "buyer", "company")

MONEY = "money"
NUMBER = "number"


# --------------------------------------------------------------------------- #
# Data loading
# --------------------------------------------------------------------------- #
def clean_number(raw: str) -> Optional[float]:
    """Parse '1,250.50', 'EGP 3200', '(400)', '1.234,56' and similar into a float."""
    if raw is None:
        return None

    text = str(raw).strip()
    if not text:
        return None

    negative = text.startswith("(") and text.endswith(")")
    text = re.sub(r"[^\d.,\-]", "", text)
    if not text or text in {"-", ".", ","}:
        return None

    # Treat the last separator as the decimal mark when both appear.
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            # 1.234,56 (comma is the decimal mark, dots group thousands)
            text = text.replace(".", "").replace(",", ".")
        else:
            # 1,234.56 (dot is the decimal mark, commas group thousands)
            text = text.replace(",", "")
    elif "," in text and text.count(",") == 1 and len(text.split(",")[-1]) <= 2:
        text = text.replace(",", ".")
    else:
        text = text.replace(",", "")

    try:
        value = float(text)
    except ValueError:
        return None
    return -value if negative else value


def parse_date(raw: str) -> Optional[date]:
    text = (raw or "").strip()
    if not text:
        return None

    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue

    # ISO timestamps such as 2026-03-01T10:22:00Z
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        return None


@dataclass
class Dataset:
    path: str
    rows: List[Dict[str, str]]
    columns: List[str]
    date_col: Optional[str]
    value_col: str
    group_col: Optional[str]
    customer_col: Optional[str]
    quantity_col: Optional[str]


def read_csv(path: str) -> Tuple[List[str], List[Dict[str, str]]]:
    if not os.path.exists(path):
        raise SystemExit(f"error: file not found: {path}")

    with open(path, newline="", encoding="utf-8-sig") as handle:
        sample = handle.read(4096)
        handle.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel
        reader = csv.DictReader(handle, dialect=dialect)
        rows = [row for row in reader if any((value or "").strip() for value in row.values())]
        columns = list(reader.fieldnames or [])

    if not columns:
        raise SystemExit(f"error: {path} has no header row")
    if not rows:
        raise SystemExit(f"error: {path} has a header but no data rows")
    return columns, rows


def numeric_ratio(rows: Sequence[Dict[str, str]], column: str) -> float:
    values = [row.get(column, "") for row in rows[:400]]
    if not values:
        return 0.0
    parsed = sum(1 for value in values if clean_number(value) is not None)
    return parsed / len(values)


def date_ratio(rows: Sequence[Dict[str, str]], column: str) -> float:
    values = [row.get(column, "") for row in rows[:200]]
    if not values:
        return 0.0
    parsed = sum(1 for value in values if parse_date(value) is not None)
    return parsed / len(values)


def pick_column(columns: Sequence[str], hints: Sequence[str], ratio: float, minimum: float) -> Optional[str]:
    """Prefer a hinted column that passes the ratio test, then any that passes."""
    lowered = {column: column.strip().lower() for column in columns}
    for hint in hints:
        for column, name in lowered.items():
            if hint in name and ratio >= minimum:
                return column
    return None


def detect(columns: Sequence[str], rows: Sequence[Dict[str, str]],
           explicit: Optional[str], kind: str) -> Optional[str]:
    if explicit:
        if explicit not in columns:
            raise SystemExit(f"error: column '{explicit}' not found. Available: {', '.join(columns)}")
        return explicit

    if kind == "date":
        hinted = pick_column(columns, DATE_HINTS, 1.0, 0.8)
        if hinted:
            return hinted
        best = max(columns, key=lambda column: date_ratio(rows, column), default=None)
        return best if best and date_ratio(rows, best) >= 0.8 else None

    if kind == "value":
        hinted = pick_column(columns, VALUE_HINTS, 1.0, 0.9)
        if hinted and numeric_ratio(rows, hinted) >= 0.9:
            return hinted
        numeric = [column for column in columns if numeric_ratio(rows, column) >= 0.9]
        if not numeric:
            raise SystemExit("error: no numeric column found. Pass --value-col explicitly.")
        return numeric[-1]

    if kind == "group":
        hinted = pick_column(columns, GROUP_HINTS, 1.0, 0.0)
        if hinted and 1 < len({row.get(hinted, "") for row in rows}) <= 40:
            return hinted
        candidates = [
            column for column in columns
            if numeric_ratio(rows, column) < 0.5 and 1 < len({row.get(column, "") for row in rows}) <= 40
        ]
        return candidates[0] if candidates else None

    if kind == "customer":
        hinted = pick_column(columns, CUSTOMER_HINTS, 1.0, 0.0)
        if hinted:
            return hinted
        return None

    if kind == "quantity":
        for column in columns:
            if column.strip().lower() in {"units", "qty", "quantity", "count"}:
                return column
        return None

    raise ValueError(kind)


def build_dataset(path: str, args: argparse.Namespace) -> Dataset:
    columns, rows = read_csv(path)
    return Dataset(
        path=path,
        rows=rows,
        columns=columns,
        date_col=detect(columns, rows, args.date_col, "date"),
        value_col=detect(columns, rows, args.value_col, "value"),
        group_col=detect(columns, rows, args.group_col, "group"),
        customer_col=detect(columns, rows, args.customer_col, "customer"),
        quantity_col=detect(columns, rows, args.quantity_col, "quantity"),
    )


# --------------------------------------------------------------------------- #
# Analysis
# --------------------------------------------------------------------------- #
@dataclass
class Record:
    when: Optional[date]
    value: float
    group: str
    customer: str
    quantity: Optional[float]


def to_records(dataset: Dataset) -> List[Record]:
    records: List[Record] = []
    for row in dataset.rows:
        value = clean_number(row.get(dataset.value_col, ""))
        if value is None:
            continue
        records.append(
            Record(
                when=parse_date(row.get(dataset.date_col, "")) if dataset.date_col else None,
                value=value,
                group=(row.get(dataset.group_col, "") or "Unknown").strip() or "Unknown",
                customer=(row.get(dataset.customer_col, "") or "").strip() if dataset.customer_col else "",
                quantity=clean_number(row.get(dataset.quantity_col, "")) if dataset.quantity_col else None,
            )
        )

    if not records:
        raise SystemExit(f"error: no usable rows in '{dataset.value_col}'. Check the column mapping.")
    return records


def month_key(day: date) -> str:
    return f"{day.year}-{day.month:02d}"


def monthly_totals(records: Sequence[Record]) -> List[Tuple[str, float, int]]:
    buckets: Dict[str, List[float]] = defaultdict(list)
    for record in records:
        if record.when:
            buckets[month_key(record.when)].append(record.value)
    return [(key, sum(values), len(values)) for key, values in sorted(buckets.items())]


def slope(points: Sequence[float]) -> float:
    """Least-squares slope of values against their index."""
    n = len(points)
    if n < 2:
        return 0.0
    mean_x = (n - 1) / 2
    mean_y = sum(points) / n
    numerator = sum((index - mean_x) * (value - mean_y) for index, value in enumerate(points))
    denominator = sum((index - mean_x) ** 2 for index in range(n))
    return numerator / denominator if denominator else 0.0


def group_totals(records: Sequence[Record]) -> List[Tuple[str, float, int]]:
    totals: Dict[str, List[float]] = defaultdict(list)
    for record in records:
        totals[record.group].append(record.value)
    ranked = [(name, sum(values), len(values)) for name, values in totals.items()]
    return sorted(ranked, key=lambda item: item[1], reverse=True)


def customer_totals(records: Sequence[Record]) -> List[Tuple[str, float, int]]:
    totals: Dict[str, List[float]] = defaultdict(list)
    for record in records:
        if record.customer:
            totals[record.customer].append(record.value)
    ranked = [(name, sum(values), len(values)) for name, values in totals.items()]
    return sorted(ranked, key=lambda item: item[1], reverse=True)


# --------------------------------------------------------------------------- #
# Formatting helpers
# --------------------------------------------------------------------------- #
def money(value: float) -> str:
    return f"{value:,.2f}"


def pct(value: float, digits: int = 1) -> str:
    return f"{value:.{digits}f}%"


def share(part: float, whole: float) -> str:
    return pct(100 * part / whole) if whole else "0.0%"


# --------------------------------------------------------------------------- #
# Charts
# --------------------------------------------------------------------------- #
PALETTE = ["#0f766e", "#2dd4bf", "#0e7490", "#334155", "#94a3b8"]


def make_charts(monthly: Sequence[Tuple[str, float, int]],
                groups: Sequence[Tuple[str, float, int]],
                top: int, out_dir: str) -> List[str]:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("note: matplotlib is not installed, skipping charts (pip install -r requirements.txt)")
        return []

    from matplotlib.ticker import FuncFormatter

    def compact(value, _position=None):
        if abs(value) >= 1_000_000:
            return f"{value / 1_000_000:.1f}M".replace(".0M", "M")
        if abs(value) >= 1_000:
            return f"{value / 1_000:.0f}k"
        return f"{value:,.0f}"

    plt.rcParams.update({
        "figure.dpi": 140,
        "font.size": 11,
        "axes.edgecolor": "#cbd5e1",
        "axes.labelcolor": "#334155",
        "axes.titlesize": 14,
        "axes.titleweight": "bold",
        "text.color": "#0f172a",
        "xtick.color": "#475569",
        "ytick.color": "#475569",
    })

    written: List[str] = []

    if len(monthly) >= 2:
        labels = [key for key, _, _ in monthly]
        values = [total for _, total, _ in monthly]

        positions = list(range(len(values)))

        figure, axis = plt.subplots(figsize=(9, 4.2))
        axis.plot(positions, values, color=PALETTE[0], linewidth=2.2, marker="o", markersize=6,
                  markerfacecolor="#ffffff", markeredgewidth=2)
        axis.fill_between(positions, values, color=PALETTE[1], alpha=0.16)
        axis.set_xticks(positions)
        axis.set_xticklabels(labels, rotation=40, ha="right")
        axis.set_title("Monthly revenue")
        axis.set_ylabel("Revenue")
        axis.yaxis.set_major_formatter(FuncFormatter(compact))
        axis.grid(axis="y", color="#e2e8f0", linewidth=0.8)
        axis.set_axisbelow(True)
        for side in ("top", "right"):
            axis.spines[side].set_visible(False)
        for index, value in enumerate(values):
            axis.annotate(f"{value:,.0f}", (index, value), textcoords="offset points",
                          xytext=(0, 9), ha="center", fontsize=8, color="#334155")
        axis.margins(x=0.02, y=0.18)
        figure.tight_layout()

        path = os.path.join(out_dir, "chart-monthly-trend.png")
        figure.savefig(path, bbox_inches="tight")
        plt.close(figure)
        written.append(os.path.basename(path))

    if groups:
        ranked = list(groups[:top])
        labels = [name for name, _, _ in ranked][::-1]
        values = [total for _, total, _ in ranked][::-1]

        figure, axis = plt.subplots(figsize=(9, 0.45 * len(labels) + 2.2))
        bars = axis.barh(labels, values, color=PALETTE[0], height=0.62)
        for bar, value in zip(bars, values):
            axis.text(bar.get_width(), bar.get_y() + bar.get_height() / 2, f"  {value:,.0f}",
                      va="center", fontsize=9, color="#334155")
        axis.set_title(f"Top {len(labels)} by revenue")
        axis.set_xlabel("Revenue")
        axis.xaxis.set_major_formatter(FuncFormatter(compact))
        axis.grid(axis="x", color="#e2e8f0", linewidth=0.8)
        axis.set_axisbelow(True)
        for side in ("top", "right"):
            axis.spines[side].set_visible(False)
        axis.margins(x=0.14)
        figure.tight_layout()

        path = os.path.join(out_dir, "chart-top-groups.png")
        figure.savefig(path, bbox_inches="tight")
        plt.close(figure)
        written.append(os.path.basename(path))

    return written


# --------------------------------------------------------------------------- #
# Report
# --------------------------------------------------------------------------- #
def build_insights(records: Sequence[Record], monthly: Sequence[Tuple[str, float, int]],
                   groups: Sequence[Tuple[str, float, int]],
                   customers: Sequence[Tuple[str, float, int]],
                   top: int) -> List[str]:
    insights: List[str] = []
    total = sum(record.value for record in records)

    if len(monthly) >= 2:
        first_key, first_total, _ = monthly[0]
        last_key, last_total, _ = monthly[-1]
        change = (last_total - first_total) / first_total * 100 if first_total else 0.0
        best = max(monthly, key=lambda item: item[1])
        worst = min(monthly, key=lambda item: item[1])
        direction = "up" if change > 2 else "down" if change < -2 else "flat"
        insights.append(
            f"Revenue trend is {direction}: {first_key} closed at {money(first_total)} and {last_key} at "
            f"{money(last_total)} ({change:+.1f}%)."
        )
        insights.append(
            f"Strongest month is {best[0]} with {money(best[1])}; weakest is {worst[0]} with {money(worst[1])}."
        )
        if len(monthly) >= 3:
            trend = slope([item[1] for item in monthly])
            insights.append(
                f"Average month-over-month movement is {money(trend)} per month, "
                f"which is {'growing' if trend > 0 else 'shrinking'} over {len(monthly)} months."
            )

    if groups:
        best_group, best_total, _ = groups[0]
        worst_group, worst_total, _ = groups[-1]
        insights.append(
            f"Top performer is '{best_group}' with {money(best_total)} "
            f"({share(best_total, total)} of revenue); weakest is '{worst_group}' with {money(worst_total)}."
        )
        top_slice = sum(item[1] for item in groups[:top])
        insights.append(
            f"The top {min(top, len(groups))} of {len(groups)} groups generate {share(top_slice, total)} "
            f"of total revenue."
        )

    if customers:
        repeat = [item for item in customers if item[2] > 1]
        repeat_share = 100 * len(repeat) / len(customers)
        top_customers = sum(item[1] for item in customers[: max(1, len(customers) // 10)])
        insights.append(
            f"{len(customers)} customers, {pct(repeat_share)} of them repeat buyers; "
            f"the top 10% of customers account for {share(top_customers, total)} of revenue."
        )

    values = [record.value for record in records]
    insights.append(
        f"Average transaction is {money(statistics.mean(values))} with a median of "
        f"{money(statistics.median(values))}; the largest single transaction is {money(max(values))}."
    )
    return insights


def write_report(dataset: Dataset, records: Sequence[Record], monthly: Sequence[Tuple[str, float, int]],
                 groups: Sequence[Tuple[str, float, int]], customers: Sequence[Tuple[str, float, int]],
                 charts: Sequence[str], top: int, out_dir: str) -> str:
    total = sum(record.value for record in records)
    values = [record.value for record in records]
    dates = sorted(record.when for record in records if record.when)
    insights = build_insights(records, monthly, groups, customers, top)

    lines: List[str] = []
    lines.append("# Business Insights Report")
    lines.append("")
    span = f"{dates[0].isoformat()} → {dates[-1].isoformat()}" if dates else "no date column"
    lines.append(
        f"_Source: `{os.path.basename(dataset.path)}` · {len(records)} transactions · {span} · "
        f"value column `{dataset.value_col}`_"
    )
    lines.append("")

    lines.append("## 1. Overview")
    lines.append("")
    lines.append("| Metric | Value |")
    lines.append("| --- | --- |")
    lines.append(f"| Transactions | {len(records):,} |")
    lines.append(f"| Total revenue | {money(total)} |")
    lines.append(f"| Average transaction | {money(statistics.mean(values))} |")
    lines.append(f"| Median transaction | {money(statistics.median(values))} |")
    lines.append(f"| Largest transaction | {money(max(values))} |")
    lines.append(f"| Smallest transaction | {money(min(values))} |")
    if len(values) > 1:
        lines.append(f"| Standard deviation | {money(statistics.pstdev(values))} |")
    if dataset.group_col:
        lines.append(f"| Groups in `{dataset.group_col}` | {len(groups)} |")
    if dataset.customer_col:
        lines.append(f"| Customers in `{dataset.customer_col}` | {len(customers)} |")
    lines.append("")

    if monthly:
        lines.append("## 2. Monthly trend")
        lines.append("")
        if "chart-monthly-trend.png" in charts:
            lines.append("![Monthly revenue](chart-monthly-trend.png)")
            lines.append("")
        lines.append("| Month | Revenue | Orders | Average order | Change |")
        lines.append("| --- | ---: | ---: | ---: | ---: |")
        previous: Optional[float] = None
        for key, month_total, orders in monthly:
            change = "—" if previous in (None, 0) else f"{(month_total - previous) / previous * 100:+.1f}%"
            lines.append(
                f"| {key} | {money(month_total)} | {orders} | {money(month_total / orders)} | {change} |"
            )
            previous = month_total
        lines.append("")

    if groups:
        lines.append(f"## 3. Top {min(top, len(groups))} by revenue")
        lines.append("")
        if "chart-top-groups.png" in charts:
            lines.append("![Top groups by revenue](chart-top-groups.png)")
            lines.append("")
        lines.append(f"| # | {dataset.group_col} | Revenue | Share | Orders |")
        lines.append("| ---: | --- | ---: | ---: | ---: |")
        for rank, (name, group_total, orders) in enumerate(groups[:top], start=1):
            lines.append(f"| {rank} | {name} | {money(group_total)} | {share(group_total, total)} | {orders} |")
        lines.append("")

        if len(groups) > top:
            lines.append("### Weakest performers")
            lines.append("")
            lines.append(f"| # | {dataset.group_col} | Revenue | Share | Orders |")
            lines.append("| ---: | --- | ---: | ---: | ---: |")
            for rank, (name, group_total, orders) in enumerate(groups[-min(top, len(groups) - top):], start=1):
                lines.append(f"| {rank} | {name} | {money(group_total)} | {share(group_total, total)} | {orders} |")
            lines.append("")

    if customers:
        lines.append("## 4. Customers")
        lines.append("")
        lines.append(f"| # | {dataset.customer_col} | Revenue | Share | Orders |")
        lines.append("| ---: | --- | ---: | ---: | ---: |")
        for rank, (name, customer_total, orders) in enumerate(customers[:top], start=1):
            lines.append(f"| {rank} | {name} | {money(customer_total)} | {share(customer_total, total)} | {orders} |")
        lines.append("")

    lines.append("## 5. What the numbers say")
    lines.append("")
    for insight in insights:
        lines.append(f"- {insight}")
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("Generated by data-insights-toolkit — MIT licensed.")
    lines.append("")

    path = os.path.join(out_dir, "report.md")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines))
    return path


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #
def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Analyse a CSV of transactions and write a Markdown report with charts.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "examples:\n"
            "  python3 analyze.py sales_sample.csv\n"
            "  python3 analyze.py orders.csv --top 8 --out reports/\n"
            "  python3 analyze.py data.csv --value-col amount --date-col created_at\n"
        ),
    )
    parser.add_argument("csv_path", help="path to the CSV file")
    parser.add_argument("--out", default="report", help="output folder (default: report)")
    parser.add_argument("--top", type=int, default=5, help="how many top/bottom rows to report (default: 5)")
    parser.add_argument("--date-col", help="column holding the date")
    parser.add_argument("--value-col", help="column holding the amount to analyse")
    parser.add_argument("--group-col", help="column to rank (product, category, plan, ...)")
    parser.add_argument("--customer-col", help="column holding the customer name")
    parser.add_argument("--quantity-col", help="column holding quantity, if you have one")
    parser.add_argument("--no-charts", action="store_true", help="skip PNG charts")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    if args.top < 1:
        raise SystemExit("error: --top must be at least 1")

    dataset = build_dataset(args.csv_path, args)
    records = to_records(dataset)
    monthly = monthly_totals(records)
    groups = group_totals(records)
    customers = customer_totals(records)

    os.makedirs(args.out, exist_ok=True)
    charts = [] if args.no_charts else make_charts(monthly, groups, args.top, args.out)
    report_path = write_report(dataset, records, monthly, groups, customers, charts, args.top, args.out)

    total = sum(record.value for record in records)
    values = [record.value for record in records]
    print("")
    print(f"  file        {os.path.basename(dataset.path)}")
    print(f"  columns     date={dataset.date_col or '-'}  value={dataset.value_col}  "
          f"group={dataset.group_col or '-'}  customer={dataset.customer_col or '-'}")
    print(f"  rows        {len(records):,}")
    print(f"  total       {money(total)}")
    print(f"  average     {money(statistics.mean(values))}")
    if groups:
        print(f"  top group   {groups[0][0]} ({money(groups[0][1])}, {share(groups[0][1], total)})")
    if monthly:
        print(f"  months      {len(monthly)} ({monthly[0][0]} → {monthly[-1][0]})")
    print("")
    print(f"  report      {report_path}")
    for chart in charts:
        print(f"  chart       {os.path.join(args.out, chart)}")
    print("")
    return 0


if __name__ == "__main__":
    sys.exit(main())
