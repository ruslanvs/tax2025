#!/usr/bin/env python3
"""Unify all account transactions for the tax year into one interim list.

Sources, per account folder 10-sources/<owner>/accounts/<account>/:
- csv/                  downloaded bank exports (always used as-is)
- csv-from-statements/  one-time fill for dates the export does not cover,
                        produced by 10-sources/tools/extract_statement_transactions.py
and 10-sources/<owner>/manual-transactions.csv for confirmed missing rows.
All of them are read the same way; nothing is merged or de-duplicated here.

Writes unified-transactions.csv and unified-transactions.log next to this script;
that list is what the classification and totals stages build on.

Conventions
- amount is signed from the account's point of view: negative = money leaving
  the account (purchases, payments made, transfers out), positive = money
  arriving (income, refunds, payments received by a card or loan).
- direction is "out" or "in", derived from the sign of amount; empty for zero amounts.
- Only transactions dated inside TAX_YEAR are kept; the log reports what was
  dropped.
- tx_id is a deterministic hash of the owner, the account, the raw source row
  and its occurrence index, so re-running on the same files yields the same ids and
  genuinely identical rows (e.g. two equal charges on one day) stay distinct.
- Deterministic processing only: unknown formats, bad dates or bad amounts
  stop the run with an error instead of being silently skipped.
- Signs are checked, not only converted: each parser rejects a raw sign its format
  does not use (a type column that disagrees with the amount, a negative Debit), and
  where the file carries a running balance (checking and savings), every balance must
  equal the previous one plus the amounts in between. Loans are exempt: their balance
  moves by the principal only, the interest is not a row.
- Sort order: date, owner, account, source file, then the bank's own intra-day
  order read chronologically (newest-first exports are reversed; a file must be
  sorted by date one way or the other). Re-exporting the same data keeps the
  order; new rows slot in without reshuffling the rest.

Usage: python3 20-unified-transactions/unify_transactions.py
"""

import csv
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import datetime
from decimal import Decimal
from pathlib import Path

TAX_YEAR = 2025

STAGE_DIR = Path(__file__).resolve().parent
ROOT = STAGE_DIR.parent
SOURCES_DIR = ROOT / "10-sources"
OUTPUT_FILE = STAGE_DIR / "unified-transactions.csv"
LOG_FILE = STAGE_DIR / "unified-transactions.log"

OUTPUT_COLUMNS = [
    "tx_id", "date", "owner", "account", "account_kind", "description",
    "amount", "direction", "source_category", "source_type", "post_date",
    "member", "check_number", "balance", "source_kind", "source_file", "source_row",
]

MANUAL_COLUMNS = ["date", "account", "description", "amount", "evidence", "note"]

# account_kind is derived from the account folder name, e.g. citi-cred-card-4226.
KIND_MARKERS = [
    ("cred-card", "credit-card"),
    ("card", "credit-card"),
    ("checking", "checking"),
    ("savings", "savings"),
    ("loan", "loan"),
]


class SourceError(Exception):
    """Raised for any source file problem; the run stops."""


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def parse_amount(text, where):
    """Strict money parser: optional $, thousands commas, parentheses or minus for negatives, whole cents."""
    text = (text or "").strip()
    if text == "":
        return Decimal("0")
    cleaned = text.replace("$", "")
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = "-" + cleaned[1:-1]
    if not re.fullmatch(r"-?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?", cleaned):
        raise SourceError(f"{where}: cannot parse amount '{text}'")
    value = Decimal(cleaned.replace(",", ""))
    quantized = value.quantize(Decimal("0.01"))
    if quantized != value:
        raise SourceError(f"{where}: amount '{text}' is not a whole number of cents")
    return quantized if quantized != 0 else Decimal("0.00")  # no negative zero


def parse_date(text, where):
    text = (text or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        try:
            return datetime.strptime(text, "%Y-%m-%d").date().isoformat()
        except ValueError:
            raise SourceError(f"{where}: cannot parse date '{text}'")
    normalized = text.replace("-", "/")
    for fmt in ("%m/%d/%Y", "%m/%d/%y"):
        try:
            return datetime.strptime(normalized, fmt).date().isoformat()
        except ValueError:
            continue
    raise SourceError(f"{where}: cannot parse date '{text}'")


def require_status(status, allowed, where):
    """Pending or reversed rows must not slip in silently."""
    if status.strip().lower() not in allowed:
        raise SourceError(f"{where}: unexpected status '{status}', expected one of {sorted(allowed)}")


def account_kind(account_name):
    lowered = account_name.lower()
    for marker, kind in KIND_MARKERS:
        if marker in lowered:
            return kind
    raise SourceError(f"account folder '{account_name}': cannot derive account kind from its name")


def read_csv_rows(path):
    """Return (headers, [(line_number, row)]) with trailing empty cells trimmed to header width."""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.reader(fh)
        try:
            headers = [h.strip() for h in next(reader)]
        except StopIteration:
            raise SourceError(f"{path}: file is empty")
        rows = []
        for row in reader:
            line_number = reader.line_num
            if not any(cell.strip() for cell in row):
                continue
            while len(row) > len(headers) and row[-1].strip() == "":
                row = row[:-1]
            if len(row) != len(headers):
                raise SourceError(
                    f"{path} line {line_number}: expected {len(headers)} fields, got {len(row)}")
            rows.append((line_number, row))
    return headers, rows


def make_tx_id(owner, account, raw_row, occurrence):
    payload = json.dumps([owner, account, list(raw_row), occurrence], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:12]


# --------------------------------------------------------------------------
# Source formats. Each parser maps one raw row to the normalized fields.
# `signature` is the set of headers that identifies the format.
# --------------------------------------------------------------------------

def parse_chase_bank(get, kind, where):
    return {
        "date": parse_date(get("Posting Date"), where),
        "description": get("Description"),
        "amount": parse_amount(get("Amount"), where),
        "source_type": get("Type"),
        "check_number": get("Check or Slip #"),
        "balance": get("Balance"),
    }


# Raw sign each type carries in an export, as seen in the files: -1 negative, 1 positive.
# A type not listed, or a row whose sign disagrees, stops the run.
CHASE_CARD_SIGNS = {"sale": -1, "fee": -1, "return": 1, "payment": 1}
APPLE_CARD_SIGNS = {"purchase": 1, "payment": -1}


def require_sign(amount, tx_type, signs, fmt, where):
    expected = signs.get(tx_type.strip().lower())
    if expected is None:
        raise SourceError(f"{where}: {fmt} type '{tx_type}' has no known sign; add it to the parser after checking a statement")
    if amount != 0 and (amount > 0) != (expected > 0):
        raise SourceError(f"{where}: {fmt} type '{tx_type}' with amount {amount}, expected the opposite sign")


def parse_chase_card(get, kind, where):
    # Chase card exports are already signed from the account's view: charges negative.
    amount = parse_amount(get("Amount"), where)
    require_sign(amount, get("Type"), CHASE_CARD_SIGNS, "Chase card", where)
    return {
        "date": parse_date(get("Transaction Date"), where),
        "post_date": parse_date(get("Post Date"), where),
        "description": get("Description"),
        "amount": amount,
        "source_category": get("Category"),
        "source_type": get("Type"),
    }


def parse_citi(get, kind, where):
    debit = parse_amount(get("Debit"), where)
    credit = parse_amount(get("Credit"), where)
    if debit and credit:
        raise SourceError(f"{where}: both Debit and Credit populated")
    if kind == "credit-card":
        # Citi card exports put charges in Debit and payments/refunds in Credit as negative numbers.
        if credit > 0 or debit < 0:
            raise SourceError(f"{where}: positive Credit or negative Debit on a Citi card row, check sign convention")
        amount = -debit - credit
    else:
        if debit < 0 or credit < 0:
            raise SourceError(f"{where}: negative Debit/Credit on a Citi bank row, check sign convention")
        amount = credit - debit
    require_status(get("Status"), {"cleared"}, where)
    return {
        "date": parse_date(get("Date"), where),
        "description": get("Description"),
        "amount": amount,
        "source_type": get("Status"),
        "member": get("Member Name", ""),
    }


def parse_schwab(get, kind, where):
    require_status(get("Status"), {"posted"}, where)
    withdrawal = parse_amount(get("Withdrawal"), where)
    deposit = parse_amount(get("Deposit"), where)
    if withdrawal and deposit:
        raise SourceError(f"{where}: both Withdrawal and Deposit populated")
    if withdrawal < 0 or deposit < 0:
        raise SourceError(f"{where}: negative Withdrawal/Deposit on a Schwab row, check sign convention")
    return {
        "date": parse_date(get("Date"), where),
        "description": get("Description"),
        "amount": deposit - withdrawal,
        "source_type": get("Type"),
        "check_number": get("CheckNumber"),
        "balance": get("RunningBalance"),
    }


def parse_capital_one(get, kind, where):
    # Capital One gives an unsigned amount; the type carries the sign.
    raw = parse_amount(get("Transaction Amount"), where)
    if raw < 0:
        raise SourceError(f"{where}: negative Capital One Transaction Amount, check sign convention")
    tx_type = get("Transaction Type").strip().lower()
    if tx_type == "debit":
        amount = -raw
    elif tx_type == "credit":
        amount = raw
    else:
        raise SourceError(f"{where}: unknown Capital One Transaction Type '{tx_type}'")
    return {
        "date": parse_date(get("Transaction Date"), where),
        "description": get("Transaction Description"),
        "amount": amount,
        "source_type": get("Transaction Type"),
        "balance": get("Balance"),
    }


def parse_apple_card(get, kind, where):
    # Apple Card exports purchases as positive and payments as negative; flip to account view.
    raw = parse_amount(get("Amount (USD)"), where)
    require_sign(raw, get("Type"), APPLE_CARD_SIGNS, "Apple Card", where)
    return {
        "date": parse_date(get("Transaction Date"), where),
        "post_date": parse_date(get("Clearing Date"), where),
        "description": get("Description"),
        "amount": -raw,
        "source_category": get("Category"),
        "source_type": get("Type"),
        "member": get("Purchased By"),
    }


def parse_tower_fcu(get, kind, where):
    # The loan export signs the amount as the change in what is owed (a payment, type Credit,
    # is negative); the type carries the account-view sign. Only the loan layout is known.
    if kind != "loan":
        raise SourceError(f"{where}: Tower FCU sign convention is only known for a loan export")
    raw = parse_amount(get("Amount"), where)
    tx_type = get("Transaction Type").strip().lower()
    if tx_type not in ("credit", "debit"):
        raise SourceError(f"{where}: unknown Tower FCU Transaction Type '{tx_type}'")
    if raw != 0 and (raw < 0) != (tx_type == "credit"):
        raise SourceError(f"{where}: Tower FCU {tx_type} with amount {raw}, expected the opposite sign")
    amount = -raw
    require_status(get("Posting Status"), {"posted"}, where)
    description = " ".join(get("Description").split())
    extended = get("Extended Description").strip()
    if extended and extended not in description:
        description = f"{description} ({extended})"
    return {
        "date": parse_date(get("Effective Date"), where),
        "post_date": parse_date(get("Posting Date"), where),
        "description": description,
        "amount": amount,
        "source_category": get("Transaction Category"),
        "source_type": get("Type"),
        "check_number": get("Check Number"),
        "balance": get("Balance"),
    }


def parse_statement_extract(get, kind, where):
    # Produced by extract_statement_transactions.py, already in account view and ISO dates.
    post_date = get("post_date")
    return {
        "date": parse_date(get("date"), where),
        "post_date": parse_date(post_date, where) if post_date else "",
        "description": get("description"),
        "amount": parse_amount(get("amount"), where),
        "source_category": get("category"),
        "source_type": get("statement"),
        "balance": get("balance"),
    }


FORMATS = [
    ("chase-bank", {"Details", "Posting Date", "Description", "Amount", "Type", "Balance", "Check or Slip #"}, parse_chase_bank),
    ("chase-card", {"Transaction Date", "Post Date", "Description", "Category", "Type", "Amount", "Memo"}, parse_chase_card),
    ("citi", {"Status", "Date", "Description", "Debit", "Credit"}, parse_citi),
    ("schwab", {"Date", "Status", "Type", "CheckNumber", "Description", "Withdrawal", "Deposit", "RunningBalance"}, parse_schwab),
    ("capital-one", {"Account Number", "Transaction Description", "Transaction Date", "Transaction Type", "Transaction Amount", "Balance"}, parse_capital_one),
    ("apple-card", {"Transaction Date", "Clearing Date", "Description", "Merchant", "Category", "Type", "Amount (USD)", "Purchased By"}, parse_apple_card),
    ("tower-fcu", {"Transaction ID", "Posting Date", "Effective Date", "Transaction Type", "Amount", "Description", "Extended Description"}, parse_tower_fcu),
    ("statement", {"date", "post_date", "description", "amount", "category", "balance", "statement", "statement_line"}, parse_statement_extract),
]


def detect_format(headers, path):
    header_set = set(headers)
    matches = [(name, parser) for name, signature, parser in FORMATS if signature <= header_set]
    if len(matches) != 1:
        raise SourceError(f"{path}: cannot identify export format from headers {headers}")
    return matches[0]


# --------------------------------------------------------------------------
# Loading
# --------------------------------------------------------------------------

def normalized_row(tx_id, date, owner, account, kind, fields, source_kind, relative, line_number):
    amount = fields["amount"] if fields["amount"] != 0 else Decimal("0.00")  # parsers may negate a zero
    return {
        "tx_id": tx_id,
        "date": date,
        "owner": owner,
        "account": account,
        "account_kind": kind,
        "description": " ".join(fields["description"].split()),
        "amount": f"{amount:.2f}",
        "direction": "out" if amount < 0 else "in" if amount > 0 else "",
        "source_category": fields.get("source_category", ""),
        "source_type": fields.get("source_type", ""),
        "post_date": fields.get("post_date", ""),
        "member": fields.get("member", ""),
        "check_number": fields.get("check_number", ""),
        "balance": fields.get("balance", ""),
        "source_kind": source_kind,
        "source_file": relative,
        "source_row": line_number,
    }


def load_account_file(path, owner, account, kind, source_kind, log):
    headers, rows = read_csv_rows(path)
    format_name, parser = detect_format(headers, path)
    if (format_name == "statement") != (source_kind == "statement"):
        raise SourceError(f"{path}: a '{format_name}' file does not belong in this folder")
    index = {name: i for i, name in enumerate(headers)}
    relative = path.relative_to(SOURCES_DIR).as_posix()

    occurrences = Counter()
    kept, dropped = [], Counter()
    parsed = []
    for line_number, row in rows:
        where = f"{relative} line {line_number}"

        def get(column, default=None):
            if column not in index:
                if default is not None:
                    return default
                raise SourceError(f"{where}: missing column '{column}'")
            return row[index[column]].strip()

        parsed.append((line_number, row, parser(get, kind, where)))

    # Banks list a day's rows in a meaningful order; newest-first files are read backwards
    # so that intra-day order is chronological in the output. Exports are sorted by the
    # posting date where the bank gives one; a file not sorted either way is an error.
    dates = [fields.get("post_date") or fields["date"] for _, _, fields in parsed]
    newest_first = len(dates) > 1 and dates[0] > dates[-1]
    ordered = all(b <= a for a, b in zip(dates, dates[1:])) if newest_first else all(a <= b for a, b in zip(dates, dates[1:]))
    if not ordered:
        raise SourceError(f"{relative}: rows are not sorted by date, cannot determine intra-day order")
    checked = check_running_balance(parsed, newest_first, kind, relative)
    if checked:
        log.note(f"{relative}: running balance agrees with the amounts on {checked} rows")
    for line_number, row, fields in parsed:
        if not fields["date"].startswith(f"{TAX_YEAR}-"):
            dropped[fields["date"][:4]] += 1
            continue
        raw_key = tuple(cell.strip() for cell in row)
        occurrences[raw_key] += 1
        tx_id = make_tx_id(owner, account, raw_key, occurrences[raw_key])
        out = normalized_row(tx_id, fields["date"], owner, account, kind, fields, source_kind, relative, line_number)
        out["_order"] = -line_number if newest_first else line_number
        kept.append(out)

    repeated = sum(count - 1 for count in occurrences.values() if count > 1)
    log.file_summary(relative, format_name, len(rows), kept, dropped, repeated)
    return kept


def check_running_balance(parsed, newest_first, kind, relative):
    """Each stated balance must be the previous one plus the amounts since (rows without a
    balance, as in statement fills that give one per day, accumulate). Proves the signs
    against the bank's own arithmetic. Returns the number of balances checked."""
    if kind == "loan":
        return 0     # a loan's balance moves by the principal only; the interest is not a row
    anchor, pending, checked = None, Decimal(0), 0
    for line_number, _, fields in (reversed(parsed) if newest_first else parsed):
        pending += fields["amount"]
        text = (fields.get("balance") or "").strip()
        if not text:
            continue
        balance = parse_amount(text, f"{relative} line {line_number} balance")
        if anchor is not None:
            if anchor + pending != balance:
                raise SourceError(f"{relative} line {line_number}: balance {balance} is not the previous {anchor} "
                                  f"plus {pending}; a sign or a row is wrong (rows read {'bottom-up' if newest_first else 'top-down'}, "
                                  f"from the file's first and last dates)")
            checked += 1
        anchor, pending = balance, Decimal(0)
    return checked


def load_manual_file(path, owner, log):
    headers, rows = read_csv_rows(path)
    missing = [c for c in MANUAL_COLUMNS if c not in headers]
    if missing:
        raise SourceError(f"{path}: manual file is missing columns {missing}")
    index = {name: i for i, name in enumerate(headers)}
    relative = path.relative_to(SOURCES_DIR).as_posix()

    occurrences = Counter()
    kept, dropped = [], Counter()
    for line_number, row in rows:
        where = f"{relative} line {line_number}"
        get = lambda column: row[index[column]].strip()
        date = parse_date(get("date"), where)
        if not date.startswith(f"{TAX_YEAR}-"):
            dropped[date[:4]] += 1
            continue
        amount = parse_amount(get("amount"), where)
        if amount == 0:
            raise SourceError(f"{where}: manual transaction has zero amount")
        account = get("account") or "manual"
        raw_key = tuple(cell.strip() for cell in row)
        occurrences[raw_key] += 1
        description = get("description")
        if get("note"):
            description = f"{description} [{get('note')}]"
        fields = {"description": description, "amount": amount, "source_type": get("evidence")}
        tx_id = make_tx_id(owner, account, raw_key, occurrences[raw_key])
        out = normalized_row(tx_id, date, owner, account, "manual", fields, "manual", relative, line_number)
        out["_order"] = line_number
        kept.append(out)
    log.file_summary(relative, "manual", len(rows), kept, dropped, 0)
    return kept


def csv_files(folder):
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.glob("*") if p.is_file() and p.suffix.lower() == ".csv")


def collect_sources():
    """Return account folders (owner, account, kind, export files, statement files) and manual files."""
    if not SOURCES_DIR.is_dir():
        raise SourceError(f"sources directory not found: {SOURCES_DIR}")
    owners = sorted(p for p in SOURCES_DIR.iterdir() if p.is_dir() and not p.name.startswith("."))
    accounts, manual_files = [], []
    for owner_dir in owners:
        accounts_dir = owner_dir / "accounts"
        if accounts_dir.is_dir():
            for account_dir in sorted(p for p in accounts_dir.iterdir() if p.is_dir() and not p.name.startswith(".")):
                accounts.append((owner_dir.name, account_dir.name, account_kind(account_dir.name),
                                 csv_files(account_dir / "csv"), csv_files(account_dir / "csv-from-statements")))
        manual = owner_dir / "manual-transactions.csv"
        if manual.is_file():
            manual_files.append((owner_dir.name, manual))
    return accounts, manual_files


# --------------------------------------------------------------------------
# Logging
# --------------------------------------------------------------------------

class RunLog:
    def __init__(self):
        self.lines = []
        self.file_rows = []
        self.notes = []
        self.warnings = []

    def say(self, text=""):
        self.lines.append(text)
        print(text)

    def note(self, text):
        self.notes.append(text)

    def warn(self, text):
        self.warnings.append(text)

    def file_summary(self, relative, format_name, rows_read, kept, dropped, repeated):
        inflow = sum(Decimal(t["amount"]) for t in kept if t["direction"] == "in")
        outflow = sum(Decimal(t["amount"]) for t in kept if t["direction"] == "out")
        dates = sorted(t["date"] for t in kept)
        self.file_rows.append({
            "file": relative, "format": format_name, "read": rows_read, "kept": len(kept),
            "dropped": dict(sorted(dropped.items())), "repeated": repeated,
            "first": dates[0] if dates else "", "last": dates[-1] if dates else "",
            "in": inflow, "out": outflow,
        })

    def write(self, transactions):
        print(f"Run at {datetime.now():%Y-%m-%d %H:%M:%S}")
        self.say("=" * 100)
        self.say(f"Unified transactions - tax year {TAX_YEAR}")
        self.say("=" * 100)
        self.say()
        self.say("Per source file:")
        self.say(f"{'source file':<88} {'format':<12} {'read':>5} {'kept':>5} {'first':<10} {'last':<10} {'in':>12} {'out':>12}")
        for r in self.file_rows:
            self.say(f"{r['file']:<88} {r['format']:<12} {r['read']:>5} {r['kept']:>5} {r['first']:<10} {r['last']:<10} {r['in']:>12,.2f} {r['out']:>12,.2f}")
            if r["dropped"]:
                self.say(f"{'':<4}dropped as outside {TAX_YEAR}: {r['dropped']}")
            if r["repeated"]:
                self.say(f"{'':<4}identical source rows kept as separate transactions: {r['repeated']}")
        self.say()
        by_kind = Counter(t["source_kind"] for t in transactions)
        self.say(f"Transactions written: {len(transactions)} ({', '.join(f'{k}: {n}' for k, n in sorted(by_kind.items()))})")
        self.say(f"Total in:  {sum(Decimal(t['amount']) for t in transactions if t['direction'] == 'in'):,.2f}")
        self.say(f"Total out: {sum(Decimal(t['amount']) for t in transactions if t['direction'] == 'out'):,.2f}")
        if self.notes:
            self.say()
            self.say("NOTES")
            for n in self.notes:
                self.say(f"  - {n}")
        if self.warnings:
            self.say()
            self.say("WARNINGS")
            for w in self.warnings:
                self.say(f"  - {w}")
        LOG_FILE.write_text("\n".join(self.lines) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def main():
    log = RunLog()
    accounts, manual_files = collect_sources()
    transactions = []

    for owner, account, kind, export_files, statement_files in accounts:
        exports, statements = [], []
        for path in export_files:
            exports.extend(load_account_file(path, owner, account, kind, "export", log))
        for path in statement_files:
            statements.extend(load_account_file(path, owner, account, kind, "statement", log))
        if not exports and not statements:
            log.warn(f"{owner}/{account}: no csv export and no csv-from-statements, this account is missing")
            continue
        if statements:
            if exports:
                first, last = min(t["date"] for t in exports), max(t["date"] for t in exports)
                inside = [t for t in statements if first <= t["date"] <= last]
                if inside:
                    # Deliberately a warning, not an error: overlap and near-boundary duplicates
                    # (e.g. weekend-shifted loan payments) are validated by an agentic cross-check
                    # of the log and the fill files, not by more code here.
                    log.warn(f"{owner}/{account}: {len(inside)} csv-from-statements rows fall inside the export's range "
                             f"{first}..{last}; the export should win, re-run the extraction tool")
                log.note(f"{owner}/{account}: export covers {first} to {last}, {len(statements)} rows filled from statements")
            else:
                log.note(f"{owner}/{account}: no csv export, all {len(statements)} rows come from statements")
        rows = exports + statements
        dates = [t["date"] for t in rows]
        first, last = min(dates), max(dates)
        if first > f"{TAX_YEAR}-01-31" or last < f"{TAX_YEAR}-12-01":
            log.warn(f"{owner}/{account}: transactions span {first} to {last}; compare with statements for the missing months")
        transactions.extend(rows)

    for owner, path in manual_files:
        transactions.extend(load_manual_file(path, owner, log))

    ids = Counter(t["tx_id"] for t in transactions)
    collisions = [tx_id for tx_id, n in ids.items() if n > 1]
    if collisions:
        raise SourceError(f"duplicate tx_id values produced: {collisions[:5]}")

    transactions.sort(key=lambda t: (t["date"], t["owner"], t["account"], t["source_file"], t["_order"]))

    with open(OUTPUT_FILE, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=OUTPUT_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(transactions)

    log.write(transactions)
    log.say()
    log.say(f"Wrote {OUTPUT_FILE.relative_to(ROOT)} and {LOG_FILE.relative_to(ROOT)}")


if __name__ == "__main__":
    try:
        main()
    except SourceError as error:
        LOG_FILE.write_text(f"ERROR: {error}\n", encoding="utf-8")   # the tracked log then says the last run failed, not a stale verdict
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)
