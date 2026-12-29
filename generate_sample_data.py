#!/usr/bin/env python3
"""Create `sales_sample.csv`, the demo dataset shipped with this toolkit.

The data is synthetic but shaped like a real B2B reseller: twelve products across
four categories, twenty-eight customers, four regions, a slow upward trend with a
seasonal dip and a strong fourth quarter.

    python3 generate_sample_data.py            # writes sales_sample.csv
    python3 generate_sample_data.py --rows 500 --out big.csv
"""

from __future__ import annotations

import argparse
import csv
import random
from datetime import date

PRODUCTS = [
    # name, category, unit price
    ("Analytics Pro licence", "Software", 4800.0),
    ("CRM Suite licence", "Software", 6200.0),
    ("Invoice Cloud licence", "Software", 2900.0),
    ("POS Terminal", "Hardware", 3400.0),
    ("Barcode Scanner", "Hardware", 950.0),
    ("Thermal Printer", "Hardware", 1750.0),
    ("Onboarding package", "Services", 5200.0),
    ("Security audit", "Services", 9800.0),
    ("Training workshop", "Services", 3100.0),
    ("Priority support plan", "Support", 2400.0),
    ("Data migration", "Support", 4200.0),
    ("Custom integration", "Support", 7500.0),
]

PRODUCT_WEIGHT = {
    "Analytics Pro licence": 1.4,
    "CRM Suite licence": 1.2,
    "Invoice Cloud licence": 0.9,
    "POS Terminal": 1.1,
    "Barcode Scanner": 0.7,
    "Thermal Printer": 0.6,
    "Onboarding package": 0.9,
    "Security audit": 0.8,
    "Training workshop": 0.7,
    "Priority support plan": 1.0,
    "Data migration": 0.6,
    "Custom integration": 0.7,
}

CUSTOMERS = [
    "Nile Retail Group", "Delta Foods", "Cairo Logistics", "Pyramids Pharma",
    "Alexandria Textiles", "Sahara Motors", "Noor Furniture", "Blue Nile Bank",
    "Modern Schools", "Giza Clinics", "Red Sea Hotels", "Atlas Engineering",
    "Sunrise Bakeries", "Palm Real Estate", "Tarek & Partners", "Oasis Telecom",
    "Cedar Marketing", "Nubia Crafts", "Smart Warehouses", "Green Valley Farms",
    "City Print House", "Horizon Travel", "Meridian Labs", "Sphinx Security",
    "Zamalek Studio", "East Port Trading", "Silverline Media", "Mansoura Dairy",
]

REGIONS = ["Cairo", "Giza", "Alexandria", "Delta"]

# Seasonal multiplier by month: quiet summer, strong Q4.
SEASON = [0.92, 0.95, 1.08, 1.02, 0.88, 0.84, 0.80, 0.86, 1.02, 1.12, 1.18, 1.28]


def build_rows(count: int, seed: int) -> list:
    rng = random.Random(seed)
    rows = []

    product_names = [product[0] for product in PRODUCTS]
    weights = [PRODUCT_WEIGHT[name] for name in product_names]

    for index in range(count):
        # Spread orders across the year with a slight bias to later months.
        month_index = rng.choices(range(12), weights=[1.0 + 0.06 * month for month in range(12)])[0]
        day = rng.randint(1, 28)
        order_date = date(2026, month_index + 1, day)

        product, category, price = rng.choices(PRODUCTS, weights=weights)[0]
        growth = 1.0 + 0.035 * month_index
        units = max(1, int(round(rng.gauss(3.2 * growth, 1.6))))
        if product.startswith(("Analytics", "CRM", "Invoice")):
            units = max(1, min(units, 12))
        unit_price = round(price * rng.uniform(0.95, 1.05), 2)
        revenue = round(units * unit_price * SEASON[month_index], 2)

        rows.append({
            "order_date": order_date.isoformat(),
            "order_id": f"SO-2026{index + 1:04d}",
            "customer": rng.choices(CUSTOMERS, weights=[1.0 + 0.4 * (i % 5) for i in range(len(CUSTOMERS))])[0],
            "product": product,
            "category": category,
            "region": rng.choices(REGIONS, weights=[3.2, 2.4, 1.6, 1.3])[0],
            "units": units,
            "unit_price": unit_price,
            "revenue": revenue,
        })

    rows.sort(key=lambda row: (row["order_date"], row["order_id"]))
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate the demo sales dataset.")
    parser.add_argument("--rows", type=int, default=260, help="number of orders (default: 260)")
    parser.add_argument("--out", default="sales_sample.csv", help="output file (default: sales_sample.csv)")
    parser.add_argument("--seed", type=int, default=11, help="random seed, keeps the file reproducible")
    args = parser.parse_args()

    rows = build_rows(args.rows, args.seed)
    fields = ["order_date", "order_id", "customer", "product", "category", "region", "units", "unit_price", "revenue"]

    with open(args.out, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    total = sum(float(row["revenue"]) for row in rows)
    print(f"wrote {args.out}: {len(rows)} orders, total revenue {total:,.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
