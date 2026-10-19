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
"""

import re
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
