"""What is open about a hand-maintained fact, derived from its fields: one definition shared by
stage 50 (which lists and counts the open questions) and resolve.py (which works on them).

A venue row (10-sources/shared/manual-venues.csv) is settled when its `question` is blank and its
fields carry their own proof:
- `precision` is `address` (a city centre or a name is not a place one drove to);
- `lat`/`lon` hold the door (the drives are routed from them, never from a re-geocoded address);
- `basis` names where the address comes from, with the evidence that basis requires:
  user    a `checked` date (the user stated or confirmed it);
  map     an OpenStreetMap or Google Maps link in `evidence`;
  web     a URL in `evidence` and a `checked` date;
  document  a file under 10-sources named first in `evidence` (a receipt that prints the address);
  bank    only the card descriptor: never enough for an address.
An explicit `question` reads `<kind>: <text>`; a derived one gets its kind from what is missing.

Also here, shared by stage 50 and 10-sources/tools/draft_local_trips.py, so the drafter and the
checks cannot disagree: the day a transaction's visit took place (visit_date), which meals make a
local session day and what drive the drafter writes for it (session_meals, session). Who was away
when is whereabouts.py, next to this file.
"""

import re
from datetime import date
from decimal import Decimal
from pathlib import Path

from whereabouts import PEOPLE, AWAY_FILE

SOURCES = Path(__file__).resolve().parent.parent.parent

VENUE_COLUMNS = ["counterparty", "match", "venue", "address", "precision", "basis", "lat", "lon",
                 "evidence", "checked", "question", "note"]
BASES = {"user", "map", "web", "document", "bank"}
KINDS = {"venue-address", "venue-evidence", "chain-branch"}
PRECISIONS = {"address", "name", "city"}
URL = re.compile(r"https?://\S+")
MAP_URL = re.compile(r"https?://(www\.openstreetmap\.org/|maps\.app\.goo\.gl/|www\.google\.com/maps/)\S+")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
DESCRIPTION_DATE = re.compile(r"(?:Purchase |\s)(\d\d)/(\d\d)(?:\s|$)")
MEALS_CLASS = "biz-meals"
SETTLED = "offsite session"                              # a drive's note when nothing is open
STATE = re.compile(r"[A-Z]{2}")


def venue_key(row):
    return f"{row['counterparty']}|{row['match']}"


def venue_question(row):
    """(kind, question) for an open venue row, else None. Raises ValueError on a malformed row."""
    if row["basis"] not in BASES:
        raise ValueError(f"basis must be one of {sorted(BASES)}, got {row['basis']!r}")
    if row["precision"] not in PRECISIONS:
        raise ValueError(f"precision must be one of {sorted(PRECISIONS)}, got {row['precision']!r}")
    if row["lat"] or row["lon"]:                          # Southern California: a swapped or mistyped pair fails here
        try:
            lat, lon = float(row["lat"]), float(row["lon"])
        except ValueError:
            raise ValueError(f"lat/lon must be numbers, got {row['lat']!r}, {row['lon']!r}")
        if not (32 <= lat <= 42 and -125 <= lon <= -114):
            raise ValueError(f"lat/lon {lat}, {lon} are not in California")
    if row["question"]:
        kind, _, text = row["question"].partition(": ")
        if kind not in KINDS or not text:
            raise ValueError(f"question must read '<kind>: <text>' with a kind in {sorted(KINDS)}, got {row['question']!r}")
        return kind, text
    if row["precision"] != "address":
        return "venue-address", f"located only to the {row['precision']} ({row['address']}); which street address?"
    if row["basis"] == "bank":
        return "venue-address", "the card descriptor names no street address"
    if not (row["lat"] and row["lon"]):
        return "venue-evidence", "no coordinates for the door; the drives would be routed from a re-geocoded address"
    if row["basis"] == "user" and not DATE.fullmatch(row["checked"]):
        return "venue-evidence", "user-stated address without the date it was confirmed"
    if row["basis"] == "map" and not MAP_URL.search(row["evidence"]):
        return "venue-evidence", "map basis without an OpenStreetMap or Google Maps link"
    if row["basis"] == "web" and not (URL.search(row["evidence"]) and DATE.fullmatch(row["checked"])):
        return "venue-evidence", "web basis without a URL and a checked date"
    if row["basis"] == "document" and not (SOURCES / row["evidence"].split(";")[0].split(" (")[0].strip()).is_file():
        return "venue-evidence", "document basis without the file under 10-sources first in evidence"
    return None


def holders(row):
    """The people a classified row gives a business amount to (ruslan_amount / elisa_amount > 0)."""
    return {p for p in PEOPLE if row[f"{p}_amount"] and Decimal(row[f"{p}_amount"]) > 0}


def compile_venues(rows):
    """Prepare manual-venues.csv rows for venue_for: the match regex and the city of the address
    (`<street>, <city>, <state>, ...`, the part before the two-letter state; a city-only address is
    `<city>, <state>`)."""
    for v in rows:
        v["_re"] = re.compile(v["match"], re.I) if v["match"] else None
        parts = [p.strip() for p in v["address"].split(",")]
        state = next((i for i, p in enumerate(parts) if STATE.fullmatch(p)), None)   # the city is the part before the state
        v["_city"] = parts[state - 1] if state else (parts[1] if len(parts) > 1 else "")
    return rows


def venue_for(row, venues):
    """The venue row of a transaction's counterparty (and description, for a chain), else None."""
    return next((v for v in venues if v["counterparty"] == row["counterparty"]
                 and (v["_re"] is None or v["_re"].search(row["description"]))), None)


def visit_date(row, receipt_dates):
    """The day a transaction's visit took place: the paired receipt's date, else a card export's date
    (card exports give the transaction date), else the MM/DD a bank account's card description
    carries, else the bank date. Returns (date, dated); dated is False when only the bank date was
    available."""
    if row["tx_id"] in receipt_dates:
        return receipt_dates[row["tx_id"]], True
    bank = date.fromisoformat(row["date"])
    if "card" in row["account"]:                       # stage 20's account kind marker
        return bank, True
    m = DESCRIPTION_DATE.search(row["description"])
    if m:
        try:
            day = date(bank.year, int(m.group(1)), int(m.group(2)))
            if day > bank:
                day = date(bank.year - 1, day.month, day.day)
        except ValueError:                                 # an MM/DD-looking number that is no date (Feb 29 included)
            return bank, False
        if (bank - day).days <= 10:
            return day, True
    return bank, False


def session_people(meals):
    """Whose session a day's meals describe: the people every meal gives a business amount to, or
    None when the meals disagree."""
    sets = {frozenset(holders(m)) for m in meals}
    people = set(next(iter(sets))) if len(sets) == 1 else None
    return people or None


def session_meals(rows, receipt_dates, venues, year, where):
    """The biz-meals lines that make the local session days: {day: [meal rows in bank order]}. A line
    counts when a venue row matches it (else it is a trip meal), its visit falls in `year`, and the car
    was home (`where`, a whereabouts.Whereabouts): not a day a driven trip touches (a stop on the way
    out or back is a detour of the trip's leg, not a drive of its own), nor, for a bank-account line
    without a date of its own, the days just after a trip or absence (the posting lag)."""
    sessions = {}
    for row in rows:
        if row["class"] != MEALS_CLASS or row["direction"] != "out" or venue_for(row, venues) is None:
            continue
        day, dated = visit_date(row, receipt_dates)
        if day.year != year or where.car_away(day) or (not dated and where.lag(day)):
            continue
        sessions.setdefault(day, []).append(row)
    return sessions


def session(day, meals, venues, where):
    """The local drive a session day gets, as the drafter writes it and stage 50 expects it: None when
    nobody who could have held the session was home (every person the meals are filed for certainly
    away; stage 50 lists the meals as inconsistencies), else a dict with `trip` (the id), `route`
    (the venue rows to drive to, one per address, in bank order), `stops` (their labels), `note` and
    `share` (0.5/0.5 when every meal is both people's or they disagree, 1 for one person's). The note
    starts with TODO and says why when a venue of a meal has an open question, a person was certainly
    away, a person was travelling (the day of leaving or returning, so a session is possible but to
    confirm) or the meals disagree on whose session it was; else it reads SETTLED. Raises ValueError
    on a malformed venue row."""
    pairs = [(venue_for(m, venues), m) for m in meals]
    stops, route, seen = [], [], set()
    for venue, _ in pairs:
        if venue["venue"] not in (s["venue"] for s in stops):          # back at a venue already visited: no new stop
            stops.append(venue)
            if venue["address"] not in seen:                          # venues at one address: one stop
                route.append(venue)
                seen.add(venue["address"])
    people = session_people(meals)
    could = people or set(PEOPLE)
    gone = {p for p in could if where.away(p, day)}
    if gone == could:
        return None
    travelling = {p for p in could - gone if where.without_car(p, day)}
    at = lambda places, who: ", ".join(f"{p} at {' / '.join(sorted(places(p, day)))}" for p in sorted(who))
    parts = []
    todo = [f"{venue_key(v).rstrip('|')}: {q[1]}" for v, _ in pairs if (q := venue_question(v))]   # every charge's venue, not only the stops
    if todo:
        parts.append("venue " + "; ".join(dict.fromkeys(todo)))
    if gone:
        parts.append(f"away: {at(where.away, gone)} that day ({AWAY_FILE}); a session here is impossible for them, decide the day's meals by rule")
    if travelling:
        parts.append(f"travel: {at(where.without_car, travelling)} that day, the day of leaving or returning ({AWAY_FILE}); a session here was possible, confirm it")
    if people is None:
        parts.append("shares: the day's meals split differently; whose session?")
    return {"trip": f"{day.isoformat()} offsite: {' + '.join(s['venue'] for s in stops)}", "route": route,
            "stops": [f"{s['venue']}, {s['address']}" for s in route],
            "note": "TODO " + " | ".join(parts) if parts else SETTLED,
            "share": {p: (f"{1 / len(people):g}" if p in people else "0") for p in PEOPLE} if people else {p: "0.5" for p in PEOPLE}}
