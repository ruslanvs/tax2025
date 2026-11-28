#!/usr/bin/env python3
"""Draft of the local drives to offsite sessions: 10-sources/shared/manual-local-trips.csv.

The home office is the principal place of business, so the drive from home to an offsite
session (a `biz-meals` line in Orange County, or a receipted local day trip such as
Shutters in Santa Monica) and back is business mileage. Each session day becomes one trip:
Home -> each venue of the day, in the bank's order -> Home, one leg per hop, in the same
columns as manual-trips.csv, split 50/50 like the meals.

Inputs:
- 40-classification/classified-transactions-by-date.csv  the `biz-meals` lines
- 40-classification/manual-receipts.csv                   a paired receipt's date is the visit date
- 10-sources/shared/manual-venues.csv                     counterparty, match (regex on the
                                                          description, blank = any), venue,
                                                          address, precision, evidence, note
- 10-sources/shared/manual-trips.csv                      days a driven trip touches get no drive
- 10-sources/shared/manual-away.csv                       who was away from home when

Visit date: the receipt's date when a receipt is paired, else, for a card account, the date
the export gives (card exports give the transaction date: on the Citi card statements every
line whose Sale and Post dates differ sits in the export on its Sale date; that is the
settlement day, the visit day for card-reader payments and often a day later for a tipped
sit-down meal, which a receipt corrects), else the MM/DD a
bank account's card description carries, else the bank date. Local means a venue row
matches: a `biz-meals` line in Orange County without one stops the run, so a new venue is
added to manual-venues.csv first; lines outside Orange County are trip meals and ignored
unless a venue row names them.

Which days get a drive and what it says is one definition with stage 50, in resolve/questions.py
(session_meals, session): no drive on a day a driven trip of manual-trips.csv touches (the car was
on the trip; a stop on the way out or back is a detour of the trip's leg), nor for a bank-account
line without a date of its own posted within three days after a trip or absence (posting lag), nor
when everyone the day's meals are filed for was certainly away (an absence's interior days; stage
50 lists such meals as inconsistencies). A drive's shares follow its meals: 0.5/0.5 when every
meal is both people's, 1 when they are one person's. Its note starts with TODO and says why when
a venue row behind one of the day's charges has an open question (resolve/questions.py decides
what is open: an imprecise address, missing evidence, an explicit question), a person was
certainly away, a person was travelling (the day of leaving or returning, so a session was
possible but is to confirm) or the day's meals disagree on whose session it was; a drive with
nothing open reads "offsite session". Absences that contradict each other or a driven trip (a
person certainly away by one record and recorded elsewhere) stop the tool.

Distances and routes as in draft_trips.py (a venue's checked lat/lon, else Nominatim geocoding; OSRM driving distance,
Google Maps link per leg, both through curl). The `geocoded` column carries the venue
file's precision, not the geocoder's.

The output is a source like any other: review and commit it; the tool is repeatable and rewrites
the file, so rerun it whenever the meals, the venues, the trips or the absences change, and
correct those, not the output. Stage 50 stops when the file no longer matches them.

Usage: python3 10-sources/tools/draft_local_trips.py
"""

import csv
import re
import sys
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from draft_trips import ToolError, geocode, maps_link, miles_between, TRIP_COLUMNS   # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent / "resolve"))
from questions import (absences, whereabouts, conflicts, days, session_meals, session, compile_venues, venue_for,   # noqa: E402
                       PEOPLE, TRIPS_FILE as TRIPS_SOURCE)

SOURCES_DIR = Path(__file__).resolve().parent.parent
ROOT = SOURCES_DIR.parent
CLASSIFIED = ROOT / "40-classification" / "classified-transactions-by-date.csv"
RECEIPTS = ROOT / "40-classification" / "manual-receipts.csv"
VENUES = SOURCES_DIR / "shared" / "manual-venues.csv"
AWAY = SOURCES_DIR / "shared" / "manual-away.csv"
TRIPS = SOURCES_DIR / "shared" / "manual-trips.csv"
OUTPUT = SOURCES_DIR / "shared" / "manual-local-trips.csv"
TAX_YEAR = 2025
HOME_ADDRESS = "141 Baluster, Irvine, CA, 92618"
HOME = "Home, " + HOME_ADDRESS
# (lon, lat) of Home's door, or None to geocode the address. Nominatim knows only the street Baluster
# (33.66662, -117.71573), the point the user confirmed the distances with on 2026-10-15; the Census
# geocoder's door (33.67009, -117.71293) lies 464 m away and adds 1-3 miles to every leg. Set it from
# a Google Maps pin of the house when there is one.
HOME_AT = None
POSTING_LAG = 3
OC = re.compile(r"IRVINE|TUSTIN|LAKE ?FOREST|LAGUNA|MISSION VIEJO|RANCHO MISSIO|ALISO|SANTA ANA|COSTA MESA|NEWPORT|"
                r"ORANGE|FOUNTAIN VAL|HUNTINGTON|ANAHEIM|DANA POINT|SAN CLEMENTE|LADERA|FOOTHILL RANCH|TRABUCO|"
                r"SAN JUAN CAP|YORBA|FULLERTON|GARDEN GROVE|CORONA DEL MAR|BREA|BUENA PARK|CYPRESS|WESTMINSTER|"
                r"SEAL BEACH|STANTON|PLACENTIA|LA HABRA|LOS ALAMITOS|LA PALMA|VILLA PARK|RANCHO SANTA M|MIDWAY CITY|"
                r"gosq\.com", re.I)


_miles = {}


def miles(a, b):
    """OSRM driving miles, cached: most session days repeat the same legs."""
    if (a, b) not in _miles:
        _miles[(a, b)] = miles_between(a, b)
    return _miles[(a, b)]


def read(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def trip_spans():
    """The driven trips as whereabouts spans, one per person with a share: (person, first, last, `trip <id>`, source)."""
    legs = defaultdict(list)
    for row in read(TRIPS):
        if row["trip"]:
            legs[row["trip"]].append(row)
    spans = []
    for trip, rows in legs.items():
        first, last = min(date.fromisoformat(r["date"]) for r in rows), max(date.fromisoformat(r["date"]) for r in rows)
        spans += [(p, first, last, f"trip {trip}", TRIPS_SOURCE) for p in PEOPLE if Decimal(rows[0][f"{p}_share"] or 0) > 0]
    return spans, {d for rows in legs.values() for d in days(min(date.fromisoformat(r["date"]) for r in rows), max(date.fromisoformat(r["date"]) for r in rows))}


def main():
    venues = compile_venues(read(VENUES))
    receipt_dates = {}
    for r in read(RECEIPTS):
        if r["tx_id"] and r["date"]:
            receipt_dates.setdefault(r["tx_id"], date.fromisoformat(r["date"]))
    try:
        spans = absences(read(AWAY))                                  # who was away when, flown trips included
    except ValueError as error:
        raise ToolError(f"{AWAY.name}: {error}")
    trips, car_days = trip_spans()
    spans += trips
    for a, b in conflicts(spans):
        raise ToolError(f"{a[0]} is recorded at {a[3]!r} ({a[4]}, {a[1]} to {a[2]}) and at {b[3]!r} ({b[4]}, {b[1]} to {b[2]}); fix the records")
    away, travel = whereabouts(spans)
    lag_days = {last + timedelta(days=n) for _, _, last, _, _ in spans for n in range(1, POSTING_LAG + 1)}
    meals = []
    for row in read(CLASSIFIED):
        if row["class"] != "biz-meals" or row["direction"] != "out":
            continue
        if venue_for(row, venues) is None and OC.search(row["description"]):
            raise ToolError(f"no venue in {VENUES.name} for {row['counterparty']!r} ({row['description']!r}); add one")
        meals.append(row)
    sessions = session_meals(meals, receipt_dates, venues, TAX_YEAR, car_days, lag_days)
    rows = []
    for day in sorted(sessions):
        try:
            drive = session(day, sessions[day], venues, away, travel)
        except ValueError as error:
            raise ToolError(f"{VENUES.name}: {error}")
        if drive is None:
            continue                                                  # nobody who could have held the session was home
        labels = [(f"{m['counterparty']} {m['amount'][1:]}", m["tx_id"]) for m in sessions[day]]
        points = [(HOME, HOME_ADDRESS, "address", HOME_AT)] \
            + [(label, s["address"], s["precision"], (s["lon"], s["lat"]) if s["lat"] else None) for label, s in zip(drive["stops"], drive["route"])] \
            + [(HOME, HOME_ADDRESS, "address", HOME_AT)]
        for i, ((a_label, a_addr, a_prec, a_at), (b_label, b_addr, b_prec, b_at)) in enumerate(zip(points, points[1:])):
            # a venue's checked door (lat/lon) wins: re-geocoding its address can land on the street's midpoint
            ga = a_at or geocode(a_label.split(",")[0], a_addr)[:2]
            gb = b_at or geocode(b_label.split(",")[0], b_addr)[:2]
            rows.append({"trip": drive["trip"], "date": day.isoformat(), "from": a_label, "to": b_label,
                         "miles": miles(ga, gb), "geocoded": f"{a_prec}/{b_prec}", "route": maps_link(a_addr, b_addr),
                         "evidence": "; ".join(label for label, _ in labels) if i == 0 else "",
                         "tx_ids": " ".join(tx_id for _, tx_id in labels) if i == 0 else "",
                         "ruslan_share": drive["share"]["ruslan"], "elisa_share": drive["share"]["elisa"],
                         "note": drive["note"] if i == 0 else ""})
    with open(OUTPUT, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=TRIP_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    total = sum(int(r["miles"]) for r in rows)
    print(f"wrote {OUTPUT.relative_to(ROOT)}: {len({r['date'] for r in rows})} session days, {len(rows)} legs, {total} miles")


if __name__ == "__main__":
    try:
        main()
    except ToolError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)
