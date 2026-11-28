#!/usr/bin/env python3
"""Stage 40: give every transaction a class for the tax return.

Reads ../30-counterparties/transactions-by-counterparty.csv and two hand-maintained
files next to this script:

- manual-classes.csv                the closed list of classes (class, kind, category,
                                    subcategory, form, receipt_from, note); any other class
                                    is an error. receipt_from is the amount from which the
                                    class expects a receipt (blank = never).
- manual-classification-rules.csv   the rules. Every rule has the same shape: a set of
                                    predicates, all optional but at least one required, plus
                                    the class, each person's business formula and a note.

    Predicates: counterparty (exact stage 30 name), pattern (regex on the description),
    account (regex on the account folder), direction (in/out), tx_id (one transaction).
    A rule matches a row when all its predicates hold.

    One principle decides between matching rules: THE MOST SPECIFIC RULE WINS, where
    specificity is the number of predicates set, and tx_id outranks everything. Among
    equally specific rules, one that names a counterparty wins outright over one that
    does not; rules still tied after that must agree on class and formulas, otherwise the
    run stops.

    So: "Chipotle -> not-relevant" (1) is the everyday default; "Stripe, direction=in ->
    income" (2) refines it for deposits; a tx_id rule decides one transaction regardless
    of what else would apply. A rule with only pattern / account / direction predicates is
    legal and is tested against every row; note that such a rule with two predicates
    outranks every one-predicate counterparty default it happens to match.

    Business and business-income classes carry each person's business amount as a formula
    over the transaction's absolute amount: "=amount*0.5", "=amount*0.1261", or absolute
    dollars from a receipt such as "=(179.99+120.00+119.99)*1.0775" (allowed only on a
    tx_id rule, since it would otherwise hit every row of a vendor). Numbers, amount,
    + - * / and parentheses, nothing else; evaluated in Decimal. The results, positive and
    together at most the amount, are written per row as ruslan_amount / elisa_amount;
    other classes must leave these cells blank.
    A deduction class may carry a deductible_formula in the same grammar, the deductible
    part of the line ("=75": the vehicle license fee inside a $327 registration); blank
    means the whole amount. Its result, from 0 (kept for the record, nothing deductible)
    to the amount, is written per
    row as deductible_amount for every row of a deduction class; other classes must leave
    the cell blank.
    A rule whose note starts with "TODO" is a provisional decision.

- manual-receipts.csv               receipts paired with transactions, one row per
                                    (receipt, transaction): receipt (path under 10-sources),
                                    date (the date the receipt states, the sender's local day
                                    for an email; the file name prefix is the UTC day and may
                                    differ by one), vendor, amount (what the receipt says was
                                    paid, in USD; blank when it states none), item, tx_id
                                    (blank = no bank line) and note. A receipt may pair with
                                    several transactions (one row each) and a transaction may
                                    have several receipts. The file must exist, the tx_id
                                    must be in the data, amount must equal the transaction's
                                    unless the note starts with "amount differs:", and the
                                    transaction must be dated within RECEIPT_WINDOW days of
                                    the receipt unless the note starts with "date differs:";
                                    either prefix is itself an error when nothing differs. A
                                    row without tx_id needs a note saying why. A listed file
                                    whose bytes equal an attachment of a listed .eml is an
                                    error: the email is the source of record, drop the copy.
                                    Every file under a receipts/ or donation-receipts/ folder
                                    (CSV files and dotfiles aside) must have a row.
- manual-notes.csv                  tx_id, receipt, note: free-form notes for the record on a
                                    transaction and/or a receipt file (at least one of the
                                    two, which must exist). One note per thing: a transaction
                                    with a tx_id rule is annotated in that rule's note, any
                                    other transaction or a receipt file here; a
                                    manual-receipts.csv row says only what the pairing needs.
- manual-links.csv                  tx_id, related_to, relation, note: a transaction that
                                    belongs to another one and takes its class from it.
                                    "fee-of": a bank fee for that transaction, within -3..7
                                    days on the same account, becomes biz-other-bank-fees
                                    with the parent's formulas when the parent is business,
                                    the parent's class when that is unclear or not reviewed,
                                    otherwise not-relevant. "refund-of": money
                                    back, at most the purchase, within 180 days on the same
                                    account, takes the purchase's class and formulas.
                                    "part-of": an add-on charge for the related purchase (a
                                    seat or bag fee, hotel incidentals), the same way as the
                                    purchase, within -3..30 days on the same account, takes
                                    its class and formulas too. A linked
                                    transaction is not matched against the rules (a tx_id
                                    rule for it is an error) and cannot itself be a parent.

Writes, next to this script:

- classified-transactions.csv     stage 30 review columns (minus the stage 30 rule) + class,
                                  the share formulas, ruslan_amount / elisa_amount (their
                                  results), deductible_formula / deductible_amount (the
                                  deductible part of a deduction row) and class_rule (the winning rule, rendered as its
                                  predicates with values,
                                  e.g. "counterparty=Stripe direction=in"; long patterns are
                                  cut to a searchable prefix), sorted for review: unreviewed
                                  rows first, then `unclear`, then the tax-relevant classes
                                  grouped by class, then `not-relevant`, then `exclude`;
                                  within a group by counterparty, then in stage 30 order.
- classified-transactions-by-date.csv  the same rows and columns sorted by date, then
                                  counterparty, then stage 20 order (owner, account, the
                                  bank's intra-day order): spending best judged next to
                                  its neighbours of the same days, such as trips.
- unreviewed-counterparties.csv   counterparties with rows that have no class yet, biggest
                                  first.
- receipts.csv                    every manual-receipts row, paired or not, with its
                                  transaction's date, counterparty, amount, account and class
                                  beside it when there is one; rows without a transaction
                                  first, then by date.
- relevant-without-receipt.csv    tax-relevant transactions that no receipt names and whose
                                  class expects one at that amount (manual-classes.csv
                                  `receipt_from`: the amount from which a receipt is expected,
                                  blank = never, e.g. 75 for most business expenses after the
                                  IRS $75 rule, 0 for lodging and medical, 250 for donations;
                                  below it the bank line is evidence enough). Sorted by class
                                  in list order, then by the counterparty's total descending,
                                  then by date, so one vendor's missing receipts sit together.

Both classified outputs carry a `receipt` column listing the receipts paired with the row
and a `notes` column with the winning tx_id rule's note (a decided transaction's one note,
kept with its formula), then its manual-links.csv note, then the manual-notes.csv notes on it, several separated by
" | "; receipts.csv carries the notes on each file the same way.
Receipts never change a class; they are evidence, and a decision taken because of one is a
tx_id rule whose note cites it. Not having a receipt disqualifies nothing.

A rule that never wins a row is a warning (stale, or fully shadowed by more specific rules).
A tx_id rule that never wins, or a tx_id not in the data, is an error: a decision about one
transaction would otherwise silently stop applying. One transaction may have one tx_id rule.

The last line of the run says whether classification is OPEN (unreviewed or unclear rows,
TODO notes or warnings remain) or COMPLETE.

Usage: python3 40-classification/classify_transactions.py
"""

import ast
import csv
import email
import hashlib
import re
import sys
import unicodedata
from email import policy
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

STAGE_DIR = Path(__file__).resolve().parent
ROOT = STAGE_DIR.parent
INPUT_FILE = ROOT / "30-counterparties" / "transactions-by-counterparty.csv"
CLASSES_FILE = STAGE_DIR / "manual-classes.csv"
RULES_FILE = STAGE_DIR / "manual-classification-rules.csv"
OUTPUT_FILE = STAGE_DIR / "classified-transactions.csv"
BY_DATE_FILE = STAGE_DIR / "classified-transactions-by-date.csv"
UNREVIEWED_FILE = STAGE_DIR / "unreviewed-counterparties.csv"
RECEIPTS_FILE = STAGE_DIR / "manual-receipts.csv"
RECEIPTS_OUT_FILE = STAGE_DIR / "receipts.csv"
WITHOUT_RECEIPT_FILE = STAGE_DIR / "relevant-without-receipt.csv"
NOTES_FILE = STAGE_DIR / "manual-notes.csv"
LINKS_FILE = STAGE_DIR / "manual-links.csv"
SOURCES_DIR = ROOT / "10-sources"

CLASS_COLUMNS = ["class", "kind", "category", "subcategory", "form", "receipt_from", "note"]
PREDICATES = ["counterparty", "pattern", "account", "direction", "tx_id"]
RULE_COLUMNS = PREDICATES + ["class", "ruslan_formula", "elisa_formula", "deductible_formula", "note"]
UNREVIEWED_COLUMNS = ["counterparty", "count", "total_out", "total_in", "accounts"]
RECEIPT_COLUMNS = ["receipt", "date", "vendor", "amount", "item", "tx_id", "note"]
RECEIPTS_OUT_COLUMNS = RECEIPT_COLUMNS + ["tx_date", "tx_counterparty", "tx_amount", "tx_account", "tx_class", "notes"]
NOTE_COLUMNS = ["tx_id", "receipt", "note"]
LINK_COLUMNS = ["tx_id", "related_to", "relation", "note"]
RELATIONS = {"fee-of": (-3, 7), "refund-of": (0, 180), "part-of": (-3, 30)}   # days from the related transaction to this one
FEE_CLASS = "biz-other-bank-fees"
AMOUNT_DIFFERS = "amount differs:"
DATE_DIFFERS = "date differs:"
RECEIPT_WINDOW = (-10, 40)                              # days from receipt date to transaction date
OUTPUT_COLUMNS = ["counterparty", "class", "description", "amount", "date", "account", "owner", "direction",
                  "ruslan_formula", "elisa_formula", "ruslan_amount", "elisa_amount", "deductible_formula", "deductible_amount",
                  "class_rule", "tx_id", "receipt", "notes"]
FORMULA_CELLS = ["ruslan_formula", "elisa_formula", "deductible_formula"]

KINDS = ["business", "business-income", "income", "payment", "deduction", "exclude", "not-relevant", "unclear"]
SHARE_KINDS = {"business", "business-income"}           # classes that need a Ruslan/Elisa split
PEOPLE = ["ruslan", "elisa"]
AMOUNT_PLACES = Decimal("0.000001")                      # filed amounts are written to 6 places; stage 50 rounds once per group
FORMULA_NODES = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.USub, ast.Load)
TAX_RELEVANT_KINDS = {"business", "business-income", "income", "payment", "deduction"}
STATE_ORDER = {"unreviewed": 0, "unclear": 1, "relevant": 2, "not-relevant": 3, "exclude": 4}
TX_ID_WEIGHT = 100                                      # a tx_id predicate outranks any combination of others


LOG_FILE = STAGE_DIR / "classification.log"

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


def read_table(path, columns):
    if not path.exists():
        raise StageError(f"missing {path.relative_to(ROOT)}")
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != columns:
            raise StageError(f"{path.name}: columns must be {columns}, got {reader.fieldnames}")
        rows = []
        for row in reader:
            if None in row:
                raise StageError(f"{path.name} line {reader.line_num}: more fields than columns (a comma in an unquoted cell?)")
            if None in row.values():
                raise StageError(f"{path.name} line {reader.line_num}: fewer fields than columns")
            if any("\n" in (v or "") for v in row.values()):
                raise StageError(f"{path.name} line {reader.line_num}: a cell spans several lines; keep every cell on one line")
            rows.append((reader.line_num, {k: (v or "").strip() for k, v in row.items()}))
        return rows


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
        if row["receipt_from"] and not re.fullmatch(r"\d+(\.\d\d)?", row["receipt_from"]):
            raise StageError(f"{CLASSES_FILE.name} line {line}: receipt_from must be an amount or blank, got {row['receipt_from']!r}")
        row["_order"] = len(classes)
        classes[row["class"]] = row
    return classes


def needs_receipt(row, classes):
    """True when the class expects a receipt from this amount on (blank receipt_from = never; the amount
    paid counts, not its deductible part, but a deduction row with nothing deductible expects none)."""
    threshold = classes[row["class"]]["receipt_from"] if row["class"] else ""
    return bool(threshold) and abs(Decimal(row["amount"])) >= Decimal(threshold) and row["deductible_amount"] != "0"


def parse_formula(text, where):
    """Compile a formula cell: "=" then an expression over `amount` with numbers, + - * / and
    parentheses. Returns (tree, uses_amount); None for a blank cell."""
    if text == "":
        return None
    if not text.startswith("="):
        raise StageError(f"{where}: formula {text!r} must start with '=', e.g. =amount*0.5")
    if not re.fullmatch(r"[\d\s.+\-*/()]*", text[1:].replace("amount", "")):   # no hex, exponents, _ or comments
        raise StageError(f"{where}: formula {text!r} may only use numbers, amount, + - * / and parentheses")
    try:
        tree = ast.parse(text[1:].strip(), mode="eval")
    except SyntaxError as error:
        raise StageError(f"{where}: cannot parse formula {text!r}: {error.msg}")
    uses_amount = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == "amount":
            uses_amount = True
        elif isinstance(node, ast.Constant) and type(node.value) in (int, float):
            pass
        elif not isinstance(node, FORMULA_NODES):
            raise StageError(f"{where}: formula {text!r} may only use numbers, amount, + - * / and parentheses")
    return tree, uses_amount


def evaluate(node, amount):
    """Evaluate a parsed formula in Decimal for one transaction's absolute amount."""
    if isinstance(node, ast.Expression):
        return evaluate(node.body, amount)
    if isinstance(node, ast.Constant):
        return Decimal(repr(node.value))                 # the literal as typed, not a binary float
    if isinstance(node, ast.Name):
        return amount
    if isinstance(node, ast.UnaryOp):
        return -evaluate(node.operand, amount)
    left, right = evaluate(node.left, amount), evaluate(node.right, amount)
    if isinstance(node.op, ast.Add):
        return left + right
    if isinstance(node.op, ast.Sub):
        return left - right
    if isinstance(node.op, ast.Mult):
        return left * right
    return left / right


def check_formulas(row, classes, where):
    """Validate the formula cells against the class kind (the text is evaluated per row later)."""
    kind = classes[row["class"]]["kind"]
    cells = [row[f"{p}_formula"] for p in PEOPLE]
    if row["deductible_formula"]:
        if kind != "deduction":
            raise StageError(f"{where}: class {row['class']!r} ({kind}) must not have a deductible_formula")
        if not parse_formula(row["deductible_formula"], where)[1] and not row["tx_id"]:
            raise StageError(f"{where}: a deductible_formula without amount is absolute dollars and needs a tx_id rule")
    if kind not in SHARE_KINDS:
        if any(cells):
            raise StageError(f"{where}: class {row['class']!r} ({kind}) must not have formulas")
        return dict.fromkeys(PEOPLE)
    if not any(cells):
        raise StageError(f"{where}: class {row['class']!r} ({kind}) needs a Ruslan and/or Elisa formula")
    formulas = [parse_formula(cell, where) for cell in cells]
    if not row["tx_id"] and any(f and not f[1] for f in formulas):
        raise StageError(f"{where}: a formula without amount is absolute dollars and needs a tx_id rule")
    return {p: f[0] if f else None for p, f in zip(PEOPLE, formulas)}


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
        check_formulas(row, classes, where)
        rules.append({
            "line": line, "class": row["class"],
            **{c: row[c] for c in FORMULA_CELLS},
            **{p: row[p] for p in PREDICATES},
            "pattern_re": compile_optional(row["pattern"], where, "pattern"),
            "account_re": compile_optional(row["account"], where, "account"),
            "predicates": predicates,
            "specificity": len(predicates) + (TX_ID_WEIGHT if row["tx_id"] else 0),
            "hits": 0,
            "todo": row["note"].upper().startswith("TODO"),
            "note": row["note"],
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
    if len({(r["class"], *(r[c] for c in FORMULA_CELLS)) for r in top}) > 1:
        detail = ", ".join(f"line {r['line']} -> {r['class']} {'/'.join(r[c] for c in FORMULA_CELLS)}" for r in top)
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


def write_rows(path, rows, columns=OUTPUT_COLUMNS):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def load_notes(by_id, receipts):
    """Read manual-notes.csv: free-form notes on a transaction and/or a receipt file, for the
    record. Returns them per tx_id and per receipt path."""
    listed = {r["receipt"] for r in receipts}
    by_tx, by_receipt, seen = defaultdict(list), defaultdict(list), set()
    for line, row in read_table(NOTES_FILE, NOTE_COLUMNS):
        where = f"{NOTES_FILE.name} line {line}"
        if not row["note"] or not (row["tx_id"] or row["receipt"]):
            raise StageError(f"{where}: a note and a tx_id and/or a receipt are required")
        if tuple(row.values()) in seen:
            raise StageError(f"{where}: duplicate of an earlier row")
        seen.add(tuple(row.values()))
        if row["tx_id"]:
            if row["tx_id"] not in by_id:
                raise StageError(f"{where}: tx_id {row['tx_id']} is not in the data")
            by_tx[row["tx_id"]].append(row["note"])
        if row["receipt"]:
            if row["receipt"] not in listed:
                raise StageError(f"{where}: receipt {row['receipt']!r} is not a row of {RECEIPTS_FILE.name}, spelled as there")
            by_receipt[row["receipt"]].append(row["note"])
    return by_tx, by_receipt


def load_links(by_id, rules):
    """Read manual-links.csv: a transaction related to another one, whose class it then takes
    its own from (see derive_from_links). Returns {child tx_id: [link rows]}."""
    links, seen = defaultdict(list), set()
    tx_rules = {r["tx_id"] for r in rules if r["tx_id"]}
    for line, row in read_table(LINKS_FILE, LINK_COLUMNS):
        where = f"{LINKS_FILE.name} line {line}"
        if row["relation"] not in RELATIONS:
            raise StageError(f"{where}: relation must be one of {sorted(RELATIONS)}, got {row['relation']!r}")
        child, parent = by_id.get(row["tx_id"]), by_id.get(row["related_to"])
        if child is None or parent is None or child is parent:
            raise StageError(f"{where}: tx_id and related_to must be two different transactions in the data")
        if row["tx_id"] in seen:                           # child -> one parent: one row per child
            raise StageError(f"{where}: {row['tx_id']} already has a link; a transaction relates to one parent only")
        seen.add(row["tx_id"])
        if child["account"] != parent["account"]:
            raise StageError(f"{where}: {row['tx_id']} and {row['related_to']} are on different accounts")
        days = (date.fromisoformat(child["date"]) - date.fromisoformat(parent["date"])).days
        low, high = RELATIONS[row["relation"]]
        if not low <= days <= high:
            raise StageError(f"{where}: {row['tx_id']} is {days:+d} days from {row['related_to']}, outside {low}..{high} for {row['relation']}")
        c, p = Decimal(child["amount"]), Decimal(parent["amount"])
        if row["relation"] == "fee-of" and c >= 0:
            raise StageError(f"{where}: a fee is money out, {row['tx_id']} is {c}")
        if row["relation"] == "refund-of" and not (c > 0 > p and c <= -p):
            raise StageError(f"{where}: a refund is money in, at most what the purchase took out ({c} vs {p})")
        if row["relation"] == "part-of" and (c == 0 or (c < 0) != (p < 0)):
            raise StageError(f"{where}: a part of a purchase goes the same way as the purchase ({c} vs {p})")
        if row["tx_id"] in tx_rules:
            raise StageError(f"{where}: {row['tx_id']} takes its class from the link; remove its tx_id rule")
        row["_line"] = line
        links[row["tx_id"]].append(row)
    for child, group in links.items():
        if any(l["related_to"] in links for l in group):
            raise StageError(f"{LINKS_FILE.name} line {group[0]['_line']}: {child} is related to a transaction that is itself related to another")
        if len({l["relation"] for l in group}) > 1:
            raise StageError(f"{LINKS_FILE.name} line {group[0]['_line']}: {child} has rows with different relations")
    back = defaultdict(Decimal)
    for group in links.values():
        for link in group:
            if link["relation"] == "refund-of":
                back[link["related_to"]] += Decimal(by_id[link["tx_id"]]["amount"])
    for parent, total in back.items():
        if total > -Decimal(by_id[parent]["amount"]):
            raise StageError(f"{LINKS_FILE.name}: the refunds of {parent} add up to {total}, more than its {by_id[parent]['amount']}")
    return links


def derived_formula(parent, person):
    """The parent's formula (`person` is ruslan, elisa or deductible) for the child: as written when it is proportional to amount (f(0) = 0 and
    f(2a) = 2 f(a), e.g. =amount*0.5), else the parent's computed ratio (an absolute figure like =452.53
    or an offset like =amount-20 would give a refund or fee the wrong share)."""
    text = parent[f"{person}_formula"]
    if not text:
        return text
    tree = parse_formula(text, f"formula of {parent['tx_id']}")[0]
    one, two, zero = (evaluate(tree, Decimal(n)) for n in (1, 2, 0))
    if zero == 0 and two == 2 * one:
        return text
    return f"=amount*{parent[f'{person}_amount']}/{abs(Decimal(parent['amount']))}"


def derive_from_links(by_id, links, classes):
    """Class and formulas of a linked transaction from the one it relates to. A refund or a
    part (an add-on charge) takes the purchase's class and formulas. A fee is a fee: FEE_CLASS
    with the parent's formulas when the parent is business, the parent's class when that is
    unclear or not yet reviewed, otherwise not-relevant."""
    for child_id, group in links.items():
        child, derived = by_id[child_id], set()
        for link in group:
            parent = by_id[link["related_to"]]
            if link["relation"] in ("refund-of", "part-of"):
                cls = parent["class"]
            elif parent["class"] and classes[parent["class"]]["kind"] in SHARE_KINDS:
                cls = FEE_CLASS
            elif parent["class"] in ("unclear", ""):
                cls = parent["class"]
            else:
                cls = "not-relevant"
            shares = bool(cls) and classes[cls]["kind"] in SHARE_KINDS
            formulas = {p: derived_formula(parent, p) if shares else "" for p in PEOPLE}
            deductible = derived_formula(parent, "deductible")      # kept only if the child's class is a deduction
            derived.add((cls, tuple(formulas[p] for p in PEOPLE), deductible))
        if len(derived) > 1:
            raise StageError(f"{LINKS_FILE.name} line {group[0]['_line']}: the transactions {child_id} relates to disagree: {sorted(derived)}")
        child["class"] = cls
        child["class_rule"] = ", ".join(f"{l['relation']} {l['related_to']}" for l in group)
        apply_formulas(child, formulas, f"{LINKS_FILE.name} line {group[0]['_line']}")
        apply_deductible(child, deductible, classes, f"{LINKS_FILE.name} line {group[0]['_line']}")
        child["_state"] = state_of(child, classes)
        child["_link_notes"] = [l["note"] for l in group if l["note"]]


def apply_formulas(row, formulas, where):
    """Write the row's formula cells and compute each person's amount from them."""
    amount, filed = abs(Decimal(row["amount"])), {}
    for p in PEOPLE:
        row[f"{p}_formula"], row[f"{p}_amount"] = formulas[p], ""
        if formulas[p]:
            try:
                filed[p] = evaluate(parse_formula(formulas[p], where)[0], amount).quantize(AMOUNT_PLACES)
            except ArithmeticError as error:
                raise StageError(f"{where}: {p}_formula fails on {row['tx_id']}: {error!r}")
            row[f"{p}_amount"] = format(filed[p].normalize(), "f")
    total = sum(filed.values(), Decimal(0))
    if filed and (min(filed.values()) < 0 or total > amount or (amount and not total)):
        raise StageError(f"{where}: filed amounts {row['ruslan_amount'] or 0} / {row['elisa_amount'] or 0} "
                         f"on {row['tx_id']} must be positive and at most {amount} together")


def apply_deductible(row, formula, classes, where):
    """Write the row's deductible_formula and deductible_amount: for a deduction class the formula's
    result, or the whole amount when there is none; blank for every other class."""
    row["deductible_formula"] = row["deductible_amount"] = ""
    if not row["class"] or classes[row["class"]]["kind"] != "deduction":
        return
    row["deductible_formula"] = formula
    amount = abs(Decimal(row["amount"]))
    try:
        part = evaluate(parse_formula(formula, where)[0], amount).quantize(AMOUNT_PLACES) if formula else amount
    except ArithmeticError as error:
        raise StageError(f"{where}: deductible_formula fails on {row['tx_id']}: {error!r}")
    part = part or Decimal(0)                               # a negative zero (=0*-1) is zero
    if not 0 <= part <= amount:
        raise StageError(f"{where}: deductible amount {part} on {row['tx_id']} must be from 0 to {amount}")
    row["deductible_amount"] = format(part.normalize(), "f")


def load_receipts(by_id):
    """Read manual-receipts.csv and check every row against the files and the transactions."""
    receipts, seen = [], set()
    for line, row in read_table(RECEIPTS_FILE, RECEIPT_COLUMNS):
        where = f"{RECEIPTS_FILE.name} line {line}"
        row["_line"] = line
        path = Path(row["receipt"])
        if path.is_absolute() or ".." in path.parts or not (SOURCES_DIR / path).is_file():
            raise StageError(f"{where}: receipt must be an existing file under 10-sources, got {row['receipt']!r}")
        try:
            receipt_date = date.fromisoformat(row["date"])
        except ValueError:
            raise StageError(f"{where}: date {row['date']!r} is not YYYY-MM-DD")
        if row["amount"] and not (re.fullmatch(r"\d+\.\d\d", row["amount"]) and Decimal(row["amount"]) > 0):
            raise StageError(f"{where}: amount {row['amount']!r} must be positive whole cents or blank")
        key = (row["receipt"], row["tx_id"])
        if key in seen:
            raise StageError(f"{where}: duplicate of an earlier row for the same receipt and tx_id")
        seen.add(key)
        if not row["tx_id"]:
            if not row["note"]:
                raise StageError(f"{where}: no tx_id and no note; say why there is no bank line")
            receipts.append(row)
            continue
        tx = by_id.get(row["tx_id"])
        if tx is None:
            raise StageError(f"{where}: tx_id {row['tx_id']} is not in the data")
        amount_differs = bool(row["amount"]) and Decimal(row["amount"]) != abs(Decimal(tx["amount"]))
        if amount_differs and not row["note"].startswith(AMOUNT_DIFFERS):
            raise StageError(f"{where}: receipt amount {row['amount']} differs from the transaction's "
                             f"{tx['amount']}; if that is right, start the note with {AMOUNT_DIFFERS!r}")
        if row["note"].startswith(AMOUNT_DIFFERS) and not amount_differs:
            raise StageError(f"{where}: note says {AMOUNT_DIFFERS!r} but the amounts agree; drop the prefix")
        days = (date.fromisoformat(tx["date"]) - receipt_date).days
        date_differs = not RECEIPT_WINDOW[0] <= days <= RECEIPT_WINDOW[1]
        if date_differs and not row["note"].startswith(DATE_DIFFERS):
            raise StageError(f"{where}: transaction {tx['tx_id']} is dated {tx['date']}, {days:+d} days from the "
                             f"receipt, outside {RECEIPT_WINDOW}; if that is right, start the note with {DATE_DIFFERS!r}")
        if row["note"].startswith(DATE_DIFFERS) and not date_differs:
            raise StageError(f"{where}: note says {DATE_DIFFERS!r} but the dates are within {RECEIPT_WINDOW}; drop the prefix")
        receipts.append(row)
    check_attachment_copies(receipts)
    check_unlisted_receipts(receipts)
    return receipts


def check_unlisted_receipts(receipts):
    """Every file in a receipts folder must have a row, or it silently counts for nothing."""
    def key(name):                                       # APFS ignores case and Unicode normalization
        return unicodedata.normalize("NFC", name).casefold()
    listed = {key(r["receipt"]) for r in receipts}
    unlisted = []
    for path in sorted(SOURCES_DIR.rglob("*")):
        rel = path.relative_to(SOURCES_DIR)
        if (path.is_file() and not path.name.startswith(".") and path.suffix.lower() != ".csv"
                and any(key(p) in ("receipts", "donation-receipts") for p in rel.parts[:-1])
                and key(rel.as_posix()) not in listed):
            unlisted.append(rel.as_posix())
    if unlisted:
        raise StageError(f"{len(unlisted)} receipt file(s) not in {RECEIPTS_FILE.name}; add a row for each "
                         f"(blank tx_id with a note if there is no bank line): " + "; ".join(unlisted))


def check_attachment_copies(receipts):
    """A receipt file that duplicates an attachment of a listed email must not exist twice."""
    attachments = {}
    for path in {r["receipt"] for r in receipts if r["receipt"].lower().endswith(".eml")}:
        with open(SOURCES_DIR / path, "rb") as fh:
            message = email.message_from_binary_file(fh, policy=policy.default)
        for part in message.walk():
            if part.get_filename() or part.get_content_disposition() == "attachment":
                attachments[hashlib.sha1(part.get_payload(decode=True) or b"").hexdigest()] = path
    for row in receipts:
        if row["receipt"].lower().endswith(".eml"):
            continue
        digest = hashlib.sha1((SOURCES_DIR / row["receipt"]).read_bytes()).hexdigest()
        if digest in attachments:
            raise StageError(f"{RECEIPTS_FILE.name} line {row['_line']}: {row['receipt']!r} is byte-identical to an "
                             f"attachment of {attachments[digest]!r}; the email is the source of record, drop the copy")


def state_of(row, classes):
    if not row["class"]:
        return "unreviewed"
    kind = classes[row["class"]]["kind"]
    return "relevant" if kind in TAX_RELEVANT_KINDS else kind


def main():
    classes = load_classes()
    rules, index = load_rules(classes)
    if not INPUT_FILE.exists():
        raise StageError(f"{INPUT_FILE.relative_to(ROOT)} not found; run stage 30 first")
    with open(INPUT_FILE, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        rows = list(reader)
    if not reader.fieldnames:
        raise StageError(f"{INPUT_FILE.relative_to(ROOT)} is empty")
    needed = [c for c in OUTPUT_COLUMNS if c not in reader.fieldnames
              and c not in ("class", *FORMULA_CELLS, "ruslan_amount", "elisa_amount", "deductible_amount", "class_rule", "receipt", "notes")]
    if needed:
        raise StageError(f"stage 30 output lacks columns {needed}")
    by_id = {r["tx_id"]: r for r in rows}
    ids = set(by_id)
    unknown = sorted(r["tx_id"] for r in rules if r["tx_id"] and r["tx_id"] not in ids)
    if unknown:
        raise StageError(f"{RULES_FILE.name}: tx_ids not in the data: {unknown}")
    receipts = load_receipts(by_id)
    notes_by_tx, notes_by_receipt = load_notes(by_id, receipts)
    links = load_links(by_id, rules)

    for position, row in enumerate(rows):
        row["_position"] = position
        rule = None if row["tx_id"] in links else pick_rule(row, index)   # a linked row's class is derived below
        row["class"] = rule["class"] if rule else ""
        row["class_rule"] = describe(rule) if rule else ""
        apply_formulas(row, {p: rule[f"{p}_formula"] if rule else "" for p in PEOPLE},
                       f"{RULES_FILE.name} line {rule['line']}" if rule else RULES_FILE.name)
        apply_deductible(row, rule["deductible_formula"] if rule else "", classes,
                         f"{RULES_FILE.name} line {rule['line']}" if rule else RULES_FILE.name)
        row["_state"] = state_of(row, classes)
        row["receipt"] = ""
        row["_link_notes"] = []
        row["_own_note"] = [rule["note"]] if rule and rule["tx_id"] and rule["note"] else []   # a tx_id rule's note is the row's note
    derive_from_links(by_id, links, classes)
    for row in rows:
        row["notes"] = " | ".join(row["_own_note"] + row["_link_notes"] + notes_by_tx.get(row["tx_id"], []))

    for receipt in receipts:
        receipt["notes"] = " | ".join(notes_by_receipt.get(receipt["receipt"], []))
        if receipt["tx_id"]:
            tx = by_id[receipt["tx_id"]]
            tx["receipt"] = f"{tx['receipt']} | {receipt['receipt']}" if tx["receipt"] else receipt["receipt"]
            receipt.update(tx_date=tx["date"], tx_counterparty=tx["counterparty"], tx_amount=tx["amount"],
                           tx_account=tx["account"], tx_class=tx["class"])
    receipts.sort(key=lambda r: (bool(r["tx_id"]), r["date"], r["receipt"], r["tx_id"]))
    write_rows(RECEIPTS_OUT_FILE, receipts, RECEIPTS_OUT_COLUMNS)
    refunded = defaultdict(Decimal)                      # a refund and a purchase it fully refunds claim nothing net
    for child, group in links.items():
        for link in group:
            if link["relation"] == "refund-of":
                refunded[link["related_to"]] += Decimal(by_id[child]["amount"])
    settled = {child for child, group in links.items() if group[0]["relation"] == "refund-of"}
    settled |= {parent for parent, back in refunded.items() if back == -Decimal(by_id[parent]["amount"])}
    without = [r for r in rows if r["_state"] == "relevant" and not r["receipt"] and needs_receipt(r, classes)
               and r["tx_id"] not in settled]
    totals = defaultdict(Decimal)
    for r in without:
        totals[(r["class"], r["counterparty"])] += abs(Decimal(r["amount"]))
    without.sort(key=lambda r: (classes[r["class"]]["_order"], -totals[(r["class"], r["counterparty"])],
                                r["counterparty"].casefold(), r["date"], r["_position"]))
    write_rows(WITHOUT_RECEIPT_FILE, without, [c for c in OUTPUT_COLUMNS if c != "receipt"])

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
    log(f"Classes: {len(classes)}; rules: {len(rules)}; transactions: {len(rows)}")
    log("  " + "; ".join(f"{state}: {counts[state]}" for state in STATE_ORDER))

    warnings = 0
    stale_names = sorted({r["counterparty"] for r in rules if r["counterparty"]} - {r["counterparty"] for r in rows})
    if stale_names:
        warnings += 1
        log(f"WARNING rules for counterparties not in the data: {stale_names}")
    dead_tx = [f"line {r['line']}" for r in rules if r["tx_id"] and r["hits"] == 0]
    if dead_tx:
        raise StageError(f"{RULES_FILE.name}: tx_id rules that no longer apply (other predicates changed?): {dead_tx}")
    stale_rules = [f"line {r['line']}" for r in rules if r["hits"] == 0 and r["counterparty"] not in stale_names]
    if stale_rules:
        warnings += 1
        log(f"WARNING rules that never win a row: {stale_rules}")
    todo = [r for r in rules if r["todo"]]
    if todo:
        log(f"TODO notes: {len(todo)} rules, each a provisional decision to confirm or change:")
        for r in todo:
            log(f"  line {r['line']}: {describe(r)} -> {r['class']}: {r['note']}")
    paired = [r for r in receipts if r["tx_id"]]
    log(f"Receipts: {len(receipts)} rows for {len({r['receipt'] for r in receipts})} files; "
          f"{len(paired)} pairings with {len({r['tx_id'] for r in paired})} transactions; "
          f"{len({r['receipt'] for r in receipts if not r['tx_id']})} receipts without a transaction; "
          f"{len(without)} tax-relevant rows that expect a receipt and have none")
    log(f"Notes: {sum(map(len, notes_by_tx.values()))} on transactions, "
        f"{sum(map(len, notes_by_receipt.values()))} on receipt files")
    log("Links: " + ", ".join(f"{sum(1 for g in links.values() for l in g if l['relation'] == rel)} {rel}" for rel in RELATIONS))
    log(f"Wrote {OUTPUT_FILE.relative_to(ROOT)}, {BY_DATE_FILE.relative_to(ROOT)}, {UNREVIEWED_FILE.relative_to(ROOT)}, "
          f"{RECEIPTS_OUT_FILE.relative_to(ROOT)} and {WITHOUT_RECEIPT_FILE.relative_to(ROOT)}")
    open_items = counts["unreviewed"] + counts["unclear"] + len(todo) + warnings
    if open_items:
        log(f"Classification OPEN: {counts['unreviewed']} unreviewed rows, {counts['unclear']} unclear rows, "
              f"{len(todo)} TODO notes, {warnings} warnings")
    else:
        log("Classification COMPLETE: nothing unreviewed, nothing unclear, no TODO notes, no warnings")
    log.write(LOG_FILE)


if __name__ == "__main__":
    try:
        main()
    except StageError as error:
        log(f"ERROR: {error}")          # the tracked log then says the last run failed, not a stale verdict
        log.write(LOG_FILE)
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)
