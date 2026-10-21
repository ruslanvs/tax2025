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

Also here, shared by stage 50 and 10-sources/tools/draft_local_trips.py: who was away when
(10-sources/shared/manual-away.csv), the day a transaction's visit took place, and whose session a
day's meals describe, so the drafter and the checks cannot disagree.
"""

import re
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

SOURCES = Path(__file__).resolve().parent.parent.parent

VENUE_COLUMNS = ["counterparty", "match", "venue", "address", "precision", "basis", "lat", "lon",
                 "evidence", "checked", "question", "note"]
BASES = {"user", "map", "web", "document", "bank"}
KINDS = {"venue-address", "venue-evidence", "chain-branch"}
PRECISIONS = {"address", "name", "city"}
URL = re.compile(r"https?://\S+")
MAP_URL = re.compile(r"https?://(www\.openstreetmap\.org/|maps\.app\.goo\.gl/|www\.google\.com/maps/)\S+")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
AWAY_COLUMNS = ["person", "from", "to", "where", "evidence", "note"]
PEOPLE = ("ruslan", "elisa")
DESCRIPTION_DATE = re.compile(r"(?:Purchase |\s)(\d\d)/(\d\d)(?:\s|$)")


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


def load_away(rows):
    """Whereabouts: {person: {day: {place}}} from the rows of 10-sources/shared/manual-away.csv (person,
    from, to, where, evidence, note): every absence from home, flown trips included, with the place
    (people together write the same `where`) and the file under 10-sources that dates it. A day
    without an entry means at home. Driven trips are added by add_absence. Raises ValueError on a
    malformed row."""
    where = {p: {} for p in PEOPLE}
    for row in rows:
        if row["person"] not in PEOPLE:
            raise ValueError(f"person must be one of {PEOPLE}, got {row['person']!r}")
        try:
            first, last = date.fromisoformat(row["from"]), date.fromisoformat(row["to"])
        except ValueError:
            raise ValueError(f"from and to must be YYYY-MM-DD, got {row['from']!r} and {row['to']!r}")
        if last < first:
            raise ValueError(f"{row['person']}: to {row['to']} is before from {row['from']}")
        if not row["where"]:
            raise ValueError(f"{row['person']} {row['from']}: where is required (the place, the same text for people together)")
        if not row["evidence"] or not (SOURCES / row["evidence"]).is_file():
            raise ValueError(f"{row['person']} {row['from']}: evidence must name a file under 10-sources, got {row['evidence']!r}")
        add_absence(where, row["person"], first, last, row["where"])
    return where


def add_absence(where, person, first, last, place):
    """Mark `person` away at `place` from `first` to `last` inclusive."""
    day = first
    while day <= last:
        where[person].setdefault(day, set()).add(place)
        day += timedelta(days=1)


def places(where, person, day):
    """Where the person was on `day`: a set of places, empty at home."""
    return where[person].get(day, set())


def away_on(where, day):
    """The people away from home on `day`."""
    return {p for p in PEOPLE if places(where, p, day)}


def holders(row):
    """The people a classified row gives a business amount to (ruslan_amount / elisa_amount > 0)."""
    return {p for p in PEOPLE if row[f"{p}_amount"] and Decimal(row[f"{p}_amount"]) > 0}


def compile_venues(rows):
    """Prepare manual-venues.csv rows for venue_for: the match regex and the city of the address
    (`<street>, <city>, ...`)."""
    for v in rows:
        v["_re"] = re.compile(v["match"], re.I) if v["match"] else None
        parts = [p.strip() for p in v["address"].split(",")]
        v["_city"] = parts[1] if len(parts) > 1 else ""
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
