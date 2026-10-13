#!/usr/bin/env python3
"""Stage 3: give every transaction a class for the tax return.

Reads ../30-counterparties/transactions-by-counterparty.csv and three
hand-maintained files next to this script:

- manual-classes.csv                the closed list of classes (class, kind, category,
                                    subcategory, form, note); any other class is an error.
- manual-classification-rules.csv   counterparty -> class. A rule with no pattern, account
                                    or direction is the counterparty's default; a rule with
                                    any of them is a refinement that overrides the default.
                                    Two refinements matching one row with different results
                                    is an error. Business classes carry the Ruslan/Elisa
                                    business shares; other classes must leave them blank.
- manual-overrides.csv              tx_id -> class for single transactions; wins over rules.
                                    An unknown tx_id is an error (the data changed).

Writes, next to this script:

- classified-transactions.csv   the stage 2 review columns plus class, shares and where
                                the class came from, sorted for review: unreviewed rows
                                first, then `unclear`, then the tax-relevant classes
                                (grouped by class), then `not-relevant`, then `exclude`;
                                within a group by counterparty, then in stage 2 order.
- unreviewed-counterparties.csv counterparties with rows that have no class yet, biggest
                                first, to drive the next batch of rules.

Review state: blank class = not yet reviewed; `unclear` = looked at, question open (in the
rule note); a rule or override whose note starts with "TODO" = decided provisionally, still
to confirm; everything else = decided. The last line of the run says whether classification
is OPEN (any of the three remain, or a warning fired) or COMPLETE.

Usage: python3 40-classification/classify_transactions.py
"""

import csv
import re
import sys
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

STAGE_DIR = Path(__file__).resolve().parent
ROOT = STAGE_DIR.parent
INPUT_FILE = ROOT / "30-counterparties" / "transactions-by-counterparty.csv"
CLASSES_FILE = STAGE_DIR / "manual-classes.csv"
RULES_FILE = STAGE_DIR / "manual-classification-rules.csv"
OVERRIDES_FILE = STAGE_DIR / "manual-overrides.csv"
OUTPUT_FILE = STAGE_DIR / "classified-transactions.csv"
UNREVIEWED_FILE = STAGE_DIR / "unreviewed-counterparties.csv"

CLASS_COLUMNS = ["class", "kind", "category", "subcategory", "form", "note"]
RULE_COLUMNS = ["counterparty", "pattern", "account", "direction", "class", "ruslan_share", "elisa_share", "note"]
OVERRIDE_COLUMNS = ["tx_id", "class", "ruslan_share", "elisa_share", "note"]
UNREVIEWED_COLUMNS = ["counterparty", "count", "total_out", "total_in", "accounts"]
OUTPUT_COLUMNS = ["counterparty", "class", "description", "amount", "date", "account", "owner", "direction",
                  "ruslan_share", "elisa_share", "class_source", "counterparty_rule", "tx_id"]

KINDS = ["business", "business-income", "income", "payment", "deduction", "exclude", "not-relevant", "unclear"]
SHARE_KINDS = {"business", "business-income"}           # classes that need a Ruslan/Elisa split
TAX_RELEVANT_KINDS = {"business", "business-income", "income", "payment", "deduction"}
STATE_ORDER = {"unreviewed": 0, "unclear": 1, "relevant": 2, "not-relevant": 3, "exclude": 4}


class StageError(Exception):
    pass


def read_table(path, columns):
    if not path.exists():
        raise StageError(f"missing {path.relative_to(ROOT)}")
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != columns:
            raise StageError(f"{path.name}: columns must be {columns}, got {reader.fieldnames}")
        return [(reader.line_num, {k: (v or "").strip() for k, v in row.items()}) for row in reader]


def load_classes():
    classes = {}
    for line, row in read_table(CLASSES_FILE, CLASS_COLUMNS):
        if not row["class"]:
            raise StageError(f"{CLASSES_FILE.name} line {line}: class is required")
        if row["class"] in classes:
            raise StageError(f"{CLASSES_FILE.name} line {line}: duplicate class {row['class']!r}")
        if row["kind"] not in KINDS:
            raise StageError(f"{CLASSES_FILE.name} line {line}: kind must be one of {KINDS}, got {row['kind']!r}")
        classes[row["class"]] = row
    return classes


def parse_share(text, where):
    if text == "":
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise StageError(f"{where}: share {text!r} is not a number")
    if not 0 <= value <= 1:
        raise StageError(f"{where}: share {text!r} must be between 0 and 1")
    return value


def check_shares(row, classes, where):
    """Validate the shares against the class kind; return them normalised as strings."""
    kind = classes[row["class"]]["kind"]
    ruslan = parse_share(row["ruslan_share"], where)
    elisa = parse_share(row["elisa_share"], where)
    if kind in SHARE_KINDS:
        total = (ruslan or 0) + (elisa or 0)
        if total <= 0:
            raise StageError(f"{where}: class {row['class']!r} ({kind}) needs a Ruslan and/or Elisa share")
        if total > 1:
            raise StageError(f"{where}: shares add up to {total}, more than 1")
    elif ruslan is not None or elisa is not None:
        raise StageError(f"{where}: class {row['class']!r} ({kind}) must not have shares")

    def fmt(value):
        return "" if value is None else format(value.normalize(), "f")
    return fmt(ruslan), fmt(elisa)


def compile_optional(text, where, what):
    if not text:
        return None
    try:
        return re.compile(text, re.IGNORECASE)
    except re.error as error:
        raise StageError(f"{where}: bad {what} regular expression: {error}")


def load_rules(classes):
    rules, seen = [], set()
    for line, row in read_table(RULES_FILE, RULE_COLUMNS):
        where = f"{RULES_FILE.name} line {line}"
        if not row["counterparty"] or not row["class"]:
            raise StageError(f"{where}: counterparty and class are required")
        if row["class"] not in classes:
            raise StageError(f"{where}: unknown class {row['class']!r}; add it to {CLASSES_FILE.name} first")
        if row["direction"] not in ("", "in", "out"):
            raise StageError(f"{where}: direction must be empty, 'in' or 'out'")
        key = (row["counterparty"], row["pattern"].casefold(), row["account"].casefold(), row["direction"])
        if key in seen:
            raise StageError(f"{where}: duplicate rule for {row['counterparty']!r}")
        seen.add(key)
        ruslan, elisa = check_shares(row, classes, where)
        rules.append({
            "line": line, "counterparty": row["counterparty"], "class": row["class"],
            "pattern": row["pattern"], "account": row["account"], "direction": row["direction"],
            "pattern_re": compile_optional(row["pattern"], where, "pattern"),
            "account_re": compile_optional(row["account"], where, "account"),
            "refined": bool(row["pattern"] or row["account"] or row["direction"]),
            "ruslan_share": ruslan, "elisa_share": elisa, "hits": 0,
            "todo": row["note"].upper().startswith("TODO"),
        })
    by_counterparty = defaultdict(list)
    for rule in rules:
        by_counterparty[rule["counterparty"]].append(rule)
    for name, group in by_counterparty.items():
        if sum(1 for r in group if not r["refined"]) > 1:
            raise StageError(f"{RULES_FILE.name}: {name!r} has more than one default rule")
    return rules, by_counterparty


def load_overrides(classes):
    overrides = {}
    for line, row in read_table(OVERRIDES_FILE, OVERRIDE_COLUMNS):
        where = f"{OVERRIDES_FILE.name} line {line}"
        if not row["tx_id"] or not row["class"]:
            raise StageError(f"{where}: tx_id and class are required")
        if row["tx_id"] in overrides:
            raise StageError(f"{where}: duplicate override for {row['tx_id']}")
        if row["class"] not in classes:
            raise StageError(f"{where}: unknown class {row['class']!r}")
        ruslan, elisa = check_shares(row, classes, where)
        overrides[row["tx_id"]] = {"class": row["class"], "ruslan_share": ruslan, "elisa_share": elisa, "line": line,
                                   "todo": row["note"].upper().startswith("TODO")}
    return overrides


def rule_matches(rule, row):
    if rule["direction"] and rule["direction"] != row["direction"]:
        return False
    if rule["account_re"] and not rule["account_re"].search(row["account"]):
        return False
    if rule["pattern_re"] and not rule["pattern_re"].search(row["description"]):
        return False
    return True


def pick_rule(row, by_counterparty):
    candidates = by_counterparty.get(row["counterparty"], [])
    refined = [r for r in candidates if r["refined"] and rule_matches(r, row)]
    outcomes = {(r["class"], r["ruslan_share"], r["elisa_share"]) for r in refined}
    if len(outcomes) > 1:
        detail = ", ".join(f"line {r['line']} -> {r['class']}" for r in refined)
        raise StageError(f"tx {row['tx_id']} ({row['description']!r}) matches conflicting refinements: {detail}")
    if refined:
        return refined[0]
    defaults = [r for r in candidates if not r["refined"]]
    return defaults[0] if defaults else None


def state_of(row, classes):
    if not row["class"]:
        return "unreviewed"
    kind = classes[row["class"]]["kind"]
    return "relevant" if kind in TAX_RELEVANT_KINDS else kind


def main():
    classes = load_classes()
    rules, by_counterparty = load_rules(classes)
    overrides = load_overrides(classes)
    if not INPUT_FILE.exists():
        raise StageError(f"{INPUT_FILE.relative_to(ROOT)} not found; run stage 2 first")
    with open(INPUT_FILE, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        rows = list(reader)
    needed = [c for c in OUTPUT_COLUMNS if c not in reader.fieldnames
              and c not in ("class", "ruslan_share", "elisa_share", "class_source")]
    if needed:
        raise StageError(f"stage 2 output lacks columns {needed}")

    ids = {r["tx_id"] for r in rows}
    unknown = sorted(t for t in overrides if t not in ids)
    if unknown:
        raise StageError(f"{OVERRIDES_FILE.name}: tx_ids not in the data: {unknown}")

    for position, row in enumerate(rows):
        row["_position"] = position
        row["class"] = row["ruslan_share"] = row["elisa_share"] = row["class_source"] = ""
        override = overrides.get(row["tx_id"])
        rule = pick_rule(row, by_counterparty) if row["counterparty"] else None
        if rule:
            rule["hits"] += 1
        if override:
            row["class"], row["ruslan_share"], row["elisa_share"] = override["class"], override["ruslan_share"], override["elisa_share"]
            row["class_source"] = "override"
        elif rule:
            row["class"], row["ruslan_share"], row["elisa_share"] = rule["class"], rule["ruslan_share"], rule["elisa_share"]
            row["class_source"] = "rule" + (f" {rule['pattern']}|{rule['account']}|{rule['direction']}" if rule["refined"] else "")
        row["_state"] = state_of(row, classes)

    rows.sort(key=lambda r: (STATE_ORDER[r["_state"]], r["class"] if r["_state"] == "relevant" else "",
                             r["counterparty"].casefold(), r["counterparty"], r["_position"]))
    with open(OUTPUT_FILE, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=OUTPUT_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    groups = defaultdict(lambda: {"count": 0, "out": Decimal(0), "in": Decimal(0), "accounts": set()})
    for r in rows:
        if r["_state"] != "unreviewed":
            continue
        g = groups[r["counterparty"]]
        amount = Decimal(r["amount"])
        g["count"] += 1
        g["out" if amount < 0 else "in"] += amount
        g["accounts"].add(r["account"])
    with open(UNREVIEWED_FILE, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(UNREVIEWED_COLUMNS)
        for name, g in sorted(groups.items(), key=lambda kv: (-kv[1]["count"], kv[0].casefold())):
            writer.writerow([name, g["count"], f"{g['out']:.2f}", f"{g['in']:.2f}", " ".join(sorted(g["accounts"]))])

    counts = defaultdict(int)
    for r in rows:
        counts[r["_state"]] += 1
    print(f"Classes: {len(classes)}; rules: {len(rules)}; overrides: {len(overrides)}; transactions: {len(rows)}")
    print("  " + "; ".join(f"{state}: {counts[state]}" for state in STATE_ORDER))
    warnings = 0
    stale_names = sorted({r["counterparty"] for r in rules} - {r["counterparty"] for r in rows})
    if stale_names:
        warnings += 1
        print(f"WARNING rules for counterparties not in the data: {stale_names}")
    stale_rules = [f"line {r['line']}" for r in rules if r["hits"] == 0 and r["counterparty"] not in stale_names]
    if stale_rules:
        warnings += 1
        print(f"WARNING rules matching nothing: {stale_rules}")
    todo_rules = [f"line {r['line']}" for r in rules if r["todo"]]
    todo_overrides = [f"line {o['line']}" for o in overrides.values() if o["todo"]]
    if todo_rules or todo_overrides:
        print(f"TODO notes: {len(todo_rules)} rules {todo_rules}, {len(todo_overrides)} overrides {todo_overrides}")
    print(f"Wrote {OUTPUT_FILE.relative_to(ROOT)} and {UNREVIEWED_FILE.relative_to(ROOT)}")
    open_items = counts["unreviewed"] + counts["unclear"] + len(todo_rules) + len(todo_overrides) + warnings
    if open_items:
        print(f"Classification OPEN: {counts['unreviewed']} unreviewed rows, {counts['unclear']} unclear rows, "
              f"{len(todo_rules) + len(todo_overrides)} TODO notes, {warnings} warnings")
    else:
        print("Classification COMPLETE: nothing unreviewed, nothing unclear, no TODO notes, no warnings")


if __name__ == "__main__":
    try:
        main()
    except StageError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)
