#!/usr/bin/env python3
"""One-time fill of gaps in downloaded bank exports, from PDF statements.

Some banks only export the last N months, and some accounts have no export at
all. This tool reads the PDF statements under
10-sources/<owner>/accounts/<account>/statements/, extracts the transactions,
and writes ONLY the tax-year rows the account's downloaded export in csv/ does
not cover to 10-sources/<owner>/accounts/<account>/csv-from-statements/
<account>__from-statements__<first-date>_<last-date>.csv.
Downloaded exports always win; where statements and export overlap, the overlap
is compared by date and amount and reported, but never written.

The output is a source like any other: run once, review, commit, and do not
regenerate unless the statements or the export change. A fill file with the
same name is overwritten; one with a different name stops the run.

Validation of the overlap between fills and exports is intentionally simple
(date range plus a date+amount comparison that only prints a warning). Edge
cases such as weekend-shifted loan payments near the boundary are checked by
an agentic cross-check of the printed comparison, not by more code.

Supported statement layouts (chosen from the account folder name):
- citi-checking / citi-savings : Citibank combined deposit statement
- citi-loan                    : Citi Personal Loan statement
- bofa-cred-card               : Bank of America credit card statement

Every statement is checked against its own printed totals (and running
balances where printed); any mismatch stops the run. Requires `pdftotext`
(poppler).

Usage: python3 10-sources/tools/extract_statement_transactions.py [account-folder ...]
       (no arguments = every account folder with a supported layout)
"""

import csv
import re
from collections import Counter
import shutil
import subprocess
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

TAX_YEAR = 2025  # only this year's gap is filled

SOURCES_DIR = Path(__file__).resolve().parent.parent
ROOT = SOURCES_DIR.parent

OUTPUT_COLUMNS = ["date", "post_date", "description", "amount", "category", "balance", "statement", "statement_line"]

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}

AMOUNT_TOKEN = re.compile(r"(?<!\S)-?\$?[\d,]*\d\.\d\d(?!\S)")


class ExtractError(Exception):
    pass


def money(text):
    return Decimal(re.sub(r"[$,\s]", "", text)).quantize(Decimal("0.01"))


def pdf_text(path):
    if not shutil.which("pdftotext"):
        raise ExtractError("pdftotext not found; install poppler (brew install poppler)")
    result = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True)
    if result.returncode != 0:
        raise ExtractError(f"{path.name}: pdftotext failed: {result.stderr.strip()}")
    return result.stdout


EARLIEST_TRANSACTION_BEFORE_PERIOD = timedelta(days=90)


def month_day_to_date(month, day, period_start, period_end, where, allow_before=False):
    """Resolve MM/DD to a full date inside the statement period.

    allow_before=True accepts dates up to 90 days before the period start (a card
    purchase can predate the cycle it posts in); anything else still fails.
    """
    lower = period_start - EARLIEST_TRANSACTION_BEFORE_PERIOD if allow_before else period_start
    for year in (period_end.year, period_end.year - 1):
        try:
            candidate = date(year, month, day)
        except ValueError:
            continue
        if lower <= candidate <= period_end:
            return candidate.isoformat()
    raise ExtractError(f"{where}: date {month:02d}/{day:02d} falls outside statement period {period_start}..{period_end}")


def collapse(text):
    return " ".join(text.split())


# --------------------------------------------------------------------------
# Citibank deposit statement (checking + savings sections in one PDF)
# --------------------------------------------------------------------------

PURCHASE_PREFIXES = ("Debit Card Purchase", "Debit Card Return", "Mobile Purchase Sign Based", "Mobile Purchase Returns",
                     "Debit PIN Purchase", "Cash Withdrawal")
PAGE_NOISE = ("Statement Period", "CHECKING ACTIVITY", "SAVINGS ACTIVITY", "/R1/", "Account 9796")


def parse_citi_bank(text, last4, statement_name):
    period = re.search(r"([A-Z][a-z]{2}) (\d{1,2}) - ([A-Z][a-z]{2}) (\d{1,2}), (\d{4})", text)
    if not period:
        raise ExtractError(f"{statement_name}: statement period not found")
    m1, d1, m2, d2, year = period.groups()
    end = date(int(year), MONTHS[m2.lower()], int(d2))
    start_year = int(year) if MONTHS[m1.lower()] <= MONTHS[m2.lower()] else int(year) - 1
    start = date(start_year, MONTHS[m1.lower()], int(d1))

    lines = text.split("\n")
    begin_re = re.compile(r"^\s*(\d{10})\s+Beginning Balance:\s+\$?(-?[\d,]+\.\d\d)")
    section_start = None
    for i, line in enumerate(lines):
        m = begin_re.match(line)
        if m and m.group(1).endswith(last4):
            section_start = i
            beginning = money(m.group(2))
            break
    if section_start is None:
        raise ExtractError(f"{statement_name}: no activity section for account ending {last4}")
    m = re.search(r"Ending Balance:\s+\$?(-?[\d,]+\.\d\d)", lines[section_start + 1])
    if not m:
        raise ExtractError(f"{statement_name}: ending balance not found for account ending {last4}")
    ending = money(m.group(1))

    columns = None  # end positions of the Amount Subtracted / Amount Added / Balance headers
    transactions = []
    current = None
    total_sub = total_add = None

    def finish():
        if current is None:
            return
        cont = current.pop("continuation")
        category = ""
        if current["description"].startswith(PURCHASE_PREFIXES) and len(cont) >= 2 and not re.search(r"\d", cont[-1]):
            category = cont.pop()
        current["description"] = collapse(" ".join([current["description"], *cont]))
        current["category"] = category
        transactions.append(current)

    for i in range(section_start + 2, len(lines)):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("Total Subtracted/Added"):
            finish()
            current = None
            tokens = AMOUNT_TOKEN.findall(line)
            if len(tokens) != 2:
                raise ExtractError(f"{statement_name} line {i + 1}: cannot read totals line")
            total_sub, total_add = money(tokens[0]), money(tokens[1])
            break
        if stripped.startswith("All transaction times and dates"):
            # Sections with a single transaction print no totals line; the balance checks below still apply.
            finish()
            current = None
            break
        header = re.search(r"Amount Subtracted\s+Amount Added\s+Balance", line)
        if header:
            columns = {
                "sub": line.index("Amount Subtracted") + len("Amount Subtracted"),
                "add": line.index("Amount Added") + len("Amount Added"),
                "bal": line.index("Balance") + len("Balance"),
            }
            continue
        if any(noise in line for noise in PAGE_NOISE) or re.match(r"^\s*(RUSLAN|ELISA)\b", line):
            continue
        m = re.match(r"^\s{0,3}(\d\d)/(\d\d)\s+(.*)$", line)
        if m:
            finish()
            if columns is None:
                raise ExtractError(f"{statement_name} line {i + 1}: transaction before column header")
            month, day, rest = int(m.group(1)), int(m.group(2)), m.group(3)
            values = {}
            first_amount_pos = None
            for tok in AMOUNT_TOKEN.finditer(line):
                end_pos = tok.end()
                column = min(columns, key=lambda c: abs(columns[c] - end_pos))
                if column in values:
                    raise ExtractError(f"{statement_name} line {i + 1}: two values in one column")
                values[column] = money(tok.group())
                first_amount_pos = first_amount_pos if first_amount_pos is not None else tok.start()
            if "sub" in values and "add" in values:
                raise ExtractError(f"{statement_name} line {i + 1}: both subtracted and added present")
            if "sub" not in values and "add" not in values:
                raise ExtractError(f"{statement_name} line {i + 1}: no amount found")
            description = line[:first_amount_pos]
            description = re.sub(r"^\s*\d\d/\d\d\s+", "", description)
            amount = values["add"] if "add" in values else -values["sub"]
            current = {
                "date": month_day_to_date(month, day, start, end, f"{statement_name} line {i + 1}"),
                "post_date": "",
                "description": description.strip(),
                "amount": amount,
                "balance": f"{values['bal']:.2f}" if "bal" in values else "",
                "statement": statement_name,
                "statement_line": i + 1,
                "continuation": [],
            }
            continue
        if current is not None and line.startswith("    "):
            current["continuation"].append(stripped)
            continue
        if columns is None and not transactions:
            # No activity this period: the section has no table at all, just the balances.
            if beginning != ending:
                raise ExtractError(f"{statement_name}: no activity table but balance changed for account ending {last4}")
            return []
        # Any other text ends the table (short sections print no totals line); the balance checks below still apply.
        finish()
        current = None
        break

    if not transactions:
        raise ExtractError(f"{statement_name}: activity table ended without transactions for account ending {last4}")
    subtracted = -sum((t["amount"] for t in transactions if t["amount"] < 0), Decimal(0))
    added = sum((t["amount"] for t in transactions if t["amount"] > 0), Decimal(0))
    if total_sub is None and len(transactions) > 1:
        raise ExtractError(f"{statement_name}: totals line not found for account ending {last4}")
    if total_sub is not None and (subtracted != total_sub or added != total_add):
        raise ExtractError(f"{statement_name}: parsed totals {subtracted}/{added} differ from printed {total_sub}/{total_add}")
    if beginning - subtracted + added != ending:
        raise ExtractError(f"{statement_name}: beginning {beginning} - {subtracted} + {added} != ending {ending}")
    running = beginning
    for t in transactions:
        running += t["amount"]
        if t["balance"] and Decimal(t["balance"]) != running:
            raise ExtractError(f"{statement_name} line {t['statement_line']}: running balance {running} != printed {t['balance']}")
    return transactions


# --------------------------------------------------------------------------
# Citi Personal Loan statement
# --------------------------------------------------------------------------

def parse_citi_loan(text, last4, statement_name):
    lines = text.split("\n")
    activity_re = re.compile(r"^\s*(\d\d)/(\d\d)/(\d\d)\s+(.+?)\s{2,}(-?\$[\d,]+\.\d\d)\s*$")
    transactions = []
    in_activity = False
    for i, line in enumerate(lines):
        if "Account Activity Since Last Statement" in line:
            in_activity = True
            continue
        if not in_activity:
            continue
        m = activity_re.match(line)
        if m:
            month, day, yy, description, amount = m.groups()
            applied = ""
            if i + 1 < len(lines) and "Applied as follows" in lines[i + 1]:
                applied = collapse(lines[i + 1]).replace("$ ", "$")
            transactions.append({
                "date": date(2000 + int(yy), int(month), int(day)).isoformat(),
                "post_date": "",
                "description": collapse(description) + (f" ({applied})" if applied else ""),
                "amount": -money(amount),  # the statement shows payments as negative; account view is positive
                "category": "",
                "balance": "",
                "statement": statement_name,
                "statement_line": i + 1,
            })
        elif transactions and line.strip() and "Applied as follows" not in line:
            break
    summary = re.search(r"You made (\d+) payments? in this statement period totaling\s+\$([\d,]+\.\d\d)", text)
    if not summary:
        if transactions:
            raise ExtractError(f"{statement_name}: payments summary not found but activity present")
        return []
    count, total = int(summary.group(1)), money(summary.group(2))
    if len(transactions) != count or sum(t["amount"] for t in transactions) != total:
        raise ExtractError(f"{statement_name}: parsed {len(transactions)} payments totaling "
                           f"{sum(t['amount'] for t in transactions)}, statement says {count} totaling {total}")
    return transactions


# --------------------------------------------------------------------------
# Bank of America credit card statement
# --------------------------------------------------------------------------

BOFA_SECTIONS = ("Payments and Other Credits", "Purchases and Adjustments", "Fees Charged", "Interest Charged")


def parse_bofa_card(text, last4, statement_name):
    period = re.search(r"([A-Z][a-z]+) (\d{1,2}) - ([A-Z][a-z]+) (\d{1,2}), (\d{4})", text)
    if not period:
        raise ExtractError(f"{statement_name}: statement period not found")
    m1, d1, m2, d2, year = period.groups()
    end = date(int(year), MONTHS[m2[:3].lower()], int(d2))
    start_year = int(year) if MONTHS[m1[:3].lower()] <= MONTHS[m2[:3].lower()] else int(year) - 1
    start = date(start_year, MONTHS[m1[:3].lower()], int(d1))

    lines = text.split("\n")
    try:
        first = next(i for i, l in enumerate(lines) if l.strip() == "Transactions")
    except StopIteration:
        raise ExtractError(f"{statement_name}: Transactions section not found")

    transactions, section, section_sums, printed = [], None, {}, {}
    for i in range(first + 1, len(lines)):
        stripped = lines[i].strip()
        if stripped in BOFA_SECTIONS:
            section = stripped
            continue
        total = re.match(r"TOTAL ([A-Z &]+) FOR THIS PERIOD\s+(-?\$[\d,]+\.\d\d)$", stripped)
        if total:
            printed[total.group(1).title().replace(" And ", " and ")] = money(total.group(2))
            section = None
            continue
        if stripped.startswith("Interest Charge Calculation") or "Totals Year-to-Date" in stripped:
            break
        parts = re.split(r"\s{2,}", stripped)
        if len(parts) >= 4 and re.fullmatch(r"\d\d/\d\d", parts[0]) and re.fullmatch(r"\d\d/\d\d", parts[1]):
            if section is None:
                raise ExtractError(f"{statement_name} line {i + 1}: transaction outside a section")
            amount = money(parts[-1])
            middle = parts[2:-1]
            while len(middle) > 1 and re.fullmatch(r"\d{4}", middle[-1]):
                middle.pop()  # reference number and account number columns
            where = f"{statement_name} line {i + 1}"
            section_sums[section] = section_sums.get(section, Decimal(0)) + amount
            if amount == 0:
                continue
            transactions.append({
                "date": month_day_to_date(int(parts[0][:2]), int(parts[0][3:]), start, end, where, allow_before=True),
                "post_date": month_day_to_date(int(parts[1][:2]), int(parts[1][3:]), start, end, where),
                "description": collapse(" ".join(middle)),
                "amount": -amount,  # statement: charges positive, payments negative; account view flips it
                "category": section,
                "balance": "",
                "statement": statement_name,
                "statement_line": i + 1,
            })
    for name in section_sums:
        if name not in printed:
            raise ExtractError(f"{statement_name}: section '{name}' has transactions but no printed total was recognised")
    for name, total in printed.items():
        if section_sums.get(name, Decimal(0)) != total:
            raise ExtractError(f"{statement_name}: section '{name}' sums to {section_sums.get(name, 0)}, printed total {total}")
    if not printed:
        raise ExtractError(f"{statement_name}: no section totals found")
    return transactions


PARSERS = [
    ("citi-checking", parse_citi_bank),
    ("citi-savings", parse_citi_bank),
    ("citi-loan", parse_citi_loan),
    ("bofa-cred-card", parse_bofa_card),
]


def parser_for(account_dir):
    for prefix, parser in PARSERS:
        if account_dir.name.startswith(prefix):
            return parser
    return None


def export_coverage(account_dir):
    """Return (first_date, last_date, Counter of (date, amount)) from the downloaded export, or None."""
    files = sorted(p for p in (account_dir / "csv").glob("*") if p.suffix.lower() == ".csv") if (account_dir / "csv").is_dir() else []
    if not files:
        return None
    keys = Counter()
    for path in files:
        with open(path, newline="", encoding="utf-8-sig") as fh:
            reader = csv.reader(fh)
            headers = [h.strip() for h in next(reader)]
            if not {"Date", "Description", "Debit", "Credit"} <= set(headers):
                raise ExtractError(f"{path.name}: overlap check only knows the Citi export layout; add a parser for this one")
            idx = {h: i for i, h in enumerate(headers)}
            for row in reader:
                if not any(c.strip() for c in row):
                    continue
                m = re.fullmatch(r"(\d\d)[/-](\d\d)[/-](\d{4})", row[idx["Date"]].strip())
                if not m:
                    raise ExtractError(f"{path.name}: cannot parse export date '{row[idx['Date']]}'")
                day = f"{m.group(3)}-{m.group(1)}-{m.group(2)}"
                debit, credit = row[idx["Debit"]].strip(), row[idx["Credit"]].strip()
                if debit and credit:
                    raise ExtractError(f"{path.name}: both Debit and Credit set on {day}")
                # Debit is money out and Credit money in whatever sign the layout prints them with
                # (Citi bank exports: both positive; Citi card exports: Credit negative).
                amount = abs(money(credit)) if credit else -abs(money(debit)) if debit else Decimal(0)
                keys[(day, f"{amount:.2f}")] += 1
    dates = sorted(d for d, _ in keys.elements())
    return dates[0], dates[-1], keys


def extract_account(account_dir):
    parser = parser_for(account_dir)
    statements = sorted(p for p in (account_dir / "statements").glob("*") if p.suffix.lower() == ".pdf")
    if parser is None:
        raise ExtractError(f"{account_dir.name}: no statement parser for this institution")
    if not statements:
        raise ExtractError(f"{account_dir.name}: no PDF statements found")
    last4 = account_dir.name.rsplit("-", 1)[-1][-4:]
    rows = []
    for pdf in statements:
        parsed = parser(pdf_text(pdf), last4, pdf.name)
        print(f"  {pdf.name}: {len(parsed)} transactions")
        rows.extend(parsed)
    rows.sort(key=lambda r: (r["date"], r["statement"], r["statement_line"]))

    coverage = export_coverage(account_dir)
    if coverage is None:
        print(f"  no downloaded export in csv/, keeping all {len(rows)} statement rows")
    else:
        first, last, export_keys = coverage
        overlap = [r for r in rows if first <= r["date"] <= last]
        rows = [r for r in rows if not first <= r["date"] <= last]
        statement_keys = Counter((r["date"], f"{r['amount']:.2f}") for r in overlap)
        only_statements = sorted((statement_keys - export_keys).elements())
        only_export = sorted((export_keys - statement_keys).elements())
        print(f"  downloaded export covers {first} to {last}: {len(overlap)} statement rows in that range not written")
        if only_statements or only_export:
            print(f"  WARNING overlap differs; only in statements: {only_statements[:10]}; only in export: {only_export[:10]}")
        else:
            print("  overlap matches the export exactly (by date and amount)")
        print(f"  keeping {len(rows)} rows outside the export range")

    outside_year = [r for r in rows if not r["date"].startswith(f"{TAX_YEAR}-")]
    rows = [r for r in rows if r["date"].startswith(f"{TAX_YEAR}-")]
    if outside_year:
        print(f"  {len(outside_year)} rows outside {TAX_YEAR} not written")
    if not rows:
        print(f"{account_dir.relative_to(ROOT)}: nothing to fill, no file written")
        return

    out_dir = account_dir / "csv-from-statements"
    out_dir.mkdir(exist_ok=True)
    out_file = out_dir / f"{account_dir.name}__from-statements__{rows[0]['date']}_{rows[-1]['date']}.csv"
    others = [p.name for p in out_dir.glob("*") if p.suffix.lower() == ".csv" and p != out_file]
    if others:
        raise ExtractError(f"{out_dir.relative_to(ROOT)} already contains {others}; delete them first so rows are not counted twice")
    with open(out_file, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=OUTPUT_COLUMNS)
        writer.writeheader()
        for r in rows:
            writer.writerow({**r, "amount": f"{r['amount']:.2f}"})
    print(f"{account_dir.relative_to(ROOT)}: wrote {len(rows)} rows to {out_file.relative_to(account_dir)}")


def main(argv):
    if argv:
        targets = [Path(a).resolve() for a in argv]
    else:
        targets = sorted(p for p in SOURCES_DIR.glob("*/accounts/*")
                         if p.is_dir() and parser_for(p) and (p / "statements").is_dir())
    if not targets:
        raise ExtractError("no account folders with a supported statement layout")
    for account_dir in targets:
        print(f"Extracting {account_dir.name}")
        extract_account(account_dir)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except ExtractError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)
