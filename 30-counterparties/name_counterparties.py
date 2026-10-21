#!/usr/bin/env python3
"""Stage 30: give every unified transaction a normalized counterparty name.

Reads ../20-unified-transactions/unified-transactions.csv and the hand-maintained
manual-counterparty-rules.csv next to this script, and writes, next to this script:

- transactions-by-counterparty.csv  every unified row, reduced to the review
  columns (see OUTPUT_COLUMNS; join on tx_id for the rest), plus `counterparty`
  and `counterparty_rule`, sorted for review: unmatched rows first, then by
  counterparty (case-insensitive), then in unified order (date, owner, account,
  intra-day order). The unified position is the final tiebreaker, so the order
  is stable across runs and only changes where names change.
- unmatched-descriptions.csv        descriptions with no rule, grouped by a
  digit-stripped key, most frequent first, to drive writing new rules.

Rule file columns: pattern, account, counterparty, note.
- pattern: regular expression searched case-insensitively in `description`.
- account: optional regular expression on the account folder name; empty = any.
- counterparty: the normalized name.
Every rule matching a row must agree on the counterparty, otherwise the run
fails; rule order only decides which agreeing rule is credited in
`counterparty_rule`. Patterns are used verbatim (leading or trailing whitespace
is an error; use \b for word breaks). A rule that matches nothing is reported
so stale rules do not accumulate.

Usage: python3 30-counterparties/name_counterparties.py
"""

import csv
import re
import sys
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

STAGE_DIR = Path(__file__).resolve().parent
ROOT = STAGE_DIR.parent
UNIFIED_FILE = ROOT / "20-unified-transactions" / "unified-transactions.csv"
RULES_FILE = STAGE_DIR / "manual-counterparty-rules.csv"
OUTPUT_FILE = STAGE_DIR / "transactions-by-counterparty.csv"
UNMATCHED_FILE = STAGE_DIR / "unmatched-descriptions.csv"

RULE_COLUMNS = ["pattern", "account", "counterparty", "note"]
# Review columns only; balance and provenance stay in the unified list (join on tx_id).
OUTPUT_COLUMNS = ["counterparty", "description", "amount", "date", "account", "owner", "direction",
                  "counterparty_rule", "tx_id"]  # what you judge first, what you look up last
UNMATCHED_COLUMNS = ["key", "count", "total_out", "total_in", "accounts", "example"]


LOG_FILE = STAGE_DIR / "counterparties.log"

class Log:
    """What the run prints, kept next to the outputs so the open items survive the terminal."""

    def __init__(self):
        self.lines = []

    def __call__(self, text=""):
        print(text)
        self.lines.append(text)

    def write(self, path):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(self.lines) + "\n")


log = Log()

class StageError(Exception):
    pass


def load_rules():
    if not RULES_FILE.exists():
        raise StageError(f"rules file not found: {RULES_FILE}")
    with open(RULES_FILE, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != RULE_COLUMNS:
            raise StageError(f"{RULES_FILE.name}: columns must be {RULE_COLUMNS}, got {reader.fieldnames}")
        rules = []
        seen = set()
        for row in reader:
            line = reader.line_num
            if None in row:
                raise StageError(f"{RULES_FILE.name} line {line}: more fields than columns (a comma in an unquoted cell?)")
            if None in row.values():
                raise StageError(f"{RULES_FILE.name} line {line}: fewer fields than columns")
            if any("\n" in (v or "") for v in row.values()):
                raise StageError(f"{RULES_FILE.name} line {line}: a cell spans several lines; keep every cell on one line")
            pattern = row["pattern"] or ""
            account = (row["account"] or "").strip()
            counterparty = (row["counterparty"] or "").strip()
            if not pattern or not counterparty:
                raise StageError(f"{RULES_FILE.name} line {line}: pattern and counterparty are required")
            if pattern != pattern.strip():
                raise StageError(f"{RULES_FILE.name} line {line}: pattern {pattern!r} has leading/trailing whitespace; use \\b")
            key = (pattern.casefold(), account.casefold())
            if key in seen:
                raise StageError(f"{RULES_FILE.name} line {line}: duplicate pattern {pattern!r} for account {account!r}")
            seen.add(key)
            try:
                description_re = re.compile(pattern, re.IGNORECASE)
                account_re = re.compile(account, re.IGNORECASE) if account else None
            except re.error as error:
                raise StageError(f"{RULES_FILE.name} line {line}: bad regular expression: {error}")
            rules.append({"line": line, "pattern": pattern, "account": account, "description_re": description_re,
                          "account_re": account_re, "counterparty": counterparty})
    return rules


def load_unified():
    if not UNIFIED_FILE.exists():
        raise StageError(f"unified transactions not found: {UNIFIED_FILE}; run stage 20 first")
    with open(UNIFIED_FILE, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        rows = list(reader)
        return reader.fieldnames, rows


def unmatched_key(description):
    """Collapse the noise banks add so similar descriptions group together."""
    key = description.upper()
    key = re.sub(r"\d", "", key)
    key = re.sub(r"[#*:/\-,.]+", " ", key)
    return " ".join(key.split())


def main():
    rules = load_rules()
    columns, rows = load_unified()
    missing = [c for c in OUTPUT_COLUMNS if c not in columns and not c.startswith("counterparty")]
    if missing:
        raise StageError(f"unified list lacks columns {missing}")
    used = defaultdict(int)
    for position, row in enumerate(rows):
        matches = [r for r in rules
                   if r["description_re"].search(row["description"])
                   and (r["account_re"] is None or r["account_re"].search(row["account"]))]
        names = {m["counterparty"] for m in matches}
        if len(names) > 1:
            conflict = ", ".join(f"{m['pattern']!r} -> {m['counterparty']}" for m in matches)
            raise StageError(f"tx {row['tx_id']} ({row['description']!r}) matches rules with different counterparties: {conflict}")
        for m in matches:
            used[(m["pattern"], m["account"])] += 1
        row["counterparty"] = matches[0]["counterparty"] if matches else ""
        row["counterparty_rule"] = matches[0]["pattern"] if matches else ""
        row["_position"] = position

    rows.sort(key=lambda r: (r["counterparty"] != "", r["counterparty"].casefold(), r["counterparty"], r["_position"]))
    with open(OUTPUT_FILE, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=OUTPUT_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    groups = defaultdict(lambda: {"count": 0, "out": Decimal(0), "in": Decimal(0), "accounts": set(), "example": ""})
    for r in rows:
        if r["counterparty"]:
            continue
        g = groups[unmatched_key(r["description"])]
        g["count"] += 1
        amount = Decimal(r["amount"])
        if amount < 0:
            g["out"] += amount
        else:
            g["in"] += amount
        g["accounts"].add(r["account"])
        g["example"] = g["example"] or r["description"]
    ordered = sorted(groups.items(), key=lambda kv: (-kv[1]["count"], kv[0]))
    with open(UNMATCHED_FILE, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(UNMATCHED_COLUMNS)
        for key, g in ordered:
            writer.writerow([key, g["count"], f"{g['out']:.2f}", f"{g['in']:.2f}", " ".join(sorted(g["accounts"])), g["example"]])

    matched = sum(1 for r in rows if r["counterparty"])
    log(f"Rules: {len(rules)}; transactions: {len(rows)}; named: {matched}; unmatched: {len(rows) - matched} "
          f"in {len(groups)} description groups")
    stale = [r["pattern"] + (f" (account {r['account']})" if r["account"] else "") for r in rules
             if used[(r["pattern"], r["account"])] == 0]
    if stale:
        log(f"WARNING rules matching nothing: {stale}")
    log(f"Wrote {OUTPUT_FILE.relative_to(ROOT)} and {UNMATCHED_FILE.relative_to(ROOT)}")
    log.write(LOG_FILE)


if __name__ == "__main__":
    try:
        main()
    except StageError as error:
        log(f"ERROR: {error}")          # the tracked log then says the last run failed, not a stale verdict
        log.write(LOG_FILE)
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)
