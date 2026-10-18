#!/usr/bin/env python3
"""Stage 60: the stage 50 figures in the shape TurboTax's screens take them.

Reads ../50-totals/business-by-subcategory.csv, business-by-person.csv, mileage-by-person.csv
and totals.log (its verdict), and ../40-classification/manual-classes.csv (which classes are
Form 8829). Nothing here classifies or computes: stage 50 has done that; this stage only arranges
the expenses the way TurboTax takes them and checks they add up. Business income stays in
business-income-by-counterparty.csv and the home office areas in
../10-sources/shared/manual-home-office.csv.

Writes, next to this script:
- expenses-ruslan.csv / expenses-elisa.csv
                        category, description, amount, form: the person's business expenses as
                        a summary for TurboTax's "Add your expenses as-is" upload, one row per
                        class with an amount for that person; meals at the full amount (TurboTax
                        applies the 50% limit). Not lines, because TurboTax takes them in their
                        own sections: the home office classes (home-expenses.csv) and mileage
                        (mileage-by-person.csv). Upload plus the person's home office amounts equals
                        business-by-person.csv within rounding (each line is rounded on its own).
- home-expenses.csv     field, amount: the whole home's expenses for TurboTax's "Enter expenses
                        for your entire home" screen, its six fields in its order; TurboTax
                        applies each office's share from the areas in manual-home-office.csv.
- mileage-by-person.csv a copy of stage 50's file: business, commuting, other and total miles
                        per person, the vehicle figures of Schedule C Part IV.
- turbotax.log          what the run printed, ending with stage 50's verdict.

Usage: python3 60-turbotax/turbotax.py
"""

import csv
import re
import shutil
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

STAGE_DIR = Path(__file__).resolve().parent
ROOT = STAGE_DIR.parent
TOTALS = ROOT / "50-totals"
CLASSES_FILE = ROOT / "40-classification" / "manual-classes.csv"   # the class list, for the Form 8829 classes
LOG_FILE = STAGE_DIR / "turbotax.log"
PEOPLE = ("ruslan", "elisa")
CENT = Decimal("0.01")
HOME_OFFICE_FORM = "Form 8829"                         # the form of the home office classes in stage 40/50
MILEAGE_CLASS = "biz-vehicle-mileage"                   # miles are entered as miles, never as an expense line
HOME_FIELDS = [("Rent", "biz-home-rent"), ("Casualty losses", None), ("Insurance", "biz-home-insurance"),
               ("Repairs and maintenance", None), ("Utilities", "biz-home-utilities"), ("Other expenses", "biz-home-other")]
OUTPUTS = {
    "expenses-ruslan": ["category", "description", "amount", "form"],
    "expenses-elisa": ["category", "description", "amount", "form"],
    "home-expenses": ["field", "amount"],
}
INPUT_COLUMNS = {
    "business-by-subcategory.csv": ["category", "subcategory", "class", "form", "count", "total", "ruslan", "elisa"],
    "business-by-person.csv": ["ruslan", "elisa"],
    "manual-classes.csv": ["class", "kind", "category", "subcategory", "form", "receipt_from", "note"],
    "mileage-by-person.csv": ["person", "business_miles", "commuting_miles", "other_miles", "total_miles"],
}


class StageError(Exception):
    pass


lines = []


def log(text=""):
    print(text)
    lines.append(text)


def read(path):
    if not path.exists():
        raise StageError(f"missing {path.relative_to(ROOT)}")
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != INPUT_COLUMNS[path.name]:
            raise StageError(f"{path.name}: columns must be {INPUT_COLUMNS[path.name]}, got {reader.fieldnames}")
        rows = list(reader)
    if any(None in row for row in rows):
        raise StageError(f"{path.name}: a row has more fields than columns")
    return rows


def money(text, where):
    if not re.fullmatch(r"-?\d+\.\d\d", text or ""):
        raise StageError(f"{where}: {text!r} is not an amount like 12.34")
    return Decimal(text)


def write(name, rows):
    path = STAGE_DIR / f"{name}.csv"
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=OUTPUTS[name], lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: (f"{v:.2f}" if isinstance(v, Decimal) else v) for k, v in row.items()})
    return path


def stage50_verdict():
    """Stage 50's last verdict; its reports are trusted only after a run that did not fail."""
    verdict = [l for l in (TOTALS / "totals.log").read_text(encoding="utf-8").splitlines()
               if l.startswith(("PROVISIONAL", "FINAL", "ERROR"))]
    if not verdict:
        raise StageError("50-totals/totals.log has no PROVISIONAL / FINAL / ERROR line; run stage 50 first")
    if verdict[-1].startswith("ERROR"):
        raise StageError(f"stage 50's last run failed, its reports may be stale: {verdict[-1]}")
    return verdict[-1]


def main():
    verdict = stage50_verdict()                        # before anything is written
    by_class = read(TOTALS / "business-by-subcategory.csv")
    by_person = read(TOTALS / "business-by-person.csv")
    if len(by_person) != 1:
        raise StageError(f"business-by-person.csv: expected one row, got {len(by_person)}")
    for g in by_class:
        for c in ("total", *PEOPLE):
            g[c] = money(g[c], f"business-by-subcategory.csv {g['class']} {c}")

    # Home office classes: the ones mapped to a TurboTax field, and exactly the classes that carry Form 8829.
    home_classes = {cls for _, cls in HOME_FIELDS if cls}
    form_8829 = {c["class"] for c in read(CLASSES_FILE) if c["form"].startswith(HOME_OFFICE_FORM)}   # every class, rows or not
    if not form_8829 <= home_classes:
        raise StageError(f"Form 8829 classes without a TurboTax home office field: {sorted(form_8829 - home_classes)}")
    if home_classes - form_8829:
        raise StageError(f"classes mapped to a home office field do not carry Form 8829: {sorted(home_classes - form_8829)}")

    mileage_lines = [g["class"] for g in by_class if g["class"] == MILEAGE_CLASS and (g["ruslan"] or g["elisa"])]
    if mileage_lines:
        raise StageError(f"a transaction is classed {MILEAGE_CLASS}: miles go in as miles (mileage-by-person.csv), not as an expense")
    written = []
    for person in PEOPLE:
        upload = [g for g in by_class if g["class"] not in home_classes | {MILEAGE_CLASS} and g[person]]
        negative = [g["class"] for g in upload if g[person] < 0]
        if negative:
            raise StageError(f"{person}: net refunds in {negative} would be negative expense lines in the upload")
        written.append(write(f"expenses-{person}", [{"category": g["category"], "description": g["subcategory"],
                                                     "amount": g[person], "form": g["form"]} for g in upload]))
        uploaded = sum((g[person] for g in upload), Decimal(0))
        home_rows = [g for g in by_class if g["class"] in home_classes]
        home_part = sum((g[person] for g in home_rows), Decimal(0))
        business_total = money(by_person[0][person], f"business-by-person.csv {person}")
        if abs(uploaded + home_part - business_total) > CENT / 2 * (len(upload) + len(home_rows) + 1):
            raise StageError(f"{person}: upload {uploaded} + home office {home_part} is more than rounding away from "
                             f"the business total {business_total}")
        log(f"{person}: upload {uploaded:,.2f} + home office {home_part:,.2f} = {uploaded + home_part:,.2f} "
            f"(business total {business_total:,.2f})")

    home = {g["class"]: g["total"] for g in by_class if g["class"] in home_classes}
    written.append(write("home-expenses", [{"field": f, "amount": home.get(cls, Decimal(0)) if cls else Decimal(0)}
                                           for f, cls in HOME_FIELDS]))
    # the vehicle section's figures, copied as stage 50 computed and checked them, so every file for TurboTax is here
    read(TOTALS / "mileage-by-person.csv")                 # its columns are checked, then the file is copied as is
    copy = STAGE_DIR / "mileage-by-person.csv"
    shutil.copyfile(TOTALS / "mileage-by-person.csv", copy)
    written.append(copy)
    log("Wrote " + ", ".join(str(p.relative_to(ROOT)) for p in written))
    log(f"Stage 50 verdict, which these files inherit: {verdict}")


if __name__ == "__main__":
    try:
        main()
    except StageError as error:
        log(f"ERROR: {error}")
        LOG_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)
    LOG_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
