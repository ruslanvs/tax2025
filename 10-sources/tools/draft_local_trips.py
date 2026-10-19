#!/usr/bin/env python3
"""One-time draft of the local drives to offsite sessions: 10-sources/shared/manual-local-trips.csv.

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
- 10-sources/shared/manual-trips.csv                      days on a business trip are skipped

Visit date: the receipt's date when a receipt is paired, else, for a card account, the date
the export gives (card exports give the transaction date: on the Citi card statements every
line whose Sale and Post dates differ sits in the export on its Sale date; that is the
settlement day, the visit day for card-reader payments and often a day later for a tipped
sit-down meal, which a receipt corrects), else the MM/DD a
bank account's card description carries, else the bank date. A bank-account line with no date
of its own posted within three days after a trip ends belongs to that trip (posting lag) and is
skipped. Local means a venue row
matches: a `biz-meals` line in Orange County without one stops the run, so a new venue is
added to manual-venues.csv first; lines outside Orange County are trip meals and ignored
unless a venue row names them.

Distances and routes as in draft_trips.py (a venue's checked lat/lon, else Nominatim geocoding; OSRM driving distance,
Google Maps link per leg, both through curl). The `geocoded` column carries the venue
file's precision, not the geocoder's. A trip's note starts with TODO and names the open
question of every venue row behind one of the day's charges (resolve/questions.py decides what
is open: an imprecise address, missing evidence, an explicit question); a trip whose venues are
all settled reads "offsite session". What settled a venue is the venue row's basis and evidence.

The output is a source like any other: run once, review, commit; rerun only when the meals
or the venues change (the file is rewritten).

Usage: python3 10-sources/tools/draft_local_trips.py
"""

import csv
import re
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from draft_trips import ToolError, geocode, maps_link, miles_between, TRIP_COLUMNS   # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent / "resolve"))
from questions import venue_key, venue_question   # noqa: E402

SOURCES_DIR = Path(__file__).resolve().parent.parent
ROOT = SOURCES_DIR.parent
CLASSIFIED = ROOT / "40-classification" / "classified-transactions-by-date.csv"
RECEIPTS = ROOT / "40-classification" / "manual-receipts.csv"
VENUES = SOURCES_DIR / "shared" / "manual-venues.csv"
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
MEALS_CLASS = "biz-meals"
POSTING_LAG = 3
SETTLED = "offsite session"
OC = re.compile(r"IRVINE|TUSTIN|LAKE ?FOREST|LAGUNA|MISSION VIEJO|RANCHO MISSIO|ALISO|SANTA ANA|COSTA MESA|NEWPORT|"
                r"ORANGE|FOUNTAIN VAL|HUNTINGTON|ANAHEIM|DANA POINT|SAN CLEMENTE|LADERA|FOOTHILL RANCH|TRABUCO|"
                r"SAN JUAN CAP|YORBA|FULLERTON|GARDEN GROVE|CORONA DEL MAR|gosq\.com", re.I)
DESCRIPTION_DATE = re.compile(r"(?:Purchase |\s)(\d\d)/(\d\d)(?:\s|$)")


_miles = {}


def miles(a, b):
    """OSRM driving miles, cached: most session days repeat the same legs."""
    if (a, b) not in _miles:
        _miles[(a, b)] = miles_between(a, b)
    return _miles[(a, b)]


def read(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def trip_days():
    """Days on a business trip, and the days just after one (for bank-account lines without a date)."""
    spans = defaultdict(list)
    for row in read(TRIPS):
        if row["trip"]:
            spans[row["trip"]].append(date.fromisoformat(row["date"]))
    away, after = set(), set()
    for days in spans.values():
        day = min(days)
        while day <= max(days):
            away.add(day)
            day += timedelta(days=1)
        after |= {max(days) + timedelta(days=n) for n in range(1, POSTING_LAG + 1)}
    return away, after


def visit_date(row, receipt_dates):
    """(date, dated): dated is False when only the bank date was available."""
    if row["tx_id"] in receipt_dates:
        return receipt_dates[row["tx_id"]], True
    bank = date.fromisoformat(row["date"])
    if "card" in row["account"]:                       # card exports give the transaction date (stage 20's account kind)
        return bank, True
    m = DESCRIPTION_DATE.search(row["description"])
    if m:
        try:
            day = date(bank.year, int(m.group(1)), int(m.group(2)))
        except ValueError:                                 # an MM/DD-looking number that is no date
            return bank, False
        if day > bank:
            day = date(bank.year - 1, day.month, day.day)
        if (bank - day).days <= 10:
            return day, True
    return bank, False


def main():
    venues = read(VENUES)
    for v in venues:
        v["_re"] = re.compile(v["match"], re.I) if v["match"] else None
    receipt_dates = {}
    for r in read(RECEIPTS):
        if r["tx_id"] and r["date"]:
            receipt_dates.setdefault(r["tx_id"], date.fromisoformat(r["date"]))
    away, after = trip_days()
    sessions = defaultdict(list)                                  # visit date -> [(venue row, meal row)]
    for row in read(CLASSIFIED):
        if row["class"] != MEALS_CLASS or row["direction"] != "out":
            continue
        venue = next((v for v in venues if v["counterparty"] == row["counterparty"]
                      and (v["_re"] is None or v["_re"].search(row["description"]))), None)
        if venue is None:
            if OC.search(row["description"]):
                raise ToolError(f"no venue in {VENUES.name} for {row['counterparty']!r} ({row['description']!r}); add one")
            continue                                              # a meal on a trip
        day, dated = visit_date(row, receipt_dates)
        if day.year != TAX_YEAR or day in away or (not dated and day in after):
            continue
        sessions[day].append((venue, row))
    rows = []
    for day in sorted(sessions):
        stops, meals = [], []
        for venue, meal in sessions[day]:
            if not stops or stops[-1]["venue"] != venue["venue"]:
                if venue["venue"] in (s["venue"] for s in stops):
                    continue                                      # back at a venue already visited that day
                stops.append(venue)
            meals.append((f"{meal['counterparty']} {meal['amount'][1:]}", meal["tx_id"]))
        names = " + ".join(s["venue"] for s in stops)
        route, seen = [], set()                                   # venues known only to the same city or address: one stop
        for s in stops:
            if s["address"] not in seen:
                route.append(s)
                seen.add(s["address"])
        trip = f"{day.isoformat()} offsite: {names}"
        try:
            todo = [f"{venue_key(v).rstrip('|')}: {q[1]}" for v, _ in sessions[day] if (q := venue_question(v))]   # every charge's venue, not only the stops
        except ValueError as error:
            raise ToolError(f"{VENUES.name}: {error}")
        note = "TODO venue " + "; ".join(dict.fromkeys(todo)) if todo else SETTLED
        points = [(HOME, HOME_ADDRESS, "address", HOME_AT)] \
            + [(f"{s['venue']}, {s['address']}", s["address"], s["precision"], (s["lon"], s["lat"]) if s["lat"] else None) for s in route] \
            + [(HOME, HOME_ADDRESS, "address", HOME_AT)]
        for i, ((a_label, a_addr, a_prec, a_at), (b_label, b_addr, b_prec, b_at)) in enumerate(zip(points, points[1:])):
            # a venue's checked door (lat/lon) wins: re-geocoding its address can land on the street's midpoint
            ga = a_at or geocode(a_label.split(",")[0], a_addr)[:2]
            gb = b_at or geocode(b_label.split(",")[0], b_addr)[:2]
            rows.append({"trip": trip, "date": day.isoformat(), "from": a_label, "to": b_label,
                         "miles": miles(ga, gb), "geocoded": f"{a_prec}/{b_prec}", "route": maps_link(a_addr, b_addr),
                         "evidence": "; ".join(label for label, _ in meals) if i == 0 else "",
                         "tx_ids": " ".join(tx_id for _, tx_id in meals) if i == 0 else "", "ruslan_share": "0.5", "elisa_share": "0.5",
                         "note": note if i == 0 else ""})
    with open(OUTPUT, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=TRIP_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    total = sum(int(r["miles"]) for r in rows)
    print(f"wrote {OUTPUT.relative_to(ROOT)}: {len(sessions)} session days, {len(rows)} legs, {total} miles")


if __name__ == "__main__":
    try:
        main()
    except ToolError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)
