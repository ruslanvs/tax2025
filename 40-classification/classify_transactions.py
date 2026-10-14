#!/usr/bin/env python3
"""Stage 3: give every transaction a class for the tax return.

Reads ../30-counterparties/transactions-by-counterparty.csv and two hand-maintained
files next to this script:

- manual-classes.csv                the closed list of classes (class, kind, category,
                                    subcategory, form, note); any other class is an error.
- manual-classification-rules.csv   the rules. Every rule has the same shape: a set of
                                    predicates, all optional but at least one required, plus
                                    the class, the business shares and a note.

    Predicates: counterparty (exact stage 2 name), pattern (regex on the description),
    account (regex on the account folder), direction (in/out), tx_id (one transaction).
    A rule matches a row when all its predicates hold.

    One principle decides between matching rules: THE MOST SPECIFIC RULE WINS, where
    specificity is the number of predicates set, and tx_id outranks everything. Among
    equally specific rules, one that names a counterparty wins outright over one that
    does not; rules still tied after that must agree on class and shares, otherwise the
    run stops.

    So: "Chipotle -> not-relevant" (1) is the everyday default; "Stripe, direction=in ->
    income" (2) refines it for deposits; a tx_id rule decides one transaction regardless
    of what else would apply. A rule with only pattern / account / direction predicates is
    legal and is tested against every row; note that such a rule with two predicates
    outranks every one-predicate counterparty default it happens to match.

    Business and business-income classes carry the Ruslan/Elisa business shares (0..1,
    together at most 1; the remainder is personal); other classes must leave them blank.
    A rule whose note starts with "TODO" is a provisional decision.

Writes, next to this script:

- classified-transactions.csv     stage 2 review columns (minus the stage 2 rule) + class,
                                  shares and class_rule (the winning rule, rendered as its
                                  predicates with values,
                                  e.g. "counterparty=Stripe direction=in"; long patterns are
                                  cut to a searchable prefix), sorted for review: unreviewed
                                  rows first, then `unclear`, then the tax-relevant classes
                                  grouped by class, then `not-relevant`, then `exclude`;
                                  within a group by counterparty, then in stage 2 order.
- classified-transactions-by-date.csv  the same rows and columns sorted by date, then
                                  counterparty, then stage 1 order (owner, account, the
                                  bank's intra-day order): spending best judged next to
                                  its neighbours of the same days, such as trips.
- unreviewed-counterparties.csv   counterparties with rows that have no class yet, biggest
                                  first.

A rule that never wins a row is a warning (stale, or fully shadowed by more specific rules).
A tx_id rule that never wins, or a tx_id not in the data, is an error: a decision about one
transaction would otherwise silently stop applying. One transaction may have one tx_id rule.

The last line of the run says whether classification is OPEN (unreviewed or unclear rows,
TODO notes or warnings remain) or COMPLETE.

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
OUTPUT_FILE = STAGE_DIR / "classified-transactions.csv"
BY_DATE_FILE = STAGE_DIR / "classified-transactions-by-date.csv"
UNREVIEWED_FILE = STAGE_DIR / "unreviewed-counterparties.csv"

CLASS_COLUMNS = ["class", "kind", "category", "subcategory", "form", "note"]
PREDICATES = ["counterparty", "pattern", "account", "direction", "tx_id"]
RULE_COLUMNS = PREDICATES + ["class", "ruslan_share", "elisa_share", "note"]
UNREVIEWED_COLUMNS = ["counterparty", "count", "total_out", "total_in", "accounts"]
OUTPUT_COLUMNS = ["counterparty", "class", "description", "amount", "date", "account", "owner", "direction",
                  "ruslan_share", "elisa_share", "class_rule", "tx_id"]

KINDS = ["business", "business-income", "income", "payment", "deduction", "exclude", "not-relevant", "unclear"]
SHARE_KINDS = {"business", "business-income"}           # classes that need a Ruslan/Elisa split
TAX_RELEVANT_KINDS = {"business", "business-income", "income", "payment", "deduction"}
STATE_ORDER = {"unreviewed": 0, "unclear": 1, "relevant": 2, "not-relevant": 3, "exclude": 4}
TX_ID_WEIGHT = 100                                      # a tx_id predicate outranks any combination of others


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


def compile_optional(text, where, what):
    if not text:
        return None
    try:
        return re.compile(text, re.IGNORECASE)
    except re.error as error:
        raise StageError(f"{where}: bad {what} regular expression: {error}")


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
    if value.is_nan() or not 0 <= value <= 1:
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


def load_rules(classes):
    rules, seen = [], set()
    for line, row in read_table(RULES_FILE, RULE_COLUMNS):
        where = f"{RULES_FILE.name} line {line}"
        predicates = [p for p in PREDICATES if row[p]]
        if not row["class"] or not predicates:
            raise StageError(f"{where}: a class and at least one predicate are required")
        if row["class"] not in classes:
            raise StageError(f"{where}: unknown class {row['class']!r}; add it to {CLASSES_FILE.name} first")
        if row["direction"] not in ("", "in", "out"):
            raise StageError(f"{where}: direction must be empty, 'in' or 'out'")
        key = tuple(row[p].casefold() if p in ("pattern", "account") else row[p] for p in PREDICATES)
        if key in seen:
            raise StageError(f"{where}: duplicate rule")
        seen.add(key)
        if row["tx_id"] and any(r["tx_id"] == row["tx_id"] for r in rules):
            raise StageError(f"{where}: a second rule for tx_id {row['tx_id']}; one transaction, one decision")
        ruslan, elisa = check_shares(row, classes, where)
        rules.append({
            "line": line, "class": row["class"], "ruslan_share": ruslan, "elisa_share": elisa,
            **{p: row[p] for p in PREDICATES},
            "pattern_re": compile_optional(row["pattern"], where, "pattern"),
            "account_re": compile_optional(row["account"], where, "account"),
            "predicates": predicates,
            "specificity": len(predicates) + (TX_ID_WEIGHT if row["tx_id"] else 0),
            "hits": 0,
            "todo": row["note"].upper().startswith("TODO"),
        })
    # candidates per row: by counterparty, by tx_id, plus rules keyed on neither
    index = {"counterparty": defaultdict(list), "tx_id": defaultdict(list), "global": []}
    for rule in rules:
        if rule["counterparty"]:
            index["counterparty"][rule["counterparty"]].append(rule)
        elif rule["tx_id"]:
            index["tx_id"][rule["tx_id"]].append(rule)
        else:
            index["global"].append(rule)
    return rules, index


def rule_matches(rule, row):
    if rule["counterparty"] and rule["counterparty"] != row["counterparty"]:
        return False
    if rule["tx_id"] and rule["tx_id"] != row["tx_id"]:
        return False
    if rule["direction"] and rule["direction"] != row["direction"]:
        return False
    if rule["account_re"] and not rule["account_re"].search(row["account"]):
        return False
    if rule["pattern_re"] and not rule["pattern_re"].search(row["description"]):
        return False
    return True


def pick_rule(row, index):
    """The most specific matching rule; a counterparty rule wins ties; remaining ties must agree."""
    candidates = index["counterparty"].get(row["counterparty"], []) + index["tx_id"].get(row["tx_id"], []) + index["global"]
    matches = [r for r in candidates if rule_matches(r, row)]
    if not matches:
        return None
    best = max((r["specificity"], bool(r["counterparty"])) for r in matches)
    top = [r for r in matches if (r["specificity"], bool(r["counterparty"])) == best]
    if len({(r["class"], r["ruslan_share"], r["elisa_share"]) for r in top}) > 1:
        detail = ", ".join(f"line {r['line']} -> {r['class']} {r['ruslan_share']}/{r['elisa_share']}" for r in top)
        raise StageError(f"tx {row['tx_id']} ({row['description']!r}) matches equally specific rules that disagree: {detail}")
    top[0]["hits"] += 1
    return top[0]


def describe(rule):
    """The rule as its predicates with values; long patterns are shortened."""
    parts = []
    for p in rule["predicates"]:
        value = rule[p]
        if p in ("pattern", "account") and len(value) > 24:   # keep a searchable prefix
            value = value[:21] + "..."
        parts.append(f"{p}={value}")
    return " ".join(parts)


def write_rows(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=OUTPUT_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def state_of(row, classes):
    if not row["class"]:
        return "unreviewed"
    kind = classes[row["class"]]["kind"]
    return "relevant" if kind in TAX_RELEVANT_KINDS else kind


def main():
    classes = load_classes()
    rules, index = load_rules(classes)
    if not INPUT_FILE.exists():
        raise StageError(f"{INPUT_FILE.relative_to(ROOT)} not found; run stage 2 first")
    with open(INPUT_FILE, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        rows = list(reader)
    if not reader.fieldnames:
        raise StageError(f"{INPUT_FILE.relative_to(ROOT)} is empty")
    needed = [c for c in OUTPUT_COLUMNS if c not in reader.fieldnames
              and c not in ("class", "ruslan_share", "elisa_share", "class_rule")]
    if needed:
        raise StageError(f"stage 2 output lacks columns {needed}")
    ids = {r["tx_id"] for r in rows}
    unknown = sorted(r["tx_id"] for r in rules if r["tx_id"] and r["tx_id"] not in ids)
    if unknown:
        raise StageError(f"{RULES_FILE.name}: tx_ids not in the data: {unknown}")

    for position, row in enumerate(rows):
        row["_position"] = position
        rule = pick_rule(row, index)
        row["class"] = rule["class"] if rule else ""
        row["ruslan_share"] = rule["ruslan_share"] if rule else ""
        row["elisa_share"] = rule["elisa_share"] if rule else ""
        row["class_rule"] = describe(rule) if rule else ""
        row["_state"] = state_of(row, classes)

    rows.sort(key=lambda r: (STATE_ORDER[r["_state"]], r["class"] if r["_state"] == "relevant" else "",
                             r["counterparty"].casefold(), r["counterparty"], r["_position"]))
    write_rows(OUTPUT_FILE, rows)
    by_date = lambda r: (r["date"], r["counterparty"].casefold(), r["counterparty"], r["_position"])
    write_rows(BY_DATE_FILE, sorted(rows, key=by_date))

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
    print(f"Classes: {len(classes)}; rules: {len(rules)}; transactions: {len(rows)}")
    print("  " + "; ".join(f"{state}: {counts[state]}" for state in STATE_ORDER))

    warnings = 0
    stale_names = sorted({r["counterparty"] for r in rules if r["counterparty"]} - {r["counterparty"] for r in rows})
    if stale_names:
        warnings += 1
        print(f"WARNING rules for counterparties not in the data: {stale_names}")
    dead_tx = [f"line {r['line']}" for r in rules if r["tx_id"] and r["hits"] == 0]
    if dead_tx:
        raise StageError(f"{RULES_FILE.name}: tx_id rules that no longer apply (other predicates changed?): {dead_tx}")
    stale_rules = [f"line {r['line']}" for r in rules if r["hits"] == 0 and r["counterparty"] not in stale_names]
    if stale_rules:
        warnings += 1
        print(f"WARNING rules that never win a row: {stale_rules}")
    todo = [f"line {r['line']}" for r in rules if r["todo"]]
    if todo:
        print(f"TODO notes: {len(todo)} rules {todo}")
    print(f"Wrote {OUTPUT_FILE.relative_to(ROOT)}, {BY_DATE_FILE.relative_to(ROOT)} and {UNREVIEWED_FILE.relative_to(ROOT)}")
    open_items = counts["unreviewed"] + counts["unclear"] + len(todo) + warnings
    if open_items:
        print(f"Classification OPEN: {counts['unreviewed']} unreviewed rows, {counts['unclear']} unclear rows, "
              f"{len(todo)} TODO notes, {warnings} warnings")
    else:
        print("Classification COMPLETE: nothing unreviewed, nothing unclear, no TODO notes, no warnings")


if __name__ == "__main__":
    try:
        main()
    except StageError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)
