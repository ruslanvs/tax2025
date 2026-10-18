#!/usr/bin/env python3
"""One-time: draft 10-sources/shared/manual-trips.csv from the hotel stays.

Stays come from the Expedia receipts in 10-sources/shared/receipts/expedia/ (hotel, street
address, check-in and check-out are printed on each; the address line says whether the
stay is in the United States) and from 10-sources/shared/manual-stays.csv
(hotel,address,checkin,checkout,evidence,note) for stays booked directly, US addresses
only. Stays outside the United States are listed and skipped (no driving). A stay whose
address cannot be read stops the tool. Consecutive stays (next check-in on or before the previous check-out) form one
trip, named by its start date and the city of the stay farthest from home; every trip
starts and ends at HOME.

Each leg is geocoded with Nominatim (OpenStreetMap) and routed with the public OSRM
router, both through curl; the `geocoded` column says how precisely each end was found
(address, name, or city centre), and `route` is the Google Maps directions link to check
the figure by hand. Miles are whole numbers.

The draft is written once; if manual-trips.csv exists the tool stops. Review it, correct
stops the hotels do not reveal, enter miles you disagree with, set the shares, drop the
TODO prefix once a trip is confirmed. Needs curl and pdftotext, and network access.

Usage: python3 10-sources/tools/draft_trips.py
"""

import csv
import json
import re
import subprocess
import sys
import time
import urllib.parse
from datetime import date, timedelta
from pathlib import Path

SOURCES_DIR = Path(__file__).resolve().parent.parent
EXPEDIA_DIR = SOURCES_DIR / "shared" / "receipts" / "expedia"
STAYS_FILE = SOURCES_DIR / "shared" / "manual-stays.csv"
TRIPS_FILE = SOURCES_DIR / "shared" / "manual-trips.csv"
TRIP_COLUMNS = ["trip", "date", "from", "to", "miles", "geocoded", "route", "evidence", "tx_ids", "ruslan_share", "elisa_share", "note"]
STAY_COLUMNS = ["hotel", "address", "checkin", "checkout", "evidence", "note"]
HOME = ("Home", "141 Baluster, Irvine, CA, 92618")
USER_AGENT = "us-taxes-2025-trips/1.0 (ruslanvs@yahoo.com)"
MONTHS = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}


class ToolError(Exception):
    pass


def iso(text):
    m = re.search(r"([A-Z][a-z]{2}) (\d+), (\d{4})", text)
    return date(int(m.group(3)), MONTHS[m.group(1)], int(m.group(2)))


def expedia_stays():
    stays = []
    for pdf in sorted(EXPEDIA_DIR.glob("*.pdf")):
        text = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
        lines = [re.sub(r"\s+", " ", l).strip() for l in text.splitlines()]
        lines = [l for l in lines if l]
        i = lines.index("Booking details")
        itinerary = re.search(r"itinerary: ?(\d+)", text).group(1)
        if "Check in:" not in lines[i + 3]:
            raise ToolError(f"{pdf.name}: address does not fit on one line under 'Booking details'")
        stays.append({"hotel": lines[i + 1], "address": lines[i + 2], "us": "United States of America" in lines[i + 2],
                      "checkin": iso(re.search(r"Check in: (.*)", text).group(1)),
                      "checkout": iso(re.search(r"Check out: (.*)", text).group(1)),
                      "evidence": f"Expedia {itinerary}"})
    return stays


def manual_stays():
    if not STAYS_FILE.exists():
        return []
    with open(STAYS_FILE, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != STAY_COLUMNS:
            raise ToolError(f"{STAYS_FILE.name}: columns must be {STAY_COLUMNS}")
        rows = []
        for r in reader:
            if not re.search(r", [A-Z]{2}, \d{5}$", r["address"]):
                raise ToolError(f"{STAYS_FILE.name}: address must end with ', ST, 12345' (US), got {r['address']!r}")
            rows.append({**r, "us": True, "checkin": date.fromisoformat(r["checkin"]), "checkout": date.fromisoformat(r["checkout"])})
        return rows


def normalize(address):
    """Expedia appends the country; drop it so the same place always reads the same."""
    return re.sub(r",?\s*United States of America$", "", address.strip())


def distance(a, b):
    """Great-circle miles between two (lon, lat, level) points, enough to pick the farthest stop."""
    from math import asin, cos, radians, sin, sqrt
    lon1, lat1, lon2, lat2 = map(radians, (float(a[0]), float(a[1]), float(b[0]), float(b[1])))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 3958.8 * 2 * asin(sqrt(h))


def city_of(address):
    parts = [p.strip() for p in address.split(",")]
    return parts[1] if len(parts) > 1 else parts[0]


def curl(url):
    run = subprocess.run(["curl", "-sS", "--fail", "--max-time", "30", "-A", USER_AGENT, url], capture_output=True, text=True)
    if run.returncode:
        raise ToolError(f"curl failed for {url}: {run.stderr.strip()}")
    try:
        return json.loads(run.stdout)
    except json.JSONDecodeError:
        raise ToolError(f"not JSON from {url}: {run.stdout[:200]!r}")


_geocache = {}


def geocode(name, address):
    """Return (lon, lat, level); level is how precisely the place was found."""
    if address in _geocache:
        return _geocache[address]
    parts = [p.strip() for p in address.split(",")]
    street, city = parts[0], parts[1] if len(parts) > 1 else ""
    state_zip = parts[2] if len(parts) > 2 else ""
    attempts = [("address", {"q": address}), ("address", {"street": street, "city": city, "state": state_zip.split()[0] if state_zip else ""}),
                ("name", {"q": f"{name}, {city}, {state_zip}"}), ("city", {"q": f"{city}, {state_zip}"})]
    for level, params in attempts:
        query = urllib.parse.urlencode({"format": "json", "limit": 1, "countrycodes": "us", **params})
        hits = curl("https://nominatim.openstreetmap.org/search?" + query)
        time.sleep(1.1)  # Nominatim usage policy: one request per second
        if isinstance(hits, dict):
            raise ToolError(f"Nominatim: {hits}")
        # accept a hit only if it names the expected city, so a wrong street match cannot pass as exact
        if hits and (not city or city.lower() in hits[0]["display_name"].lower()):
            _geocache[address] = (hits[0]["lon"], hits[0]["lat"], level)
            return _geocache[address]
    raise ToolError(f"could not geocode {name!r} at {address!r}")


def miles_between(a, b):
    url = f"https://router.project-osrm.org/route/v1/driving/{a[0]},{a[1]};{b[0]},{b[1]}?overview=false"
    result = curl(url)
    if result.get("code") != "Ok":
        raise ToolError(f"OSRM: {result}")
    return round(result["routes"][0]["distance"] / 1609.344)


def maps_link(a, b):
    return "https://www.google.com/maps/dir/?api=1&" + urllib.parse.urlencode({"origin": a, "destination": b})


def main():
    if TRIPS_FILE.exists():
        raise ToolError(f"{TRIPS_FILE.relative_to(SOURCES_DIR.parent)} exists; this tool writes the first draft only")
    stays = sorted(expedia_stays() + manual_stays(), key=lambda s: (s["checkin"], s["checkout"]))
    driven = [s for s in stays if s["us"]]
    for s in stays:
        if not s["us"]:
            print(f"skipped (not a US address, no driving): {s['hotel']} {s['checkin']} {s['address']}")
    trips, current, latest = [], [], None
    for s in driven:
        if current and s["checkin"] > latest:
            trips.append(current)
            current = []
        current.append(s)
        latest = max(latest, s["checkout"]) if latest else s["checkout"]
    if current:
        trips.append(current)
    rows = []
    for n, trip in enumerate(trips, 1):
        farthest = max(trip, key=lambda s: distance(geocode(HOME[0], HOME[1]), geocode(s["hotel"], normalize(s["address"]))))
        trip_id = f"{trip[0]['checkin']} {city_of(farthest['address'])}"
        stops = [HOME] + [(s["hotel"], normalize(s["address"])) for s in trip] + [HOME]
        dates = [trip[0]["checkin"]] + [s["checkout"] for s in trip]
        evidence = "; ".join(s["evidence"] for s in trip)
        # merge consecutive stays at the same place (same address, or geocoded to the same point): nothing driven
        merged = [(stops[0], dates[0])]
        for stop, when in zip(stops[1:], dates[1:] + [None]):   # the final Home stop has no leaving date
            if stop[1] == merged[-1][0][1] or geocode(*stop)[:2] == geocode(*merged[-1][0])[:2]:
                merged[-1] = (merged[-1][0], when)   # stay on, leave later
            else:
                merged.append((stop, when))
        for k in range(len(merged) - 1):
            (a, leave), (b, _) = merged[k], merged[k + 1]
            ga, gb = geocode(*a), geocode(*b)
            rows.append({"trip": trip_id, "date": leave.isoformat(), "from": f"{a[0]}, {a[1]}", "to": f"{b[0]}, {b[1]}",
                         "miles": miles_between(ga, gb), "geocoded": f"{ga[2]}/{gb[2]}", "route": maps_link(a[1], b[1]),
                         "evidence": evidence if k == 0 else "", "tx_ids": "", "ruslan_share": "0.5", "elisa_share": "0.5",
                         "note": "TODO confirm stops, miles and split" if k == 0 else ""})
        print(f"{trip_id}: {len(trip)} stays, {sum(r['miles'] for r in rows if r['trip'] == trip_id)} miles, "
              + " > ".join(s["hotel"][:28] for s in trip))
    with open(TRIPS_FILE, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=TRIP_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for k, row in enumerate(rows):
            if k and row["trip"] != rows[k - 1]["trip"]:
                fh.write("\n")  # blank line between trips, for the human reader; csv readers skip it
            writer.writerow(row)
    print(f"Wrote {TRIPS_FILE.relative_to(SOURCES_DIR.parent)}: {len(trips)} trips, {len(rows)} legs, {sum(r['miles'] for r in rows)} miles")


if __name__ == "__main__":
    try:
        main()
    except ToolError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)
