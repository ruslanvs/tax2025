"""Who was away from home when: one calendar, built in one place, for stage 50 and
10-sources/tools/draft_local_trips.py.

An absence is a span of days one person was away from home. There are two sources:
- 10-sources/shared/manual-away.csv (person, from, to, where, evidence, note): every absence the car
  stayed home for, flown trips included, with the place (people together write the same `where`) and
  the file under 10-sources that dates it;
- 10-sources/shared/manual-trips.csv: each driven trip, for every person with a share on it, from its
  earliest leg date to its latest; the place reads `trip <id>` and the car was away too.
A day without an absence means at home.

Dates are the granularity, so an absence is read two ways:
- `away`: certainly not at home, the days strictly inside the span;
- `travel`: every day the span touches. On its first and last day a person can still be home for
  part of the day.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

SOURCES = Path(__file__).resolve().parent.parent.parent

PEOPLE = ("ruslan", "elisa")
AWAY_COLUMNS = ["person", "from", "to", "where", "evidence", "note"]
AWAY_FILE, TRIPS_FILE = "manual-away.csv", "manual-trips.csv"
POSTING_LAG = 3                  # days a bank-account line without a date of its own may trail the visit


def days(first, last):
    """Every day from first to last inclusive."""
    day = first
    while day <= last:
        yield day
        day += timedelta(days=1)


@dataclass(frozen=True)
class Absence:
    person: str
    first: date
    last: date
    place: str
    source: str                  # the file that records it
    trip: str = ""               # the trip id of manual-trips.csv, for a driven trip

    @property
    def driven(self):
        """A driven trip: the car was away as well."""
        return bool(self.trip)

    def covers(self, day):
        return self.first <= day <= self.last

    def inside(self, day):
        return self.first < day < self.last

    def __str__(self):
        return f"{self.place!r} ({self.source}, {self.first} to {self.last})"

    def row(self):
        return {"person": self.person, "from": self.first.isoformat(), "to": self.last.isoformat(),
                "where": self.place, "car": "away" if self.driven else "home", "source": self.source}


class Whereabouts:
    """The calendar of a list of absences (in the order recorded: the away file, then the trips) and
    the days the car was away (every driven trip's days, whoever has a share on it)."""

    def __init__(self, absences, car_days):
        self.absences = list(absences)
        self._car_days = set(car_days)
        self._lag_days = {a.last + timedelta(days=n) for a in self.absences for n in range(1, POSTING_LAG + 1)}

    def _places(self, person, test):
        return {a.place for a in self.absences if a.person == person and test(a)}

    def rows(self):
        """The calendar as report rows (person, from, to, where, car, source), by date."""
        return [a.row() for a in sorted(self.absences, key=lambda a: (a.first, a.last, a.person, a.place))]

    def away(self, person, day):
        """The places the person was certainly at instead of home on `day`; empty when possibly home."""
        return self._places(person, lambda a: a.inside(day))

    def travel(self, person, day):
        """The places of every absence of the person that touches `day`; empty at home."""
        return self._places(person, lambda a: a.covers(day))

    def without_car(self, person, day):
        """As travel, but only absences the car stayed home for: a local drive that day is possible
        on the way out or back, while on a driven trip's days the car was away."""
        return self._places(person, lambda a: a.covers(day) and not a.driven)

    def car_away(self, day):
        """A driven trip touches `day`: no drive from home, a stop that day is a detour of the trip."""
        return day in self._car_days

    def lag(self, day):
        """`day` is within the posting lag after an absence: a bank line dated only by the bank may
        belong to the absence."""
        return day in self._lag_days

    def conflicts(self):
        """Pairs of one person's absences that contradict each other: a day certainly away by one of
        them that the other also covers. Two that only share a boundary day (home from one trip, off
        on the next) are fine."""
        out = []
        for i, a in enumerate(self.absences):
            for b in self.absences[i + 1:]:
                if a.person == b.person and any(a.inside(d) or b.inside(d)
                                                for d in days(max(a.first, b.first), min(a.last, b.last))):
                    out.append((a, b))
        return out


def load(away_rows, trip_rows):
    """The calendar from the rows of manual-away.csv and the legs of manual-trips.csv (the driven
    trips only; rows without a trip id are skipped, stage 50 rejects them). Raises ValueError, naming
    the file, on a malformed away row or a trip date or share that does not parse."""
    try:
        absences = _away(away_rows)
    except ValueError as error:
        raise ValueError(f"{AWAY_FILE}: {error}")
    legs, car_days = {}, set()
    for row in trip_rows:
        if row["trip"]:
            legs.setdefault(row["trip"], []).append(row)
    for trip, rows in legs.items():
        try:
            dates = [date.fromisoformat(r["date"]) for r in rows]
            sharers = [p for p in PEOPLE if Decimal(rows[0][f"{p}_share"] or 0) > 0]
        except (ValueError, ArithmeticError):
            raise ValueError(f"{TRIPS_FILE}: trip {trip!r}: dates must be YYYY-MM-DD and shares numbers")
        car_days |= set(days(min(dates), max(dates)))                 # the car was away whoever has a share
        absences += [Absence(p, min(dates), max(dates), f"trip {trip}", TRIPS_FILE, trip) for p in sharers]
    return Whereabouts(absences, car_days)


def _away(away_rows):
    absences = []
    for row in away_rows:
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
        absences.append(Absence(row["person"], first, last, row["where"], AWAY_FILE))
    return absences
