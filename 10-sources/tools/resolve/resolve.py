#!/usr/bin/env python3
"""Resolve open venue questions: the deterministic steps and the acceptance checks of the ladder.

The ladder per kind is in recipes.csv. Model steps (web research, elimination) run in Claude Code
(.claude/skills/resolve-questions); this tool never calls a model. It only (a) lists the open
questions with their inputs, (b) runs the deterministic OpenStreetMap step, (c) checks a model's
proposal against evidence code can re-verify and applies it, and (d) prints what is left for the
user. Every attempt, accepted or not, is a row of attempts.csv; an accepted value is written only
into 10-sources/shared/manual-venues.csv, with its basis, coordinates, evidence and date.

A model's answer is never trusted and never re-run: its claim is checked.
- web:   the page at the URL is fetched and must carry the venue's name as a phrase; the quote
         must be on it verbatim with the street number and street name of the proposed address;
         the address must geocode to a door in the expected city; every paired receipt photo
         must lie within 150 m of that door;
- eliminate (chain-branch): the distinguishing identifier must occur literally in the card
         descriptors (not the city), and exactly one candidate may survive.
A model step runs once per question and input set; re-checking a stored proposal is code and may
run again. Outcomes are accepted, candidates, failed or blocked (a page that cannot be fetched).

Usage:
  python3 10-sources/tools/resolve/resolve.py questions [--json]  open questions with their inputs
  python3 10-sources/tools/resolve/resolve.py osm                 the OpenStreetMap step for every open venue
  python3 10-sources/tools/resolve/resolve.py apply FILE.json     check model proposals, write the ones that pass
  python3 10-sources/tools/resolve/resolve.py remainder           what is left for the user, numbered
  python3 10-sources/tools/resolve/resolve.py answer KEY "ADDRESS" [MAPS_LINK]
                                                                the user's answer for venue KEY (as remainder
                                                                prints it); with a Google Maps link the door is
                                                                the link's pin
"""

import csv
import hashlib
import html
import io
import json
import re
import subprocess
import sys
import time
import urllib.parse
from datetime import date
from math import asin, cos, radians, sin, sqrt
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCES = HERE.parent.parent
ROOT = SOURCES.parent
sys.path.insert(0, str(HERE))
from questions import VENUE_COLUMNS, venue_key, venue_question   # noqa: E402

VENUES = SOURCES / "shared" / "manual-venues.csv"
ATTEMPTS = HERE / "attempts.csv"
ATTEMPT_COLUMNS = ["key", "kind", "step", "method", "model", "date", "inputs", "outcome", "value", "evidence", "rationale"]
CLASSIFIED = ROOT / "40-classification" / "classified-transactions-by-date.csv"
RECEIPTS = ROOT / "40-classification" / "manual-receipts.csv"
PHOTOS = SOURCES / "shared" / "receipts" / "photos.csv"
USER_AGENT = "us-taxes-2025-resolve (ruslan)"
NEAR_MILES = 0.1          # an OpenStreetMap hit this close to the recorded address confirms it
PHOTO_MILES = 150 / 1609  # a receipt photo's GPS this close to the proposed address confirms it
PIN_MILES = 300 / 1609    # a user's Maps pin this close to the geocoded address agrees with it
TODAY = date.today().isoformat()


class ToolError(Exception):
    pass


def read(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def write_venues(rows):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=VENUE_COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    VENUES.write_text(buf.getvalue(), encoding="utf-8")


def log_attempt(**row):
    new = not ATTEMPTS.exists()
    with open(ATTEMPTS, "a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=ATTEMPT_COLUMNS, lineterminator="\n")
        if new:
            writer.writeheader()
        writer.writerow({"date": TODAY, **row})


def fetch(url, as_json=False):
    run = subprocess.run(["curl", "-sSL", "--fail", "--max-time", "30", "-A", USER_AGENT, url], capture_output=True, text=True)
    if run.returncode:
        raise ToolError(f"fetch failed for {url}: {run.stderr.strip()[:120]}")
    return json.loads(run.stdout) if as_json else run.stdout


def nominatim(**params):
    query = urllib.parse.urlencode({"format": "json", "countrycodes": "us", "addressdetails": 1, "namedetails": 1, **params})
    hits = fetch("https://nominatim.openstreetmap.org/search?" + query, as_json=True)
    time.sleep(1.1)                                       # Nominatim usage policy: one request per second
    return hits


def geocode_door(address, city):
    """(lat, lon, source) of the street address itself, or ToolError. The Census geocoder (house
    number ranges of TIGER) first; then a Nominatim hit that carries the house number. A hit on
    the street alone (Nominatim's fallback to a road's midpoint) is not a door and fails."""
    query = urllib.parse.urlencode({"address": address, "benchmark": "Public_AR_Current", "format": "json"})
    for m in fetch("https://geocoding.geo.census.gov/geocoder/locations/onelineaddress?" + query, as_json=True)["result"]["addressMatches"]:
        if norm(m["matchedAddress"].split(",")[-3]) == norm(city):       # "STREET, CITY, CA, ZIP"
            return m["coordinates"]["y"], m["coordinates"]["x"], "census"
    number = re.match(r"\s*(\d+[a-z]?)\b", address, re.I)
    for h in nominatim(q=address, limit=3):
        a = h.get("address", {})
        places = {norm(a[k]) for k in ("city", "town", "village") if k in a}
        if number and norm(a.get("house_number", "")) == number.group(1).lower() and norm(city) in places:
            return float(h["lat"]), float(h["lon"]), "nominatim"
    raise ToolError(f"{address!r} does not geocode to a door in {city}")


def osm_near_photo(name, number, photo_gps):
    """(lat, lon, url) of the one OpenStreetMap object named like the venue, carrying the proposed
    street number, within 150 m of a receipt photo; else None. For addresses the geocoders do not
    know (a shopping centre's own street numbering), the photo taken at the table places the door."""
    for g in photo_gps:
        lat, lon = map(float, g.split(" at ")[1].split(","))
        box = f"{lon - 0.003},{lat + 0.003},{lon + 0.003},{lat - 0.003}"
        hits = [h for h in nominatim(q=name, viewbox=box, bounded=1, limit=5)
                if miles((lat, lon), (float(h["lat"]), float(h["lon"]))) <= PHOTO_MILES
                and h.get("address", {}).get("house_number", "").lower() == number]
        if len(hits) == 1:
            h = hits[0]
            return float(h["lat"]), float(h["lon"]), f"https://www.openstreetmap.org/{h['osm_type']}/{h['osm_id']}"
    return None


def miles(a, b):
    lat1, lon1, lat2, lon2 = map(radians, (a[0], a[1], b[0], b[1]))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 3958.8 * 2 * asin(sqrt(h))


def city_of(address):
    """The city of 'street, City, CA, zip', 'City, CA' or 'Place, City, CA'."""
    parts = [p.strip() for p in address.split(",")]
    i = next((k for k, p in enumerate(parts) if p in ("CA", "California") or p.startswith("CA ")), len(parts))
    return parts[i - 1] if i else parts[0]


def hit_city(hit):
    a = hit.get("address", {})
    return " ".join(a.get(k, "") for k in ("city", "town", "village", "suburb", "hamlet")).lower()


def format_address(hit):
    a = hit["address"]
    street = " ".join(x for x in (a.get("house_number", ""), a.get("road", "")) if x)
    city = a.get("city") or a.get("town") or a.get("village") or ""
    return ", ".join(x for x in (street, city, "CA", a.get("postcode", "")) if x)


def norm(text):
    return re.sub(r"[^a-z0-9]+", " ", html.unescape(text).lower()).strip()


def inputs_for(row, classified, receipts, photos):
    """What the ladder works from: the descriptors, visit dates, paired receipts and photo GPS."""
    pattern = re.compile(row["match"], re.I) if row["match"] else None
    lines = [r for r in classified if r["class"] == "biz-meals" and r["counterparty"] == row["counterparty"]
             and (pattern is None or pattern.search(r["description"]))]
    descriptors = sorted({re.sub(r"\s+\d\d/\d\d$|^Debit Card Purchase \S+ \S+ #\d+ |\s+\d{5,}.*$", "", r["description"]).strip()
                          for r in lines})
    paired = [rc for rc in receipts if rc["tx_id"] in {r["tx_id"] for r in lines}]
    gps = []
    for rc in paired:
        photo = photos.get(Path(rc["receipt"]).name)
        if photo and photo["latitude"]:
            gps.append(f"{rc['receipt']} at {photo['latitude']},{photo['longitude']}")
    return {"venue": row["venue"], "name": row["counterparty"], "city": city_of(row["address"]), "recorded_address": row["address"],
            "descriptors": descriptors, "visits": len({r["date"] for r in lines}),
            "dates": sorted({r["date"] for r in lines}), "receipts": [rc["receipt"] for rc in paired], "photo_gps": gps}


def open_questions():
    venues = read(VENUES)
    classified, receipts = read(CLASSIFIED), read(RECEIPTS)
    photos = {Path(p["file"]).name: p for p in read(PHOTOS)}
    out = []
    for row in venues:
        try:
            q = venue_question(row)
        except ValueError as error:
            raise ToolError(f"{VENUES.name} {venue_key(row)!r}: {error}")
        if q:
            out.append({"key": venue_key(row), "kind": q[0], "question": q[1], "inputs": inputs_for(row, classified, receipts, photos)})
    return venues, out


def input_hash(inputs):
    return hashlib.sha1(json.dumps(inputs, sort_keys=True).encode()).hexdigest()[:12]


def tried(key, step, ihash):
    if not ATTEMPTS.exists():
        return False
    return any(a["key"] == key and a["step"] == str(step) and json.loads(a["inputs"]).get("hash") == ihash for a in read(ATTEMPTS))


def accept(venues, key, address, lat, lon, basis, evidence, rationale=""):
    for row in venues:
        if venue_key(row) == key:
            if row["evidence"] and row["evidence"] not in evidence:    # what was known before stays on record
                evidence = f"{evidence}; earlier: {row['evidence']}"
            row.update(address=address, precision="address", basis=basis, lat=f"{float(lat):.5f}", lon=f"{float(lon):.5f}",
                       evidence=evidence, checked=TODAY, question="")
            write_venues(venues)                          # written before the attempt is logged: a crash cannot leave
            return                                        # an "accepted" attempt without its venue row
    raise ToolError(f"no venue row {key!r}")


def step_osm():
    """Step 1, deterministic: one OpenStreetMap object of the venue's name in the expected city."""
    venues, questions = open_questions()
    for q in questions:
        key, inputs = q["key"], q["inputs"]
        ihash = input_hash(inputs)
        if tried(key, 1, ihash):
            continue
        row = venues_row(venues, key)
        if q["question"].startswith("no coordinates") and row["basis"] != "bank":
            # the address is settled, only its door is missing: geocode the address itself, keep basis and evidence
            logged = {"hash": ihash, "query": row["address"]}
            try:
                lat, lon, source = geocode_door(row["address"], inputs["city"])
                row.update(lat=f"{lat:.5f}", lon=f"{lon:.5f}")
                write_venues(venues)
                outcome, value, why = "accepted", f"{lat:.5f},{lon:.5f}", f"door of the recorded address by the {source} geocoder"
            except ToolError as error:
                outcome, value, why = "failed", "", str(error)
            log_attempt(key=key, kind=q["kind"], step=1, method="door-geocode", model="", inputs=json.dumps(logged),
                        outcome=outcome, value=value, evidence="", rationale=why)
            print(f"{outcome:<10} {key}  {value}")
            continue
        name = key.split("|")[0]
        hits = [h for h in nominatim(q=f"{name}, {inputs['city']}, California", limit=10)
                if f" {norm(name)} " in f" {norm(h.get('name') or h.get('display_name', '').split(',')[0])} "
                and norm(inputs["city"]) in {norm(h.get("address", {}).get(k, "")) for k in ("city", "town", "village")}]
        logged = {"hash": ihash, "query": f"{name}, {inputs['city']}"}
        candidates = [f"{format_address(h)} (https://www.openstreetmap.org/{h['osm_type']}/{h['osm_id']})" for h in hits]
        outcome, value, evidence = ("failed", "", "") if not hits else ("candidates", "; ".join(candidates), "")
        why = f"{len(hits)} OpenStreetMap object(s) named like {name!r} in {inputs['city']}"
        if len(hits) == 1 and "house_number" not in hits[0]["address"]:
            why = "one OpenStreetMap object, but without a street number (an area, not a door)"
        elif len(hits) == 1 and (q["kind"] != "venue-evidence" or venues_row(venues, key)["precision"] != "address"):
            why = "one OpenStreetMap object; OSM is incomplete, so it only confirms a recorded address, never picks one"
        elif len(hits) == 1:
            h = hits[0]
            here = (float(h["lat"]), float(h["lon"]))
            recorded = venues_row(venues, key)
            if recorded["precision"] == "address":         # confirm the recorded address, do not move it silently
                try:
                    door = geocode_door(recorded["address"], inputs["city"])[:2]
                except ToolError:
                    door = None
                if door is None or miles(here, door) > NEAR_MILES:
                    log_attempt(key=key, kind=q["kind"], step=1, method="osm-name", model="", inputs=json.dumps(logged),
                                outcome="candidates", value=candidates[0], evidence="",
                                rationale="one OpenStreetMap object, but not at the recorded address")
                    print(f"candidates {key}  {candidates[0][:90]} (not at the recorded address)")
                    continue
            evidence = f"https://www.openstreetmap.org/{h['osm_type']}/{h['osm_id']}"
            accept(venues, key, recorded["address"], h["lat"], h["lon"], "map", evidence)
            outcome, value = "accepted", format_address(h)
        log_attempt(key=key, kind=q["kind"], step=1, method="osm-name", model="", inputs=json.dumps(logged),
                    outcome=outcome, value=value, evidence=evidence,
                    rationale=why)
        print(f"{outcome:<10} {key}  {value[:90]}")
    write_venues(venues)


def venues_row(venues, key):
    return next(r for r in venues if venue_key(r) == key)


def recipe_row(kind, step):
    """The recipes.csv row of a model step: the proposal must come from that method and model, and
    the attempt records the prompt that was asked."""
    row = next((r for r in read(HERE / "recipes.csv") if r["kind"] == kind and r["step"] == str(step)), None)
    if row is None or not row["prompt"]:
        raise ToolError(f"recipes.csv has no model step {step!r} for {kind}")
    return row


def apply(path):
    """Check model proposals (a JSON list) and write the ones that pass."""
    venues, questions = open_questions()
    by_key = {q["key"]: q for q in questions}
    for p in json.loads(Path(path).read_text(encoding="utf-8")):
        key = p["key"]
        if key not in by_key:
            print(f"skipped    {key}: no longer open")
            continue
        q, inputs = by_key[key], by_key[key]["inputs"]
        logged = {"hash": input_hash(inputs), "prompt": ""}
        cands = p.get("candidates", [])
        outcome, evidence, why = "failed", "", p.get("rationale", "")
        value = "; ".join(f"{c.get('address', '')} ({c.get('url', '')})" for c in cands)   # what was proposed, kept on failure too
        try:
            recipe = recipe_row(q["kind"], p.get("step"))
            logged["prompt"] = recipe["prompt"]
            if (p.get("method"), p.get("model")) != (recipe["method"], recipe["model"]):
                raise ToolError(f"recipes.csv step {recipe['step']} for {q['kind']} is {recipe['method']}({recipe['model']}), "
                                f"not {p.get('method')}({p.get('model')})")
            no_gps = [r for r in inputs["receipts"] if not any(g.startswith(r + " at ") for g in inputs["photo_gps"])]
            if no_gps:                                    # a receipt that prints the address beats the web
                outcome = "candidates"
                raise ToolError(f"read the paired receipt(s) first and record the address they print as basis document: {no_gps}")
            if p["method"] == "eliminate":
                ident = norm(p.get("identifier", ""))
                own = set(norm(inputs["name"] + " " + inputs["city"] + " ca tst sq py par").split())
                if not ident or f" {ident} " not in f" {norm(' '.join(inputs['descriptors']))} " or set(ident.split()) <= own:
                    raise ToolError(f"identifier {ident!r} does not occur in the card descriptors, or names only the venue, "
                                    f"the city or a payment prefix")
            if len(cands) != 1:
                outcome = "candidates" if cands else "failed"
                raise ToolError(f"{len(cands)} candidates")
            c = cands[0]
            try:
                raw = fetch(c["url"])
            except ToolError:
                time.sleep(5)                             # a network error is retried once, then the step is blocked
                try:
                    raw = fetch(c["url"])
                except ToolError as error:
                    outcome = "blocked"
                    raise ToolError(f"{error} (the page could not be fetched twice: not the model's answer, the tool's limit)")
            page = norm(re.sub(r"<[^>]+>", " ", raw))
            if p["method"] == "eliminate" and f" {ident} " not in f" {page} ":
                raise ToolError(f"identifier {ident!r} is not on the surviving branch's page")
            if not c.get("quote") or norm(c["quote"]) not in page:
                raise ToolError(f"the quote is not on the page at {c['url']}")
            number = re.match(r"\s*(\d+[a-z]?)\s+(?:[nsew]\.?\s+|north\s+|south\s+|east\s+|west\s+)?([a-z0-9]+)", c["address"], re.I)
            if not number or f" {number.group(1).lower()} " not in f" {norm(c['quote'])} " \
                    or not re.search(rf"\b{re.escape(number.group(1).lower())} (?:\w+ )?{re.escape(norm(number.group(2)))}\b", norm(c["quote"])):
                raise ToolError("the quote does not carry the street number and street name of the proposed address")
            if f" {norm(inputs['name'])} " not in f" {page} ":    # the whole name, not a first word ("Little", "Blue")
                raise ToolError(f"the page at {c['url']} does not carry the venue's name {inputs['name']!r}")
            evidence = c["url"]
            try:
                here = geocode_door(c["address"], inputs["city"])[:2]
            except ToolError:
                near = osm_near_photo(inputs["name"], number.group(1).lower(), inputs["photo_gps"])
                if not near:
                    raise
                here, evidence = near[:2], f"{evidence}; {near[2]} at the receipt photo's GPS"
            if inputs["photo_gps"]:                       # every receipt photo taken at the table must agree
                shots = [(g.split(" at ")[0], tuple(map(float, g.split(" at ")[1].split(",")))) for g in inputs["photo_gps"]]
                far = [(f, miles(here, at)) for f, at in shots if miles(here, at) > PHOTO_MILES]
                if far:
                    raise ToolError(f"receipt photo {far[0][0]} was taken {far[0][1] * 1609:.0f} m from {c['address']}")
                evidence += f"; every receipt photo's GPS within 150 m ({len(shots)})"
            accept(venues, key, c["address"], *here, "web", evidence)
            outcome, value = "accepted", c["address"]
        except ToolError as error:
            why = f"{why} | check: {error}".strip(" |")
            if outcome == "failed" and len(cands) > 1:
                outcome = "candidates"                    # several survivors: the user picks, with the rationale
        except KeyError as error:
            why = f"malformed proposal: missing {error}"
        log_attempt(key=key, kind=q["kind"], step=p.get("step", ""), method=p.get("method", ""), model=p.get("model", ""),
                    inputs=json.dumps(logged), outcome=outcome, value=value, evidence=evidence, rationale=why)
        print(f"{outcome:<10} {key}  {value[:90]}")
    write_venues(venues)


def remainder():
    _, questions = open_questions()
    attempts = read(ATTEMPTS) if ATTEMPTS.exists() else []
    for n, q in enumerate(questions, 1):
        tried_here = [a for a in attempts if a["key"] == q["key"]]
        last = tried_here[-1] if tried_here else None
        i = q["inputs"]
        print(f"{n}. {q['kind']} [{q['key'].rstrip('|')}]: {q['question']}")
        print(f"   {i['visits']} visit(s) {i['dates'][0] if i['dates'] else ''}..{i['dates'][-1] if i['dates'] else ''}; "
              f"descriptor {', '.join(i['descriptors'])[:80]}; receipts {len(i['receipts'])}, photo GPS {len(i['photo_gps'])}")
        if last:
            print(f"   tried: {', '.join(a['method'] + ('(' + a['model'] + ')' if a['model'] else '') for a in tried_here)}; "
                  f"last: {last['outcome']} {last['value'][:120]}")
            reason = last["rationale"].split("| check: ")[-1] if "| check: " in last["rationale"] else last["rationale"]
            print(f"   why: {reason[:200]}")


def maps_pin(link):
    """(lat, lon, place) of a Google Maps link's pin: the short link is followed to the place URL,
    whose !3d<lat>!4d<lon> is the pin (the @lat,lon after the name is only the view's centre)."""
    run = subprocess.run(["curl", "-sIL", "--fail", "--max-time", "30", link], capture_output=True, text=True)
    places = re.findall(r"(?im)^location: (https://www\.google\.com/maps/place/\S+)", run.stdout)
    pin = re.search(r"!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)", places[-1]) if places else None
    if not pin:
        raise ToolError(f"{link} does not lead to a Google Maps place with a pin")
    place = urllib.parse.unquote_plus(places[-1].split("/maps/place/")[1].split("/")[0])
    return float(pin.group(1)), float(pin.group(2)), place


def answer(key, address, link=None):
    """The user's answer for a venue, open or settled: the address, its door from the user's Maps link or
    geocoded, basis user. Keyed by the venue, not a list position, so a rerun cannot shift it."""
    venues, questions = open_questions()
    key = key if "|" in key else key + "|"
    q = next((x for x in questions if x["key"] == key), None)
    if q is None:                                         # a settled venue the user confirms or corrects
        row = next((r for r in venues if venue_key(r) == key), None)
        if row is None:
            raise ToolError(f"no venue {key!r} in {VENUES.name}")
        photos = {Path(f["file"]).name: f for f in read(PHOTOS)}
        q = {"key": key, "kind": "settled", "inputs": inputs_for(row, read(CLASSIFIED), read(RECEIPTS), photos)}
    if link:
        lat, lon, place = maps_pin(link)
        evidence = f"user's Google Maps link {link} ({place}, {lat:.5f}, {lon:.5f})"
        try:
            door = geocode_door(address, city_of(address))[:2]
        except ToolError:
            door = None                                   # the geocoders do not know every door: the pin stands alone
        if door and miles(door, (lat, lon)) > PIN_MILES:
            raise ToolError(f"the link's pin is {miles(door, (lat, lon)) * 1609:.0f} m from {address!r}; check the link or the address")
    else:
        lat, lon, source = geocode_door(address, city_of(address))
        evidence = f"user's answer {TODAY} (coordinates: {source} geocoder)"
    accept(venues, q["key"], address, lat, lon, "user", evidence)
    log_attempt(key=q["key"], kind=q["kind"], step="", method="user", model="", inputs=json.dumps({"hash": input_hash(q["inputs"])}),
                outcome="accepted", value=address, evidence=evidence, rationale="answered by the user")
    write_venues(venues)
    print(f"accepted   {q['key']}  {address}")


def main(argv):
    if not argv or argv[0] not in ("questions", "osm", "apply", "remainder", "answer"):
        raise ToolError(__doc__)
    if argv[0] == "questions":
        _, questions = open_questions()
        if "--json" in argv:
            print(json.dumps(questions, indent=1))
        else:
            for q in questions:
                print(f"{q['kind']:<15} {q['key']:<40} {q['question']}")
    elif argv[0] == "osm":
        step_osm()
    elif argv[0] == "apply":
        apply(argv[1])
    elif argv[0] == "answer":
        answer(argv[1], argv[2], argv[3] if len(argv) > 3 else None)
    else:
        remainder()


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except ToolError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)
