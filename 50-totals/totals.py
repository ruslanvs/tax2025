#!/usr/bin/env python3
"""Stage 50: the numbers for TurboTax, aggregated from the classified transactions.

Reads ../40-classification/classified-transactions.csv and manual-classes.csv, plus
../10-sources/shared/manual-donations.csv (donations with a receipt but no bank line).

Conventions:
- Amounts are shown as money spent: an expense of -45.00 counts as 45.00, a refund as
  -45.00, so totals net refunds out. `total` is the whole transaction; `ruslan` and
  `elisa` are each person's business share (amount x share summed exactly over the
  group, rounded to the cent once). The remainder of `total` is personal and is
  not reported.
- Only rows whose class kind is `business` feed the business files, `ded-donations`
  the donations file, `ded-medical-*` the medical file. Unreviewed and `unclear` rows
  feed nothing; while any exist the run says the totals are PROVISIONAL.
- Groups sort by class order in manual-classes.csv where the group has a class, then by
  total descending.
- Transfers between our own accounts (`excl-transfer`) should net to zero once every
  account is in the data; the run prints the net per transfer counterparty as a check.

Writes, next to this script:
- business-by-person.csv         one row: ruslan, elisa
- business-by-category.csv       category, count, total, ruslan, elisa
- business-by-subcategory.csv    category, subcategory, class, form, count, total, ruslan, elisa
- business-by-counterparty.csv   category, subcategory, class, counterparty, count, total, ruslan, elisa
- donations-by-counterparty.csv  counterparty, count, total, with_receipt (rows that name a
                                 receipt), manual (rows from manual-donations.csv)
- medical-by-counterparty.csv    category, subcategory, class, counterparty, count, total
                                 (a first cut; what medical needs is not decided yet)
- transfers-net.csv              counterparty, count, net (money out minus money in) for
                                 excl-transfer rows; non-zero nets are listed in the log

Usage: python3 50-totals/totals.py
"""

import csv
import re
import sys
from datetime import date
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

STAGE_DIR = Path(__file__).resolve().parent
ROOT = STAGE_DIR.parent
CLASSIFIED_FILE = ROOT / "40-classification" / "classified-transactions.csv"
CLASSES_FILE = ROOT / "40-classification" / "manual-classes.csv"
MANUAL_DONATIONS_FILE = ROOT / "10-sources" / "shared" / "manual-donations.csv"

OUTPUTS = {
    "business-by-person": ["ruslan", "elisa"],
    "business-by-category": ["category", "count", "total", "ruslan", "elisa"],
    "business-by-subcategory": ["category", "subcategory", "class", "form", "count", "total", "ruslan", "elisa"],
    "business-by-counterparty": ["category", "subcategory", "class", "counterparty", "count", "total", "ruslan", "elisa"],
    "donations-by-counterparty": ["counterparty", "count", "total", "with_receipt", "manual"],
    "medical-by-counterparty": ["category", "subcategory", "class", "counterparty", "count", "total"],
    "transfers-net": ["counterparty", "count", "net"],
}
CLASSIFIED_COLUMNS = ["counterparty", "class", "description", "amount", "date", "account", "owner", "direction",
                      "ruslan_share", "elisa_share", "class_rule", "tx_id", "receipt"]
SOURCES_DIR = ROOT / "10-sources"
TAX_YEAR = 2025
MONEY = re.compile(r"\d+\.\d\d")                       # positive whole cents
SIGNED_MONEY = re.compile(r"-?\d+\.\d\d")
SHARE = re.compile(r"0(\.\d+)?|1(\.0+)?")                # 0..1, as stage 40 writes it
MANUAL_DONATION_COLUMNS = ["date", "charity", "amount", "evidence", "note"]
CENT = Decimal("0.01")


class StageError(Exception):
    pass


def read_csv(path, columns=None):
    if not path.exists():
        raise StageError(f"missing {path.relative_to(ROOT)}")
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if columns and reader.fieldnames != columns:
            raise StageError(f"{path.name}: columns must be {columns}, got {reader.fieldnames}")
        return list(reader)


def money(text, where):
    if not SIGNED_MONEY.fullmatch(text):
        raise StageError(f"{where}: amount {text!r} must be whole cents like 12.34")
    return Decimal(text)


def share(row, person):
    text = row[f"{person}_share"]
    if not text:
        return Decimal(0)
    if not SHARE.fullmatch(text):
        raise StageError(f"{row['tx_id']}: {person}_share {text!r} must be a number from 0 to 1")
    return -money(row["amount"], row["tx_id"]) * Decimal(text)


def write(name, rows):
    path = STAGE_DIR / f"{name}.csv"
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=OUTPUTS[name])
        writer.writeheader()
        for row in rows:
            writer.writerow({k: (f"{v.quantize(CENT, ROUND_HALF_UP):.2f}" if isinstance(v, Decimal) else v)
                             for k, v in row.items()})
    return path


def aggregate(rows, key_fields, sums, classes):
    """Group rows by key_fields; `sums` maps output column -> function(row) -> number.

    Groups sort by class order (when grouped by class), then by the FIRST sum column
    descending, so callers put the headline amount first.
    """
    groups = {}
    for row in rows:
        key = tuple(row[f] for f in key_fields)
        g = groups.setdefault(key, {**{f: row[f] for f in key_fields}, "count": 0, **{c: 0 for c in sums}})
        g["count"] += 1
        for column, fn in sums.items():
            g[column] += fn(row)
    value = next(iter(sums))
    order = lambda g: (classes[g["class"]]["_order"] if "class" in g else 0, -g[value], *(g[f] for f in key_fields))
    return sorted(groups.values(), key=order)


def main():
    classes = {}
    for row in read_csv(CLASSES_FILE):
        row["_order"] = len(classes)
        classes[row["class"]] = row
    rows = read_csv(CLASSIFIED_FILE, CLASSIFIED_COLUMNS)
    if not rows:
        raise StageError(f"{CLASSIFIED_FILE.name} has no rows")
    unknown = sorted({r["class"] for r in rows if r["class"] and r["class"] not in classes})
    if unknown:
        raise StageError(f"classes not in {CLASSES_FILE.name}: {unknown}")
    for row in rows:
        if row["class"]:
            row["category"] = classes[row["class"]]["category"]
            row["subcategory"] = classes[row["class"]]["subcategory"]
            row["form"] = classes[row["class"]]["form"]
    spent = lambda r: -money(r["amount"], r["tx_id"])

    business = [r for r in rows if r["class"] and classes[r["class"]]["kind"] == "business"]
    sums = {"total": spent, "ruslan": lambda r: share(r, "ruslan"), "elisa": lambda r: share(r, "elisa")}
    written = [
        write("business-by-person", [{k: g[k] for k in ("ruslan", "elisa")} for g in aggregate(business, [], sums, classes)]),
        write("business-by-category", aggregate(business, ["category"], sums, classes)),
        write("business-by-subcategory", aggregate(business, ["category", "subcategory", "class", "form"], sums, classes)),
        write("business-by-counterparty", aggregate(business, ["category", "subcategory", "class", "counterparty"], sums, classes)),
    ]

    donations = [r for r in rows if r["class"] == "ded-donations"]
    for row in donations:
        row["manual"] = 0
    banked = {(r["counterparty"], r["date"], r["amount"]) for r in donations}
    for line, row in enumerate(read_csv(MANUAL_DONATIONS_FILE, MANUAL_DONATION_COLUMNS), 2):
        where = f"{MANUAL_DONATIONS_FILE.name} line {line}"
        if not row["charity"]:
            raise StageError(f"{where}: charity is required")
        if not row["evidence"] or not (SOURCES_DIR / row["evidence"]).is_file():
            raise StageError(f"{where}: evidence must name the receipt file under 10-sources, got {row['evidence']!r}")
        try:
            if date.fromisoformat(row["date"]).year != TAX_YEAR:
                raise ValueError
        except ValueError:
            raise StageError(f"{where}: date {row['date']!r} must be a YYYY-MM-DD date in {TAX_YEAR}")
        if not MONEY.fullmatch(row["amount"]):
            raise StageError(f"{where}: amount {row['amount']!r} must be positive whole cents like 50.00")
        if (row["charity"], row["date"], "-" + row["amount"]) in banked:
            raise StageError(f"{where}: a bank line already has this donation (same charity, date and amount)")
        donations.append({"counterparty": row["charity"], "amount": "-" + row["amount"],
                          "receipt": row["evidence"], "tx_id": where, "manual": 1})
    donation_sums = {"total": spent, "with_receipt": lambda r: 1 if r["receipt"] else 0, "manual": lambda r: r["manual"]}
    written.append(write("donations-by-counterparty", aggregate(donations, ["counterparty"], donation_sums, classes)))

    medical = [r for r in rows if r["class"].startswith("ded-medical")]
    written.append(write("medical-by-counterparty", aggregate(medical, ["category", "subcategory", "class", "counterparty"], {"total": spent}, classes)))

    transfers = aggregate([r for r in rows if r["class"] == "excl-transfer"], ["counterparty"], {"net": spent}, classes)
    written.append(write("transfers-net", transfers))

    sum_of = lambda rs, fn: sum((fn(r) for r in rs), Decimal(0))
    ruslan, elisa = sum_of(business, lambda r: share(r, "ruslan")), sum_of(business, lambda r: share(r, "elisa"))
    print(f"Business: {len(business)} rows, spent {sum_of(business, spent):,.2f}; "
          f"Ruslan {ruslan:,.2f}, Elisa {elisa:,.2f}, the rest is personal")
    print(f"Donations: {len(donations)} rows, {sum_of(donations, spent):,.2f}; Medical: {len(medical)} rows, {sum_of(medical, spent):,.2f}")
    net = sum_of(transfers, lambda g: g["net"])
    if net:
        print(f"WARNING transfers net to {net:+,.2f} instead of 0 (an account outside the data?): "
              + "; ".join(f"{g['counterparty']} {g['net']:+,.2f}" for g in transfers if g["net"]))
    print("Wrote " + ", ".join(str(p.relative_to(ROOT)) for p in written))
    pending = sum(1 for r in rows if not r["class"] or r["class"] == "unclear")
    if pending:
        print(f"PROVISIONAL: {pending} rows are unreviewed or unclear and feed nothing; finish stage 40 first")
    else:
        print("FINAL: every row has a class (TODO notes and warnings are stage 40's verdict, check it too)")


if __name__ == "__main__":
    try:
        main()
    except StageError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)
