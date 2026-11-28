#!/usr/bin/env python3
"""Stage 50: the numbers for the returns, aggregated from the classified transactions.

Reads ../40-classification/classified-transactions.csv and manual-classes.csv, plus
../10-sources/shared/manual-donations.csv (donations with a receipt but no bank line) and
../10-sources/shared/manual-trips.csv (driven legs of business trips) and
../10-sources/shared/manual-loan-interest.csv (each loan's interest for the year),
../10-sources/shared/manual-home-office.csv (office and home areas) and
../10-sources/shared/manual-vehicle.csv (odometer readings, commuting miles).

Conventions:
- Amounts are shown as money spent: an expense of -45.00 counts as 45.00, a refund as
  -45.00, so totals net refunds out. `total` is the whole transaction; `ruslan` and
  `elisa` are the business amounts stage 40 computed from each rule's formula
  (ruslan_amount / elisa_amount, up to six decimals), summed exactly over the group and
  rounded to the cent once. The remainder of `total` is personal and is not reported.
- Home office classes (form Form 8829) are business classes whose rules carry each person's
  office share of the whole-home amount, the office area over the home's area; the run checks
  every such line against the areas in manual-home-office.csv. The files for TurboTax are made
  from these reports by stage 60 (60-turbotax).
- Only rows whose class kind is `business` feed the business files, `ded-donations`
  the donations file, `ded-medical-*` the medical file. Unreviewed and `unclear` rows
  feed nothing; while any exist the run says the totals are PROVISIONAL.
- Stripe is filed from its balance summary, not from the bank: gross charges as income, the
  refunds and every Stripe fee as expenses, all the owner's (the folder under 10-sources).
  The Stripe bank lines (excl-processor-payout) only reconcile it; see load_stripe.
- Groups sort by class order in manual-classes.csv where the group has a class, then by
  total descending.
- Loan interest is filed from the lenders' annual figures, not from the bank: a payment
  mixes principal and interest, so its bank lines are `excl-loan-payment`. Each row of
  manual-loan-interest.csv (loan, account, interest, evidence, class, ruslan_formula,
  elisa_formula, note) names the class the interest goes to; a business class files it
  with the row's formulas over `amount` = the interest (stage 40's grammar), any other
  class is only listed in the log. A loan whose account is in the data must have a row,
  all its rows in excl-loan-payment, and pay at least the interest. A note starting TODO keeps the
  run PROVISIONAL.
- Money moved between our own accounts (`excl-transfer`, `excl-card-payment`,
  `excl-loan-payment`) should net to zero per class once every account is in the data;
  the run prints the non-zero nets per counterparty as a check.
- Mileage comes from manual-trips.csv and manual-local-trips.csv (trip, date, from, to, miles,
  geocoded, route, evidence, tx_ids, ruslan_share, elisa_share, note), one row per driven leg. Checks: whole positive miles,
  ISO date, each leg's `to` equal to the next leg's `from` within a trip, every trip
  starting and ending at Home, shares 0..1 summing to at most 1 and identical on all legs
  of a trip. Legs dated outside TAX_YEAR are reported and left out. Each person's miles are
  miles x share summed exactly and rounded once; TurboTax applies the rate. The local drives
  must be what 10-sources/tools/draft_local_trips.py would write today from the meals, the
  venues, the trips and the absences (see check_local_drives), else the run stops.

Writes, next to this script:
- business-by-person.csv         one row: ruslan, elisa
- business-by-category.csv       category, count, total, ruslan, elisa
- business-by-subcategory.csv    category, subcategory, class, form, count, total, ruslan, elisa
- business-by-counterparty.csv   category, subcategory, class, counterparty, count, total, ruslan, elisa
- business-income-by-counterparty.csv
                                 class, form, counterparty, count, total, ruslan, elisa for
                                 business-income rows, shown as money received (a debit
                                 reduces it); each person's figure is Schedule C line 1
- donations-by-counterparty.csv  counterparty, count, total, deductible (stage 40's
                                 deductible_amount, the whole amount unless the rule has a
                                 deductible_formula), with_receipt (rows that name a
                                 receipt), manual (rows from manual-donations.csv)
- medical-by-counterparty.csv    category, subcategory, class, counterparty, count, total,
                                 deductible
                                 (a first cut; what medical needs is not decided yet)
- deductions-by-counterparty.csv the other deduction classes (today the car registration):
                                 category, subcategory, class, form, counterparty, count,
                                 total, deductible, notes (the rows' notes)
- transfers-net.csv              class, counterparty, count, net (money out minus money in)
                                 for excl-transfer, excl-card-payment and excl-loan-payment
                                 rows; non-zero nets per class are listed in the log
- mileage-by-trip.csv            trip, first, last, legs, miles, ruslan, elisa, evidence, note (dates,
                                 evidence and note from all legs; legs and miles from TAX_YEAR legs)
- mileage-by-person.csv          person, business_miles, commuting_miles, other_miles, total_miles:
                                 the vehicle figures of Schedule C Part IV per person; business
                                 miles from the trip files (TurboTax applies the standard rate),
                                 total from the odometer readings in manual-vehicle.csv (the same
                                 car for both), other = total - own business - commuting;
                                 commuting is the car's one figure, shown on both rows

- whereabouts.csv               person, from, to, where, car, source: the calendar the checks use, the
                                 absences of manual-away.csv (car `home`) and the driven trips (car
                                 `away`, where `trip <id>`), one row per person and absence

- open-questions.csv            severity, kind, file, key, at_stake, question: the open items in one
                                 list, inconsistencies between recorded facts first (severity 1, found
                                 in code from manual-away.csv and the driven trips against each other,
                                 the drives, the meals, the parking lines and the receipt pairs), data
                                 known to be missing second (2: a paired class that does not net to
                                 zero, the missing-data rows of manual-open-items.csv), drafts and
                                 decisions to confirm last (3: venues, trips, loans, stage 40's TODO
                                 rules, decision rows, a local meal on the day someone flew out or
                                 back), each with the money at stake (business amounts, interest, or
                                 miles at the standard rate). Unpaired receipts and relevant rows
                                 without a receipt stay in stage 40's files.

Also reads ../10-sources/shared/manual-away.csv (person, from, to, where, evidence, note: who was away
from home when and where, flown trips included; with the driven trips it is each person's whereabouts,
see load_whereabouts and resolve/whereabouts.py), ../40-classification/classified-transactions-by-date.csv (the
day's meals in bank order, as the drafter of the local drives reads them) and manual-open-items.csv
next to this script (key, kind, at_stake, question, note: open items no input row owns, deleted when
settled), see open_questions.

Usage: python3 50-totals/totals.py
"""

import csv
import re
import sys
sys.dont_write_bytecode = True                          # the stage 40 import below leaves no __pycache__
from datetime import date, timedelta
from collections import defaultdict
from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP
from pathlib import Path

STAGE_DIR = Path(__file__).resolve().parent
ROOT = STAGE_DIR.parent
CLASSIFIED_FILE = ROOT / "40-classification" / "classified-transactions.csv"
CLASSES_FILE = ROOT / "40-classification" / "manual-classes.csv"
MANUAL_DONATIONS_FILE = ROOT / "10-sources" / "shared" / "manual-donations.csv"
MANUAL_TRIPS_FILE = ROOT / "10-sources" / "shared" / "manual-trips.csv"
MANUAL_LOCAL_TRIPS_FILE = ROOT / "10-sources" / "shared" / "manual-local-trips.csv"   # drives to local offsite sessions
LOAN_INTEREST_FILE = ROOT / "10-sources" / "shared" / "manual-loan-interest.csv"
LOAN_INTEREST_COLUMNS = ["loan", "account", "interest", "evidence", "class", "ruslan_formula", "elisa_formula", "note"]
LOAN_PAYMENT_CLASS = "excl-loan-payment"
PAIRED_CLASSES = ["excl-transfer", "excl-card-payment", LOAN_PAYMENT_CLASS]   # both halves in the data: net zero
STRIPE_OWNER = "elisa"                                  # the folder's owner is the Stripe account's
STRIPE_DIR = ROOT / "10-sources" / STRIPE_OWNER / "stripe"
STRIPE_ACTIVITY_FILE = STRIPE_DIR / "manual-stripe-activity.csv"
STRIPE_SUMMARY_GLOB = "Balance_Summary_USD_*.csv"
STRIPE_ACTIVITY_COLUMNS = ["category", "count", "gross", "fee", "net", "note"]
STRIPE_SUMMARY_COLUMNS = ["category", "description", "net_amount", "currency"]
STRIPE_CATEGORIES = ["Charge", "Refund", "Advance", "Advance Funding", "Fee", "Payout"]
STRIPE_PAYOUT_CLASS = "excl-processor-payout"
STRIPE_INCOME_CLASS, STRIPE_REFUND_CLASS, STRIPE_FEE_CLASS = "biz-income-receipts", "biz-other-refunds", "biz-other-processor-fees"

OUTPUTS = {
    "business-by-person": ["ruslan", "elisa"],
    "business-by-category": ["category", "count", "total", "ruslan", "elisa"],
    "business-by-subcategory": ["category", "subcategory", "class", "form", "count", "total", "ruslan", "elisa"],
    "business-by-counterparty": ["category", "subcategory", "class", "counterparty", "count", "total", "ruslan", "elisa"],
    "business-income-by-counterparty": ["class", "form", "counterparty", "count", "total", "ruslan", "elisa"],
    "donations-by-counterparty": ["counterparty", "count", "total", "deductible", "with_receipt", "manual"],
    "medical-by-counterparty": ["category", "subcategory", "class", "counterparty", "count", "total", "deductible"],
    "deductions-by-counterparty": ["category", "subcategory", "class", "form", "counterparty", "count", "total", "deductible", "notes"],
    "transfers-net": ["class", "counterparty", "count", "net"],
    "mileage-by-trip": ["trip", "first", "last", "legs", "miles", "ruslan", "elisa", "evidence", "note"],
    "mileage-by-person": ["person", "business_miles", "commuting_miles", "other_miles", "total_miles"],
    "whereabouts": ["person", "from", "to", "where", "car", "source"],
    "open-questions": ["severity", "kind", "file", "key", "at_stake", "question"],
}
TRIP_COLUMNS = ["trip", "date", "from", "to", "miles", "geocoded", "route", "evidence", "tx_ids", "ruslan_share", "elisa_share", "note"]
HOME_PREFIX = "Home, "
SOURCES_DIR = ROOT / "10-sources"
TAX_YEAR = 2025
MONEY = re.compile(r"\d+\.\d\d")                       # positive whole cents
SIGNED_MONEY = re.compile(r"-?\d+\.\d\d")
SHARE = re.compile(r"0(\.\d+)?|1(\.0+)?")                # 0..1, the trips file's shares
FILED = re.compile(r"\d+(\.\d{1,6})?")                   # a business amount as stage 40 writes it
MANUAL_DONATION_COLUMNS = ["date", "charity", "amount", "evidence", "note"]
CENT = Decimal("0.01")
TOLL_COUNTERPARTY = "FasTrak"                          # tolls claimed at the car's business-use share, checked below
HOME_OFFICE_FORM = "Form 8829"                         # the form of the home office classes (Form 8829 -> Schedule C line 30)
MANUAL_HOME_OFFICE_FILE = ROOT / "10-sources" / "shared" / "manual-home-office.csv"
MANUAL_VEHICLE_FILE = ROOT / "10-sources" / "shared" / "manual-vehicle.csv"
MANUAL_VENUES_FILE = ROOT / "10-sources" / "shared" / "manual-venues.csv"
MANUAL_AWAY_FILE = ROOT / "10-sources" / "shared" / "manual-away.csv"     # who was away from home when
MANUAL_OPEN_ITEMS_FILE = STAGE_DIR / "manual-open-items.csv"             # open items no input row owns
OPEN_ITEM_COLUMNS = ["key", "kind", "at_stake", "question", "note"]
OPEN_ITEM_KINDS = {"missing-data", "decision"}                        # an inconsistency is found in code, never typed
SEVERITY = {"inconsistency": 1, "missing-data": 2}                      # anything else is a draft to confirm: 3
MILEAGE_RATE = Decimal("0.70")                          # Notice 2025-5; only to say what a mileage question is worth
PARKING_CLASS = "biz-vehicle-parking"
MEALS_CLASS = "biz-meals"
RULES_FILE = ROOT / "40-classification" / "manual-classification-rules.csv"
RULE_PREDICATES = ["counterparty", "pattern", "account", "direction", "tx_id"]
VEHICLE_COLUMNS = ["vehicle", "odometer_start", "odometer_end", "commuting_miles", "evidence", "note"]
HOME_OFFICE_COLUMNS = ["person", "office_area", "home_area", "evidence", "note"]

sys.path.insert(0, str(ROOT / "40-classification"))     # one formula grammar: stage 40's
import classify_transactions as stage40
CLASSIFIED_COLUMNS = stage40.OUTPUT_COLUMNS                # the classified files, as stage 40 writes them
sys.path.insert(0, str(ROOT / "10-sources" / "tools" / "resolve"))   # what is open about a venue: one definition
from questions import (VENUE_COLUMNS, venue_key, venue_question, holders, compile_venues, venue_for, visit_date,   # noqa: E402
                       session_meals, session)
import whereabouts   # noqa: E402
from whereabouts import AWAY_COLUMNS, PEOPLE, POSTING_LAG   # noqa: E402


LOG_FILE = STAGE_DIR / "totals.log"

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


def filed(row, person):
    """The person's business amount stage 40 computed for the row, signed like the spend."""
    text = row[f"{person}_amount"]
    if not text:
        return Decimal(0)
    if not FILED.fullmatch(text):
        raise StageError(f"{row['tx_id']}: {person}_amount {text!r} must be a positive number with up to 6 decimals")
    return Decimal(text).copy_sign(-money(row["amount"], row["tx_id"]))


def deductible(row):
    """The deductible part of a deduction row as stage 40 computed it (the whole amount unless its
    rule has a deductible_formula), signed like the spend."""
    text = row["deductible_amount"]
    if not FILED.fullmatch(text):
        raise StageError(f"{row['tx_id']}: deductible_amount {text!r} must be a number from 0 with up to 6 decimals")
    return Decimal(text).copy_sign(-money(row["amount"], row["tx_id"]))


def stage40_table(path, columns):
    """Stage 40's strict reader (ragged or multi-line rows are a one-line error), as stage 50's own error."""
    try:
        return stage40.read_table(path, columns)
    except stage40.StageError as error:
        raise StageError(str(error))


def load_vehicle():
    """The one business vehicle's miles for the year: (total from the odometer, commuting)."""
    rows = [row for _, row in stage40_table(MANUAL_VEHICLE_FILE, VEHICLE_COLUMNS)]
    if len(rows) != 1:
        raise StageError(f"{MANUAL_VEHICLE_FILE.name}: expected the one business vehicle, got {len(rows)} rows")
    row, where = rows[0], f"{MANUAL_VEHICLE_FILE.name} line 2"
    for c in ("odometer_start", "odometer_end", "commuting_miles"):
        if not re.fullmatch(r"\d+", row[c]):
            raise StageError(f"{where}: {c} must be whole miles, got {row[c]!r}")
    if not row["evidence"] or not (SOURCES_DIR / row["evidence"]).is_file():
        raise StageError(f"{where}: evidence must name the file under 10-sources that backs the readings, got {row['evidence']!r}")
    total = int(row["odometer_end"]) - int(row["odometer_start"])
    if total <= 0:
        raise StageError(f"{where}: the odometer must go up over the year")
    return total, int(row["commuting_miles"])


def check_local_drives(trips, sessions, venues, where):
    """The local drives are drafted from the meals, manual-venues.csv, manual-trips.csv and
    manual-away.csv by 10-sources/tools/draft_local_trips.py, with one definition of a session day
    and its drive (resolve/questions.py: session_meals, session). Each session day must have its drive
    and no other day one, and a drive must read as the drafter would write it today: the same trip id,
    stops (its meals' venues, one per address, in bank order), meals (`tx_ids`), shares and note
    (TODO exactly when a venue is open, a person was certainly away or travelling, or the meals
    disagree). Otherwise the inputs changed after drafting and the drafter must run again. A venue's
    coordinates are not in the drive, so after changing only `lat`/`lon` rerun the drafter by hand
    (the resolve-questions skill does)."""
    rerun = "rerun 10-sources/tools/draft_local_trips.py"
    expected = {}
    for day, meals in sessions.items():
        try:
            drive = session(day, meals, venues, where)
        except ValueError as error:
            raise StageError(f"{MANUAL_VENUES_FILE.name}: {error}")
        if drive:
            expected[day] = (drive, meals)
    drives = {}
    for trip, legs in trips.items():
        if legs[0]["_line"].startswith(MANUAL_LOCAL_TRIPS_FILE.name):
            if legs[0]["_date"] in drives:
                raise StageError(f"{legs[0]['_line']}: a second drive on {legs[0]['date']}; one session day, one drive; {rerun}")
            drives[legs[0]["_date"]] = (trip, legs)
    for day in sorted(set(expected) - set(drives)):
        drive, meals = expected[day]
        raise StageError(f"{MANUAL_LOCAL_TRIPS_FILE.name}: no drive on {day} for {'; '.join(m['counterparty'] + ' ' + m['amount'][1:] for m in meals)} "
                         f"({'local meals that make a session day' if len(meals) > 1 else 'a local meal that makes a session day'}); {rerun}")
    for day in sorted(set(drives) - set(expected)):
        trip, legs = drives[day]
        raise StageError(f"{legs[0]['_line']}: drive {trip!r} is on a day that is no session day now (its meals are reclassified, "
                         f"a trip or absence covers it, or everyone was away); {rerun}")
    for day, (drive, meals) in sorted(expected.items()):
        trip, legs = drives[day]
        line = legs[0]["_line"]
        if trip != drive["trip"]:
            raise StageError(f"{line}: drive {trip!r} should be {drive['trip']!r}; {rerun}")
        if [l["to"] for l in legs[:-1]] != drive["stops"]:
            raise StageError(f"{line}: drive {trip!r} stops at {[l['to'] for l in legs[:-1]]}, its meals' venues are {drive['stops']}; {rerun}")
        if legs[0]["tx_ids"].split() != [m["tx_id"] for m in meals]:
            raise StageError(f"{line}: drive {trip!r} rests on {legs[0]['tx_ids'].split()}, the day's local meals are "
                             f"{[m['tx_id'] for m in meals]}; {rerun}")
        for p in PEOPLE:
            if Decimal(legs[0][f"{p}_share"] or 0) != Decimal(drive["share"][p]):
                raise StageError(f"{line}: {p}_share is {legs[0][p + '_share']!r}, its meals say {drive['share'][p]}; {rerun}")
        if legs[0]["note"] != drive["note"]:
            raise StageError(f"{line}: drive {trip!r} notes {legs[0]['note']!r}, the venues, absences and meals say {drive['note']!r}; {rerun}")


def check_trip_tx_ids(rows):
    """The transactions a trip rests on, in its first leg's `tx_ids` (space-separated, the other legs
    empty): each must exist and back one trip only, across both trip files. A local drive must name at
    least one, each a biz-meals line paid out, and its `evidence` must read exactly as those meals'
    labels (`<counterparty> <amount>; ...` in the same order), so the text cannot drift from the keys;
    the file is drafted from stage 40's output, and a meal reclassified since stops the run here."""
    by_id, used = {r["tx_id"]: r for r in rows}, {}
    for path in (MANUAL_TRIPS_FILE, MANUAL_LOCAL_TRIPS_FILE):
        local, seen = path == MANUAL_LOCAL_TRIPS_FILE, set()
        for line, row in stage40_table(path, TRIP_COLUMNS):
            where, first = f"{path.name} line {line}", row["trip"] not in seen
            seen.add(row["trip"])
            ids = row["tx_ids"].split()
            if not first:
                if ids or (local and row["evidence"]):
                    raise StageError(f"{where}: tx_ids{' and evidence' if local else ''} belong on the trip's first leg only")
                continue
            if local and not ids:
                raise StageError(f"{where}: a local drive must name the meals it rests on in tx_ids")
            labels = []
            for tx_id in ids:
                tx = by_id.get(tx_id)
                if not re.fullmatch(r"[0-9a-f]{12}", tx_id) or tx is None:
                    raise StageError(f"{where}: tx_id {tx_id!r} is not a transaction in the data")
                if tx_id in used:
                    raise StageError(f"{where}: {tx_id} already backs {used[tx_id]}")
                used[tx_id] = f"trip {row['trip']!r}"
                if local and (tx["class"] != "biz-meals" or tx["direction"] != "out"):
                    raise StageError(f"{where}: {tx_id} ({tx['counterparty']} {tx['amount']}) is no longer a biz-meals "
                                     f"line; rerun 10-sources/tools/draft_local_trips.py")
                labels.append(f"{tx['counterparty']} {-money(tx['amount'], tx_id)}")
            if local and row["evidence"] != "; ".join(labels):
                raise StageError(f"{where}: evidence {row['evidence']!r} is not the label of its tx_ids "
                                 f"({'; '.join(labels)!r}); rerun 10-sources/tools/draft_local_trips.py")


def load_trips():
    """Read the driven legs, check them, and return them grouped by trip (every leg, also those dated
    outside the tax year, which are counted in `outside` and left out of the miles later)."""
    trips, outside, legs, owner = {}, 0, [], {}
    for path in (MANUAL_TRIPS_FILE, MANUAL_LOCAL_TRIPS_FILE):
        if not path.exists():
            raise StageError(f"missing {path.relative_to(ROOT)}; its miles would silently drop out")
        for line, row in stage40_table(path, TRIP_COLUMNS):      # ragged rows (a comma in an unquoted note) are an error
            if not row["trip"]:
                raise StageError(f"{path.name} line {line}: trip is required (the id that groups a trip's legs)")
            if owner.setdefault(row["trip"], path.name) != path.name:
                raise StageError(f"{path.name} line {line}: trip {row['trip']!r} is also in {owner[row['trip']]}")
            legs.append((f"{path.name} line {line}", row))
    for where, row in legs:
        try:
            when = date.fromisoformat(row["date"])
        except ValueError:
            raise StageError(f"{where}: date {row['date']!r} must be YYYY-MM-DD")
        if not re.fullmatch(r"[1-9]\d*", row["miles"]):
            raise StageError(f"{where}: miles {row['miles']!r} must be a positive whole number")
        for person in ("ruslan", "elisa"):
            if not SHARE.fullmatch(row[f"{person}_share"] or "0"):
                raise StageError(f"{where}: {person}_share {row[person + '_share']!r} must be a number from 0 to 1")
        if Decimal(row["ruslan_share"] or 0) + Decimal(row["elisa_share"] or 0) > 1:
            raise StageError(f"{where}: shares add up to more than 1")
        if not row["from"] or not row["to"]:
            raise StageError(f"{where}: from and to are required")
        row["_line"], row["_date"] = where, when
        if when.year != TAX_YEAR:
            outside += 1
        trips.setdefault(row["trip"], []).append(row)
    for trip, legs in trips.items():
        if not legs[0]["from"].startswith(HOME_PREFIX) or not legs[-1]["to"].startswith(HOME_PREFIX):
            raise StageError(f"{legs[0]['_line']}: trip {trip!r} must start and end at {HOME_PREFIX!r}")
        for leg in legs[1:]:
            if leg["from"].startswith(HOME_PREFIX):
                raise StageError(f"{leg['_line']}: a leg from Home can only open a trip; is {trip!r} two trips under one id?")
        for leg in legs[:-1]:
            if leg["to"].startswith(HOME_PREFIX):
                raise StageError(f"{leg['_line']}: a leg to Home can only close a trip; is {trip!r} two trips under one id?")
        for a, b in zip(legs, legs[1:]):
            if a["to"] != b["from"]:
                raise StageError(f"{b['_line']}: leg starts at {b['from']!r} but the previous leg ended at {a['to']!r}")
            if b["_date"] < a["_date"]:
                raise StageError(f"{b['_line']}: leg dated {b['date']} comes after a leg dated {a['date']}")
            if (a["ruslan_share"], a["elisa_share"]) != (b["ruslan_share"], b["elisa_share"]):
                raise StageError(f"{b['_line']}: shares differ from the first leg of trip {trip!r}")
    todo = {t for t, legs in trips.items() if any(l["note"].upper().startswith("TODO") for l in legs)}
    return trips, outside, todo


def write(name, rows):
    path = STAGE_DIR / f"{name}.csv"
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=OUTPUTS[name])
        writer.writeheader()
        for row in rows:
            writer.writerow({k: (f"{v.quantize(CENT, ROUND_HALF_UP):.2f}" if isinstance(v, Decimal) else v)
                             for k, v in row.items()})
    return path


def whole(value):
    """Miles: whole when they are whole, else to the half."""
    return int(value) if value == value.to_integral_value() else f"{value:.1f}"


def aggregate(rows, key_fields, sums, classes):
    """Group rows by key_fields; `sums` maps output column -> function(row) -> number.

    Groups sort by class order (when grouped by class), then by the FIRST sum column
    descending, so callers put the headline amount first.
    """
    groups = {}
    for row in rows:
        key = tuple(row[f] for f in key_fields)
        g = groups.setdefault(key, {**{f: row[f] for f in key_fields}, "count": 0, **{c: 0 for c in sums}})
        g["count"] += row.get("_count", 1)              # a processor report line stands for many transactions
        for column, fn in sums.items():
            g[column] += fn(row)
    value = next(iter(sums))
    order = lambda g: (classes[g["class"]]["_order"] if "class" in g else 0, -g[value], *(g[f] for f in key_fields))
    return sorted(groups.values(), key=order)


def load_stripe(rows, classes):
    """Rows for the return from the Stripe balance summary, checked against the download and the bank.

    manual-stripe-activity.csv transcribes the PDF's activity table (the downloaded CSV has only
    the totals). Checks: each line's gross + fee = net; the lines add up to the downloaded CSV's
    activity before fees, fees and activity; the balance is zero at both ends of the year (so
    no charge of one year is paid out in another); the advance nets to zero; payouts equal the
    activity and the Stripe lines in the bank data, in count and amount. Returns one row per
    figure: gross charges as income, the refunds and all fees as expenses, the owner's in full.
    """
    summaries = sorted(STRIPE_DIR.glob(STRIPE_SUMMARY_GLOB))
    if len(summaries) != 1:
        raise StageError(f"expected one {STRIPE_SUMMARY_GLOB} in {STRIPE_DIR.relative_to(ROOT)}, found {len(summaries)}")
    summary = {}
    for row in read_csv(summaries[0], STRIPE_SUMMARY_COLUMNS):
        summary[row["category"]] = money(row["net_amount"], f"{summaries[0].name} {row['category']}")
    for key in ("starting_balance", "ending_balance"):
        if summary.get(key) != 0:
            raise StageError(f"{summaries[0].name}: {key} is {summary.get(key)}, not 0; a balance carried across the year needs handling")

    where = STRIPE_ACTIVITY_FILE.name
    lines = {}
    for n, row in enumerate(read_csv(STRIPE_ACTIVITY_FILE, STRIPE_ACTIVITY_COLUMNS), 2):
        if row["category"] not in STRIPE_CATEGORIES or row["category"] in lines:
            raise StageError(f"{where} line {n}: category must be one of {STRIPE_CATEGORIES}, once each, got {row['category']!r}")
        if not row["count"].isdigit():
            raise StageError(f"{where} line {n}: count {row['count']!r} must be a whole number")
        gross, fee, net = (money(row[c], f"{where} line {n} {c}") for c in ("gross", "fee", "net"))
        if gross + fee != net:
            raise StageError(f"{where} line {n}: gross {gross} + fee {fee} is not net {net}")
        lines[row["category"]] = {"count": int(row["count"]), "gross": gross, "fee": fee, "net": net}
    zero = {"count": 0, "gross": Decimal(0), "fee": Decimal(0), "net": Decimal(0)}
    get = lambda c: lines.get(c, zero)
    activity = [c for c in lines if c != "Payout"]
    checks = [
        ("activity before fees", sum(get(c)["gross"] for c in activity if c != "Fee"), summary.get("activity_gross")),
        ("fees", sum(get(c)["fee"] for c in activity) + get("Fee")["gross"], summary.get("activity_fee")),
        ("payout fees", get("Payout")["fee"], summary.get("payouts_fee")),
        ("activity", sum(get(c)["net"] for c in activity), summary.get("activity")),
        ("payouts", -get("Payout")["net"], summary.get("payouts")),
        ("advance net", get("Advance")["net"] + get("Advance Funding")["net"], Decimal(0)),
    ]
    checks += [(f"{c} fee", get(c)["fee"], Decimal(0)) for c in ("Advance", "Advance Funding", "Fee", "Payout")]  # unfiled else
    bank = [r for r in rows if r["class"] == STRIPE_PAYOUT_CLASS and r["counterparty"] == "Stripe"]
    checks += [("payouts in the bank data", sum((money(r["amount"], r["tx_id"]) for r in bank), Decimal(0)), get("Payout")["net"]),
               ("payout count in the bank data", len(bank), get("Payout")["count"])]
    for name, ours, theirs in checks:
        if ours != theirs:
            raise StageError(f"Stripe {name}: {where} and the bank give {ours}, {summaries[0].name} or the report gives {theirs}")

    def figure(cls, amount, count, label):
        filed = f"{abs(amount)}"
        return {"class": cls, "counterparty": "Stripe", "amount": f"{amount}", "tx_id": f"{where} {label}",
                "ruslan_amount": filed if STRIPE_OWNER == "ruslan" else "", "elisa_amount": filed if STRIPE_OWNER == "elisa" else "",
                "receipt": str(summaries[0].relative_to(ROOT / "10-sources")), "notes": "", "_count": count,
                **{k: classes[cls][k] for k in ("category", "subcategory", "form")}}
    figures = [figure(STRIPE_INCOME_CLASS, get("Charge")["gross"], get("Charge")["count"], "Charge gross")]
    if get("Refund")["gross"]:
        figures.append(figure(STRIPE_REFUND_CLASS, get("Refund")["gross"], get("Refund")["count"], "Refund"))
    fees = get("Charge")["fee"] + get("Refund")["fee"] + get("Fee")["gross"]
    if fees:
        figures.append(figure(STRIPE_FEE_CLASS, fees, get("Charge")["count"] + get("Fee")["count"], "fees"))
    return figures


def load_home_areas():
    """Each person's office area and the home's total area, as TurboTax's home office section asks them."""
    areas, home_areas = [], set()
    for n, row in stage40_table(MANUAL_HOME_OFFICE_FILE, HOME_OFFICE_COLUMNS):
        where = f"{MANUAL_HOME_OFFICE_FILE.name} line {n}"
        if row["person"] not in ("ruslan", "elisa") or row["person"] in {a["person"] for a in areas}:
            raise StageError(f"{where}: person must be ruslan or elisa, once each, got {row['person']!r}")
        if not (re.fullmatch(r"[1-9]\d*", row["office_area"]) and re.fullmatch(r"[1-9]\d*", row["home_area"])):
            raise StageError(f"{where}: office_area and home_area must be whole square feet")
        if int(row["office_area"]) > int(row["home_area"]) or not row["evidence"]:
            raise StageError(f"{where}: the office cannot be larger than the home, and evidence is required")
        home_areas.add(row["home_area"])
        areas.append({k: row[k] for k in ("person", "office_area", "home_area")})
    if len(home_areas) > 1:
        raise StageError(f"{MANUAL_HOME_OFFICE_FILE.name}: one home, one total area; got {sorted(home_areas)}")
    if sum(int(a["office_area"]) for a in areas) > int(next(iter(home_areas), 0)):
        raise StageError(f"{MANUAL_HOME_OFFICE_FILE.name}: the offices together are larger than the home")
    return areas


def check_home_shares(home_rows, areas):
    """Each home office line's filed share must be that person's office area over the home's area, the
    figures TurboTax applies to the whole-home amounts, so the formulas and the facts cannot drift apart."""
    share = {a["person"]: Decimal(a["office_area"]) / Decimal(a["home_area"]) for a in areas}
    for r in home_rows:
        whole = abs(money(r["amount"], r["tx_id"]))
        for person in ("ruslan", "elisa"):
            got = abs(filed(r, person))
            if abs(got - whole * share[person]) > Decimal("0.000001"):
                raise StageError(f"{r['tx_id']} ({r['class']}): {person}'s home office amount {got} is not {whole} x "
                                 f"{share[person]:.6f}, the office area over the home's area in {MANUAL_HOME_OFFICE_FILE.name}")


def load_whereabouts(trips):
    """The calendar of resolve/whereabouts.py: the absences of manual-away.csv and the driven trips of
    manual-trips.csv for every person with a share on them."""
    try:
        return whereabouts.load([row for _, row in stage40_table(MANUAL_AWAY_FILE, AWAY_COLUMNS)],
                                [l for legs in trips.values() for l in legs
                                 if not l["_line"].startswith(MANUAL_LOCAL_TRIPS_FILE.name)])
    except ValueError as error:
        raise StageError(str(error))


def inconsistencies(rows, by_id, trips, where, receipts, venues):
    """Contradictions between recorded facts, found from their keys, as open-question rows of kind
    `inconsistency`, plus the `travel-day` questions (severity 3). The whereabouts records against each
    other: a person certainly away by one absence or trip and recorded elsewhere the same day. Whereabouts
    (see load_whereabouts) against: a local drive with a share for someone certainly away that day; a meal at a
    local venue (a manual-venues.csv row) while a person it is filed for was certainly away; a meal away
    from the local venues on a day no trip or absence of a person it is filed for touches; a meal split
    between both while they travelled apart. A meal at a local venue on the day a person it is filed for
    flew out or back (an absence's first or last day) is possible but a `travel-day` question to confirm
    (a driven trip's first or last day needs none: the car left from or returned to home that day).
    Offsite-session parking needs a local drive that day by the people it is filed for to a venue in
    the city the meter names, unless everyone it is filed for was travelling (trip parking). The same
    receipt document twice (same name but for the date prefix and a __N suffix, same item label) on
    one transaction."""
    out = []
    def add(file, key, amount, question, kind="inconsistency"):
        out.append({"file": file, "key": key, "kind": kind, "at_stake": amount, "question": question})
    def at(person, day):
        return f"{person} away at {' / '.join(sorted(where.away(person, day)))}"
    for a, b in where.conflicts():
        miles = sum(int(l["miles"]) for x in (a, b) if x.trip for l in trips[x.trip])
        add(a.source if a.source == b.source else f"{a.source} and {b.source}", f"{a.person} {max(a.first, b.first)}",
            miles * MILEAGE_RATE if miles else "",
            f"{a.person} is recorded at {a} and at {b} on the same day(s), one of them certainly away; fix the records")
    drives = defaultdict(list)                                     # day -> local drives (their legs)
    for trip, legs in trips.items():
        if not legs[0]["_line"].startswith(MANUAL_LOCAL_TRIPS_FILE.name):
            continue
        drives[legs[0]["_date"]].append(legs)
        shared = {p for p in PEOPLE if Decimal(legs[0][f"{p}_share"] or 0) > 0}
        gone = [p for p in sorted(shared) if where.away(p, legs[0]["_date"])]
        if gone:
            add(MANUAL_LOCAL_TRIPS_FILE.name, trip, sum(int(l["miles"]) for l in legs) * MILEAGE_RATE,
                f"a drive from home with a share for {', '.join(at(p, legs[0]['_date']) for p in gone)} that day; "
                f"decide the day's meals by rule and rerun the drafter")
    receipt_dates = {}
    for r in receipts:
        if r["tx_id"] and r["date"]:
            receipt_dates.setdefault(r["tx_id"], date.fromisoformat(r["date"]))
    cities = sorted({v["_city"] for v in venues if v["_city"]}, key=len, reverse=True)
    city_of = {f"{v['venue']}, {v['address']}": v["_city"] for v in venues}

    def travelling(r, day):
        """The people a local-venue meal is filed for who flew out or back that day (an absence's first or last
        day, not certainly away); a driven trip's first or last day needs no question, the meal was on the way."""
        return [p for p in sorted(holders(r)) if where.without_car(p, day) and not where.away(p, day)]

    def meal_problem(r, day):
        if day.year != TAX_YEAR:
            return None
        who = holders(r)
        venue = venue_for(r, venues)
        if venue:
            gone = [p for p in sorted(who) if where.away(p, day)]
            return (f"a meal at the local venue {venue['venue']} while {', '.join(at(p, day) for p in gone)}; "
                    f"whose meal, or personal? (a tx_id rule)") if gone else None
        home = [p for p in sorted(who) if not where.travel(p, day)]
        if home:
            return (f"a meal away from the local venues on a day no trip or absence of {' or '.join(home)} touches "
                    f"(a venue row if it is an offsite session, else the trip or absence that covers it)")
        if len(who) == 2 and not (where.travel("ruslan", day) & where.travel("elisa", day)):
            return (f"a meal split between both while apart (ruslan at {' / '.join(sorted(where.travel('ruslan', day)))}, "
                    f"elisa at {' / '.join(sorted(where.travel('elisa', day)))}); whose meal? (a tx_id rule)")
        return None

    for r in rows:
        if r["direction"] != "out":
            continue
        if r["class"] == MEALS_CLASS:
            day, dated = visit_date(r, receipt_dates)
            # a bank line without a date of its own may trail the visit: flag only when every day it could be is wrong
            days = [day] if dated else [day - timedelta(days=n) for n in range(POSTING_LAG + 1)]
            problems = [meal_problem(r, d) for d in days]
            label = f"{r['counterparty']} {-money(r['amount'], r['tx_id'])} on {day}{'' if dated else ' (bank date)'}"
            if all(problems):
                add(RULES_FILE.name, r["tx_id"], abs(filed(r, "ruslan")) + abs(filed(r, "elisa")), f"{label}: {problems[0]}")
            elif dated and day.year == TAX_YEAR and venue_for(r, venues) and (who := travelling(r, day)):
                trips_of = ", ".join(f"{p} flew to or back from {' / '.join(sorted(where.without_car(p, day)))}" for p in who)
                add(RULES_FILE.name, r["tx_id"], abs(filed(r, "ruslan")) + abs(filed(r, "elisa")),
                    f"{label}: a meal at the local venue {venue_for(r, venues)['venue']} on the day {trips_of} "
                    f"({MANUAL_AWAY_FILE.name}); a session before leaving or after returning is possible: confirm it, "
                    f"else decide the meal by rule", "travel-day")
        elif r["class"] == PARKING_CLASS and r["counterparty"] != TOLL_COUNTERPARTY:
            day, _ = visit_date(r, receipt_dates)
            who = holders(r)
            if who and all(where.travel(p, day) for p in who):
                continue                                           # trip parking
            label = f"{r['counterparty']} {-money(r['amount'], r['tx_id'])} on {day} ({r['description'][:40]})"
            # a drive counts for the meter only when everyone the meter is filed for has a share in it
            own = [legs for legs in drives.get(day, []) if who <= {p for p in PEOPLE if Decimal(legs[0][f"{p}_share"] or 0) > 0}]
            if not own:
                add(RULES_FILE.name, r["tx_id"], abs(money(r["amount"], r["tx_id"])),
                    f"{label}: parking claimed for an offsite session, but no local drive"
                    f"{' of ' + ' and '.join(sorted(who)) if drives.get(day) else ''}, trip or absence covers that day")
                continue
            named = [c for c in cities if c.upper() in r["description"].upper()]
            went = {city_of[e] for legs in own for l in legs for e in (l["from"], l["to"]) if city_of.get(e)}
            if named and not set(named) & went:
                add(RULES_FILE.name, r["tx_id"], abs(money(r["amount"], r["tx_id"])),
                    f"{label}: the meter is in {named[0]} but that day's drive went to {', '.join(sorted(went))}")
    # two documents of different kinds about one payment (a bill and its payment notice) are both kept; the
    # same document twice (same name but for the date prefix and a __N suffix, same item label) is not
    groups = defaultdict(list)
    for r in receipts:
        if r["tx_id"]:
            name = Path(r["receipt"])
            stem = re.sub(r"__\d+$", "", re.sub(r"^\d{4}-\d{2}-\d{2}__", "", name.stem))
            groups[(r["tx_id"], (stem + name.suffix).casefold(), r["item"])].append(name.name)
    for (tx_id, _, item), files in sorted(groups.items()):
        if len(files) > 1:
            add(stage40.RECEIPTS_FILE.name, tx_id, abs(money(by_id[tx_id]["amount"], tx_id)),
                f"{len(files)} copies of the same document with the same item ({item}) pair with one transaction: "
                f"duplicate emails to drop, or a second charge on a card outside the data; if both are wanted, say in "
                f"the item what differs ({'; '.join(files)})")
    return out


def load_open_items():
    """manual-open-items.csv: open items no input row owns (a missing account, a reconciliation, a question
    for the CPA), each with its kind, what it is worth and the question; deleted when settled."""
    out, seen = [], set()
    for n, row in stage40_table(MANUAL_OPEN_ITEMS_FILE, OPEN_ITEM_COLUMNS):
        where = f"{MANUAL_OPEN_ITEMS_FILE.name} line {n}"
        if not row["key"] or row["key"] in seen or not row["question"]:
            raise StageError(f"{where}: a unique key and a question are required")
        seen.add(row["key"])
        if row["kind"] not in OPEN_ITEM_KINDS:
            raise StageError(f"{where}: kind must be one of {sorted(OPEN_ITEM_KINDS)}, got {row['kind']!r}")
        if row["at_stake"] and not MONEY.fullmatch(row["at_stake"]):
            raise StageError(f"{where}: at_stake must be whole cents like 1234.56 or blank, got {row['at_stake']!r}")
        out.append({"file": MANUAL_OPEN_ITEMS_FILE.name, "key": row["key"], "kind": row["kind"],
                    "at_stake": Decimal(row["at_stake"]) if row["at_stake"] else "", "question": row["question"]})
    return out


def open_questions(trips, loan_todo, rows, classes, found):
    """Every open item, one row each, keyed where it lives, with a severity (1 an inconsistency between
    recorded facts, 2 data known to be missing, 3 a draft or decision to confirm) and the money at
    stake, so the list reads top-down: the inconsistencies `found` in code and the manual open items,
    then venues (questions.py decides), trips and loans whose note starts with TODO, and stage 40's
    TODO rules (drafts to accept or change; at stake: the business amount their rows carry, the
    deductible part for a deduction class, or the whole amount when the draft says not-relevant). 10-sources/tools/resolve works on the venue rows."""
    out = list(found) + load_open_items()
    local_legs = [l for legs in trips.values() for l in legs if l["_line"].startswith(MANUAL_LOCAL_TRIPS_FILE.name)]
    for _, row in stage40_table(MANUAL_VENUES_FILE, VENUE_COLUMNS):
        try:
            q = venue_question(row)
        except ValueError as error:
            raise StageError(f"{MANUAL_VENUES_FILE.name} {venue_key(row)!r}: {error}")
        if q:
            miles = sum(int(l["miles"]) for l in local_legs if any(e.startswith(f"{row['venue']}, ") for e in (l["from"], l["to"])))
            out.append({"file": MANUAL_VENUES_FILE.name, "key": venue_key(row).rstrip("|"), "kind": q[0],
                        "at_stake": miles * MILEAGE_RATE, "question": q[1]})
    for trip, legs in trips.items():
        notes = [l["note"] for l in legs if l["note"].upper().startswith("TODO")]
        if notes:
            miles = sum(int(l["miles"]) for l in legs if l["_date"].year == TAX_YEAR)
            out.append({"file": legs[0]["_line"].split(" line ")[0], "key": trip, "kind": "trip",
                        "at_stake": miles * MILEAGE_RATE, "question": notes[0]})
    for _, row in stage40_table(LOAN_INTEREST_FILE, LOAN_INTEREST_COLUMNS):
        if row["loan"] in loan_todo:
            out.append({"file": LOAN_INTEREST_FILE.name, "key": row["loan"], "kind": "loan",
                        "at_stake": Decimal(row["interest"] or 0), "question": row["note"]})
    # the rows a draft rule decides, picked as stage 40 picks them (a linked child takes its class from its parent, not a rule)
    try:
        rules, index = stage40.load_rules(stage40.load_classes())
        won = defaultdict(list)
        for r in rows:
            if r["class_rule"].split(" ")[0] not in stage40.RELATIONS and (rule := stage40.pick_rule(r, index)):
                won[rule["line"]].append(r)
    except stage40.StageError as error:
        raise StageError(str(error))
    for rule in rules:
        if rule["todo"]:
            kind = classes[rule["class"]]["kind"]
            stake = sum((abs(filed(r, "ruslan")) + abs(filed(r, "elisa")) if kind in stage40.SHARE_KINDS
                         else abs(deductible(r)) if kind == "deduction" else abs(money(r["amount"], r["tx_id"]))
                         for r in won[rule["line"]]), Decimal(0))
            key = "; ".join(f"{k}={rule[k]}" for k in RULE_PREDICATES if rule[k])
            out.append({"file": RULES_FILE.name, "key": key, "kind": "rule-draft", "at_stake": stake,
                        "question": f"{rule['class']}: {rule['note']}"})
    for q in out:
        q["severity"] = SEVERITY.get(q["kind"], 3)
    out.sort(key=lambda q: (q["severity"], -(q["at_stake"] or 0), q["file"], q["key"]))
    return out


def load_loan_interest(rows, classes):
    """Business rows for loan interest from manual-loan-interest.csv (see the docstring above).
    Returns (figures, loans whose note starts with TODO, one log line per loan)."""
    figures, todo, lines, seen, named = [], [], [], set(), set()
    accounts = {r["account"] for r in rows}
    try:
        table = stage40.read_table(LOAN_INTEREST_FILE, LOAN_INTEREST_COLUMNS)   # rejects ragged and multi-line rows
    except stage40.StageError as error:
        raise StageError(str(error))
    for n, row in table:
        where = f"{LOAN_INTEREST_FILE.name} line {n}"
        if not row["loan"] or row["loan"] in seen:
            raise StageError(f"{where}: loan must be named and appear once, got {row['loan']!r}")
        seen.add(row["loan"])
        if row["class"] not in classes:
            raise StageError(f"{where}: unknown class {row['class']!r}")
        if not row["evidence"] or not (SOURCES_DIR / row["evidence"]).is_file():
            raise StageError(f"{where}: evidence must name the file under 10-sources that supports the row, got {row['evidence']!r}")
        business = classes[row["class"]]["kind"] == "business"
        if row["interest"] and not (MONEY.fullmatch(row["interest"]) and Decimal(row["interest"]) > 0):
            raise StageError(f"{where}: interest {row['interest']!r} must be positive whole cents like 12.34")
        if business and not row["interest"]:
            raise StageError(f"{where}: a business class needs the year's interest")
        if not business and (row["ruslan_formula"] or row["elisa_formula"]):
            raise StageError(f"{where}: class {row['class']!r} is not business and must not have formulas")
        if row["account"]:
            named.add(row["account"])
            if row["account"] not in accounts:
                raise StageError(f"{where}: account {row['account']!r} is not in the data")
            own = [r for r in rows if r["account"] == row["account"]]
            stray = [r["tx_id"] for r in own if r["class"] != LOAN_PAYMENT_CLASS]
            if stray:
                raise StageError(f"{where}: rows of {row['account']} not in {LOAN_PAYMENT_CLASS}: {stray[:5]}")
            paid = sum((money(r["amount"], r["tx_id"]) for r in own), Decimal(0))
            if row["interest"] and Decimal(row["interest"]) > paid:
                raise StageError(f"{where}: interest {row['interest']} is more than the {paid} paid into {row['account']}")
        if row["note"].upper().startswith("TODO"):
            todo.append(row["loan"])
        lines.append(f"{row['loan']}: {row['interest'] or 'interest not on file'} -> {row['class']}")
        if not business:
            continue
        interest, filed = Decimal(row["interest"]), {}
        try:
            for p in ("ruslan", "elisa"):
                if row[f"{p}_formula"]:
                    tree = stage40.parse_formula(row[f"{p}_formula"], where)[0]
                    filed[p] = stage40.evaluate(tree, interest).quantize(stage40.AMOUNT_PLACES)
        except stage40.StageError as error:
            raise StageError(str(error))
        except ArithmeticError as error:
            raise StageError(f"{where}: a formula fails on {interest}: {error!r}")
        if not filed or min(filed.values()) < 0 or sum(filed.values()) > interest or not sum(filed.values()):
            raise StageError(f"{where}: a business class needs formulas giving positive amounts, at most {interest} together")
        figures.append({"class": row["class"], "counterparty": row["loan"], "amount": f"{-interest}", "tx_id": where,
                        **{f"{p}_amount": format(filed[p].normalize(), "f") if p in filed else "" for p in ("ruslan", "elisa")},
                        "receipt": row["evidence"], "notes": row["note"],
                        **{k: classes[row["class"]][k] for k in ("category", "subcategory", "form")}})
    unnamed = sorted(a for a in accounts if "-loan-" in a and a not in named)   # stage 20's account kind marker
    if unnamed:
        raise StageError(f"{LOAN_INTEREST_FILE.name}: no row for the loan account(s) {unnamed}; state each loan's interest, "
                         f"or list it with a non-business class if it is not claimed")
    return figures, todo, lines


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
    stripe = load_stripe(rows, classes)
    loans, loan_todo, loan_lines = load_loan_interest(rows, classes)

    business = [r for r in rows + stripe + loans if r["class"] and classes[r["class"]]["kind"] == "business"]
    sums = {"total": spent, "ruslan": lambda r: filed(r, "ruslan"), "elisa": lambda r: filed(r, "elisa")}
    by_class = aggregate(business, ["category", "subcategory", "class", "form"], sums, classes)
    written = [
        write("business-by-person", [{k: g[k] for k in ("ruslan", "elisa")} for g in aggregate(business, [], sums, classes)]),
        write("business-by-category", aggregate(business, ["category"], sums, classes)),
        write("business-by-subcategory", by_class),
        write("business-by-counterparty", aggregate(business, ["category", "subcategory", "class", "counterparty"], sums, classes)),
    ]

    # Home office lines must carry exactly the office-area shares TurboTax will apply (60-turbotax).
    home_classes = {cls for cls, row in classes.items() if row["form"].startswith(HOME_OFFICE_FORM)}
    areas = load_home_areas()
    check_home_shares([r for r in business if r["class"] in home_classes], areas)

    income = [r for r in rows + stripe if r["class"] and classes[r["class"]]["kind"] == "business-income"]
    income_sums = {"total": lambda r: -spent(r), "ruslan": lambda r: -filed(r, "ruslan"), "elisa": lambda r: -filed(r, "elisa")}
    written.append(write("business-income-by-counterparty", aggregate(income, ["class", "form", "counterparty"], income_sums, classes)))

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
        donations.append({"counterparty": row["charity"], "amount": "-" + row["amount"], "deductible_amount": row["amount"],
                          "receipt": row["evidence"], "tx_id": where, "manual": 1})
    donation_sums = {"total": spent, "deductible": deductible, "with_receipt": lambda r: 1 if r["receipt"] else 0, "manual": lambda r: r["manual"]}
    written.append(write("donations-by-counterparty", aggregate(donations, ["counterparty"], donation_sums, classes)))

    medical = [r for r in rows if r["class"].startswith("ded-medical")]
    written.append(write("medical-by-counterparty", aggregate(medical, ["category", "subcategory", "class", "counterparty"], {"total": spent, "deductible": deductible}, classes)))

    # the other deduction classes (today the car registration; no rule uses ded-rent): the whole amounts, the deductible part
    # stage 40 computed from the rule's deductible_formula, and the rows' notes
    other = [r for r in rows if r["class"] and classes[r["class"]]["kind"] == "deduction"
             and r["class"] != "ded-donations" and not r["class"].startswith("ded-medical")]
    keys = ["category", "subcategory", "class", "form", "counterparty"]
    notes = {}
    for r in other:
        if r["notes"] and r["notes"] not in notes.setdefault(tuple(r[k] for k in keys), []):
            notes[tuple(r[k] for k in keys)].append(r["notes"])
    deductions = aggregate(other, keys, {"total": spent, "deductible": deductible}, classes)
    for g in deductions:
        g["notes"] = " | ".join(notes.get(tuple(g[k] for k in keys), []))
    written.append(write("deductions-by-counterparty", deductions))

    transfers = aggregate([r for r in rows if r["class"] in PAIRED_CLASSES], ["class", "counterparty"], {"net": spent}, classes)
    written.append(write("transfers-net", transfers))
    sum_of = lambda rs, fn: sum((fn(r) for r in rs), Decimal(0))
    nets = {c: sum_of([g for g in transfers if g["class"] == c], lambda g: g["net"]) for c in PAIRED_CLASSES}
    nets = {c: net for c, net in nets.items() if net}
    net_lines = {c: "; ".join(f"{g['counterparty']} {g['net']:+,.2f}" for g in transfers if g["class"] == c and g["net"]) for c in nets}
    missing = [{"file": "transfers-net.csv", "key": c, "kind": "missing-data", "at_stake": abs(net),
                "question": f"nets to {net:+,.2f} instead of 0, so an account on the other side is outside the data: {net_lines[c]}"}
               for c, net in nets.items()]

    by_id = {r["tx_id"]: r for r in rows}
    receipt_rows = [row for _, row in stage40_table(stage40.RECEIPTS_FILE, stage40.RECEIPT_COLUMNS)]
    venues = compile_venues([row for _, row in stage40_table(MANUAL_VENUES_FILE, VENUE_COLUMNS)])
    trips, outside, todo = load_trips()
    check_trip_tx_ids(rows)                                            # before the drive checks read a drive's meals
    where = load_whereabouts(trips)
    receipt_dates = {}
    for r in receipt_rows:
        if r["tx_id"] and r["date"]:
            receipt_dates.setdefault(r["tx_id"], date.fromisoformat(r["date"]))
    by_date = read_csv(stage40.BY_DATE_FILE, CLASSIFIED_COLUMNS)       # the drafter's order: the day's meals in bank order
    if {r["tx_id"] for r in by_date} != set(by_id):
        raise StageError(f"{stage40.BY_DATE_FILE.name} and {CLASSIFIED_FILE.name} list different transactions; rerun stage 40")
    sessions = session_meals(by_date, receipt_dates, venues, TAX_YEAR, where)
    check_local_drives(trips, sessions, venues, where)
    written.append(write("whereabouts", where.rows()))
    by_trip, miles = [], {"ruslan": Decimal(0), "elisa": Decimal(0)}
    for trip, legs in trips.items():
        in_year = [l for l in legs if l["_date"].year == TAX_YEAR]
        total_miles = sum(int(l["miles"]) for l in in_year)
        shares = {p: total_miles * Decimal(legs[0][f"{p}_share"] or 0) for p in miles}
        for p in miles:
            miles[p] += shares[p]
        by_trip.append({"trip": trip, "first": legs[0]["date"], "last": legs[-1]["date"], "legs": len(in_year), "miles": total_miles,
                        "ruslan": whole(shares["ruslan"]), "elisa": whole(shares["elisa"]), "evidence": "; ".join(l["evidence"] for l in legs if l["evidence"]),
                        "note": "; ".join(l["note"] for l in legs if l["note"])})
    written.append(write("mileage-by-trip", by_trip))
    total_miles, commuting = load_vehicle()
    # the toll rule's formula copies the car's business-use share by hand: each person's share of a toll line
    # must be that person's business miles over the year's total, or confirming a trip leaves it stale
    for r in business:
        if r["counterparty"] == TOLL_COUNTERPARTY:
            whole_amount = abs(money(r["amount"], r["tx_id"]))
            for p in miles:
                expected = whole_amount * miles[p] / total_miles
                if abs(abs(filed(r, p)) - expected) > Decimal("0.000001") * max(whole_amount, 1):
                    raise StageError(f"{r['tx_id']} ({TOLL_COUNTERPARTY}): {p}'s share {abs(filed(r, p))} is not {whole_amount} x "
                                     f"{miles[p]}/{total_miles} business miles; update the {TOLL_COUNTERPARTY} rule's formulas")
    if sum(miles.values()) + commuting > total_miles:   # one car: both people's business miles share its total
        raise StageError(f"{MANUAL_VEHICLE_FILE.name}: {total_miles} miles driven cannot hold {sum(miles.values())} business "
                         f"and {commuting} commuting miles")
    # Schedule C Part IV takes whole miles: a person's share is rounded down, never claiming more than was driven
    whole_miles = {p: int(miles[p].to_integral_value(rounding=ROUND_FLOOR)) for p in miles}
    for p in miles:
        if whole_miles[p] != miles[p]:
            log(f"{p}: business miles {miles[p]} rounded down to {whole_miles[p]} for Schedule C Part IV")
    written.append(write("mileage-by-person", [{"person": p, "business_miles": whole_miles[p], "commuting_miles": commuting,
                                                "other_miles": total_miles - whole_miles[p] - commuting, "total_miles": total_miles}
                                               for p in miles]))
    todo_trips = len(todo)
    found = inconsistencies(rows, by_id, trips, where, receipt_rows, venues) + missing
    questions = open_questions(trips, loan_todo, rows, classes, found)
    written.append(write("open-questions", questions))

    ruslan, elisa = sum_of(business, lambda r: filed(r, "ruslan")), sum_of(business, lambda r: filed(r, "elisa"))
    log(f"Business: {sum(r.get('_count', 1) for r in business)} items, spent {sum_of(business, spent):,.2f}; "
          f"Ruslan {ruslan:,.2f}, Elisa {elisa:,.2f}, the rest is personal")
    log(f"Business income: {sum(r.get('_count', 1) for r in income)} items, received {sum_of(income, lambda r: -spent(r)):,.2f}; "
        f"Ruslan {sum_of(income, lambda r: -filed(r, 'ruslan')):,.2f}, Elisa {sum_of(income, lambda r: -filed(r, 'elisa')):,.2f}")
    log(f"Deductible part: donations {len(donations)} rows, {sum_of(donations, deductible):,.2f}; medical {len(medical)} rows, "
        f"{sum_of(medical, deductible):,.2f}; other deductions {len(other)} rows, {sum_of(other, deductible):,.2f} "
        f"(paid {sum_of(donations, spent):,.2f}, {sum_of(medical, spent):,.2f}, {sum_of(other, spent):,.2f})")
    log(f"Mileage: {len(by_trip)} trips, {sum(t['miles'] for t in by_trip)} miles in {TAX_YEAR}; Ruslan {whole_miles['ruslan']:,}, "
          f"Elisa {whole_miles['elisa']:,}"
          + (f"; {outside} leg(s) outside {TAX_YEAR} left out" if outside else "") + (f"; {todo_trips} trip(s) still TODO" if todo_trips else ""))
    log(f"Vehicle (manual-vehicle.csv): {total_miles:,} miles driven, {commuting:,} commuting; other miles Ruslan "
        f"{total_miles - whole_miles['ruslan'] - commuting:,}, Elisa {total_miles - whole_miles['elisa'] - commuting:,}")
    log("Home office areas (manual-home-office.csv): " + "; ".join(f"{a['person']} {a['office_area']} of {a['home_area']} sq ft" for a in areas))
    log("Loan interest (lenders' figures): " + "; ".join(loan_lines))
    for c, net in nets.items():
        log(f"WARNING {c} nets to {net:+,.2f} instead of 0 (an account outside the data?): {net_lines[c]}")
    kinds = defaultdict(int)
    for q in questions:
        kinds[q["kind"]] += 1
    by_severity = sorted(kinds.items(), key=lambda kv: (SEVERITY.get(kv[0], 3), kv[0]))
    log(f"Open questions (open-questions.csv, by severity): {len(questions)}" + (": " + ", ".join(f"{k} {n}" for k, n in by_severity) if kinds else ""))
    for q in questions:
        if q["severity"] <= 2:
            log(f"  {'INCONSISTENCY' if q['severity'] == 1 else 'MISSING'} {q['file']} {q['key']}: {q['question']}")
    log("Wrote " + ", ".join(str(p.relative_to(ROOT)) for p in written))
    pending = sum(1 for r in rows if not r["class"] or r["class"] == "unclear")
    open_venues = sum(1 for q in questions if q["file"] == MANUAL_VENUES_FILE.name)
    found_n, manual_n = sum(1 for q in found if q["kind"] == "inconsistency"), sum(1 for q in questions if q["file"] == MANUAL_OPEN_ITEMS_FILE.name)
    if pending or todo_trips or loan_todo or nets or open_venues or found_n or manual_n:
        reasons = ([f"{found_n} inconsistenc{'y' if found_n == 1 else 'ies'} between recorded facts"] if found_n else []) \
                  + ([f"{manual_n} open item(s) in {MANUAL_OPEN_ITEMS_FILE.name}"] if manual_n else []) \
                  + ([f"{pending} rows are unreviewed or unclear and feed nothing"] if pending else []) \
                  + ([f"{open_venues} venue question(s) open"] if open_venues else []) \
                  + ([f"{todo_trips} trip(s) carry a TODO"] if todo_trips else []) \
                  + ([f"loan interest TODO: {', '.join(loan_todo)}"] if loan_todo else []) \
                  + [f"{c} nets to {net:+,.2f}" for c, net in nets.items()]
        log("PROVISIONAL: " + "; ".join(reasons))
    else:
        log("FINAL: every row has a class, no inconsistency or missing data, no trip, loan, venue or manual open item, "
            "transfers and card and loan payments net to zero (stage 40's TODO notes and warnings are its own verdict)")
    log.write(LOG_FILE)


if __name__ == "__main__":
    try:
        main()
    except StageError as error:
        log(f"ERROR: {error}")          # the tracked log then says the last run failed, not a stale verdict
        log.write(LOG_FILE)
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)
