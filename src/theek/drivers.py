"""Keep, hold or redirect for every driver on the way, decided for the whole city at once.

First nobody is stranded, then few visits are wasted, then few extra kilometres are driven. This is a small integer
program: a driver may need two batteries from the same station, which a plain one-to-one assignment cannot say.
"""

import math
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_array

from theek.texts import reply
from theek.types import Reading, Station, Status

STRANDED, WASTED, RISKY = 1e7, 1e4, 1e5  # each outweighs all kilometres (and all lesser harm) of a city
MARGIN = 1.25  # range wanted for a safe trip, as a multiple of the straight distance
CHANGE_KM = 3.0  # a new message must be worth it
TOO_LATE_MIN = 1.0
EVERY_S = 30
GONE_S = 300
EMPTY_KM = 0.05
KMH = 20.0  # when the driver's own arrival time says nothing
FULL_PER_HOUR = 0.35  # assumption: share of a full charge gained in an hour, until this room has shown its own


@dataclass(slots=True)
class Driver:
    id: str
    ts: float
    lat: float
    lon: float
    heading: str | None
    range_km: float
    eta_min: float
    needs: int
    decision: dict[str, Any] | None = None
    served: bool = False
    counted: bool = False


def km(a: Driver | Station, b: Station) -> float:
    dy, dx = a.lat - b.lat, (a.lon - b.lon) * math.cos(math.radians(b.lat))
    return 111.2 * math.hypot(dx, dy)


def minutes_to_full(soc: float, per_hour: float) -> float:
    """Full rate up to 0.80, then a straight fall to a tenth of it at 0.95 (contracts, section 3)."""
    tail = 0.15 / 0.9 * math.log((1 - 0.9 * max(0.0, min(soc, 0.95) - 0.8) / 0.15) / 0.1)
    return 60 * (max(0.0, 0.8 - soc) + max(0.0, tail)) / per_hour


def plan(drivers: list[Driver], stations: list[Station], stock: dict[str, list[float]]) -> list[str | None]:
    """For each driver the station that will have his batteries, or None if there is none for him.

    `stock` holds, for each station, the minutes from now at which each battery is full.
    """
    if not drivers:
        return []
    pairs: list[tuple[int, int, float]] = []  # driver, station, minutes; then the cost of each
    costs: list[float] = []
    for i, d in enumerate(drivers):
        target = d.decision["station"] if d.decision else d.heading
        here = next((s for s in stations if s.id == d.heading), None)
        away = km(d, here) if here else 0.0
        speed = min(60.0, max(8.0, 60 * away / d.eta_min)) if here and d.eta_min > 0 and away > 0.2 else KMH
        for j, s in enumerate(stations):
            far = km(d, s)
            if s.id != target and (far > d.range_km or d.eta_min <= TOO_LATE_MIN):
                continue  # he cannot act on it
            if s.id == target != d.heading and far > 1.2 * d.range_km:
                continue  # we sent him there, but his range is less than he said. A little less turns nobody round
            risk = RISKY if s.id != d.heading and far * MARGIN > d.range_km else 0.0
            pairs.append((i, j, d.eta_min if s.id == d.heading else 60 * far / speed))
            costs.append(risk + max(0.0, far - away) + (CHANGE_KM if s.id != target else 0.0))
    n, m = len(pairs), len(drivers)
    for d in drivers:  # one more column each: nobody has a battery for him
        here = next((s for s in stations if s.id == d.heading), None)
        left = d.range_km - (km(d, here) if here else 0.0)
        onward = [km(here or d, s) for s in stations if s is not here and stock.get(s.id)]
        costs.append(WASTED if onward and min(onward) <= left else STRANDED)
    rows, cols, vals, low, high = [], [], [], [], []
    for i in range(m):  # one decision for each driver
        mine = [c for c, p in enumerate(pairs) if p[0] == i] + [n + i]
        rows += [i] * len(mine)
        cols += mine
        vals += [1] * len(mine)
        low.append(1)
        high.append(1)
    for j, s in enumerate(stations):  # whoever arrives by some minute can only take what is full by then
        coming = sorted((p[2], c) for c, p in enumerate(pairs) if p[1] == j)
        ready = [sum(t <= minute for t in stock.get(s.id, ())) for minute, _ in coming]
        for k, count in enumerate(ready):
            if ready[k + 1 : k + 2] == [count]:
                continue  # the next driver's limit is the same and includes this one
            row = len(low)
            for _, c in coming[: k + 1]:
                rows.append(row)
                cols.append(c)
                vals.append(drivers[pairs[c][0]].needs)
            low.append(0)
            high.append(count)
    limits = LinearConstraint(coo_array((vals, (rows, cols)), shape=(len(low), n + m)).tocsr(), low, high)
    found = milp(np.array(costs), constraints=limits, integrality=np.ones(n + m), bounds=Bounds(0, 1),
                 options={"mip_rel_gap": 0, "time_limit": 0.2})
    if found.x is None:  # out of time without any plan: everybody keeps what he was told
        return [d.decision["station"] if d.decision and d.served else None for d in drivers]
    result: list[str | None] = [None] * m
    for c, (i, j, _) in enumerate(pairs):
        if found.x[c] > 0.5:
            result[i] = stations[j].id
    return result


@dataclass
class Drivers:
    known: dict[str, Driver] = field(default_factory=dict)
    score: Counter[str] = field(default_factory=Counter)
    urgent: bool = False
    decided: float = float("-inf")
    per_hour: float = FULL_PER_HOUR

    def take(self, entries: list[Driver], limit: int) -> int:
        accepted = 0
        for new in entries:
            old = self.known.get(new.id)
            if old and new.ts < old.ts or not old and len(self.known) >= limit:
                continue
            accepted += 1
            if old:
                new.decision, new.served, new.counted = old.decision, old.served, old.counted
                if new.counted and new.eta_min > 2 and new.range_km > EMPTY_KM:  # a new trip
                    new.counted, new.decision = False, None
            # Half a kilometre between two reports is no driving: somebody corrected his range on the page.
            self.urgent = (self.urgent or old is None or old.heading != new.heading or old.needs != new.needs
                           or abs(old.range_km - new.range_km) >= 0.5)
            self.known[new.id] = new
        return accepted

    def learn_speed(self, per_hour: float) -> None:
        if 0 <= per_hour <= 5:
            self.per_hour += 0.01 * (per_hour - self.per_hour)

    def due(self, clock: float) -> bool:
        return bool(self.known) and (self.urgent or clock - self.decided >= EVERY_S)

    def decide(self, clock: float, sites: dict[str, Any], now: Callable[[str], Reading]) -> None:
        self.urgent, self.decided = False, clock
        for d in [d for d in self.known.values() if clock - d.ts > GONE_S]:
            del self.known[d.id]
        for d in self.known.values():
            self._count(d, sites)
        coming = [d for d in self.known.values() if not d.counted]
        stations = [s.station for s in sites.values()]
        stock = {name: self._stock(site, now) for name, site in sites.items()}
        targets = plan(coming, stations, stock)
        taken = Counter()
        for d, target in zip(coming, targets, strict=True):
            if target:
                taken[target] += d.needs
        for d, target in zip(coming, targets, strict=True):
            d.served = target is not None
            old = d.decision
            station = target or d.heading
            if station not in sites:
                d.decision = None
                continue
            site = sites[station]
            if target is None:
                kind = "keep"
            elif station != d.heading or (old and old["kind"] == "redirect" and old["station"] == station):
                kind = "redirect"
            else:
                spare = sum(t <= d.eta_min for t in stock[station]) - taken[station]
                tight = spare < 2 or site.case is not None and site.case.state != "watching"
                kind = "hold" if tight or old and old["kind"] == "hold" else "keep"  # a promise is not taken back
            said = reply(kind if target else "none_free", station=site.station.name)
            d.decision = {"kind": kind, "station": station, "reason_en": said.en, "reason_hi": said.hi}
        held = Counter(d.decision["station"] for d in coming if d.served and d.decision["kind"] != "keep")
        for name, site in sites.items():
            if site.held != held[name]:
                site.held, site.event = held[name], True

    def _stock(self, site: Any, now: Callable[[str], Reading]) -> list[float]:
        """Minutes until each battery here is full. A station in danger has nothing to give."""
        if site.case and site.case.state == "hazard":
            return []
        times = []
        for reading in map(now, site.batteries - site.aside):
            if reading.status is Status.FULL:
                times.append(0.0)
            elif reading.status is Status.CHARGING and reading.ratio is not None:  # nobody swaps a laptop: it has none
                times.append(minutes_to_full(reading.soc, self.per_hour))
        return times

    def _count(self, d: Driver, sites: dict[str, Any]) -> None:
        """What became of a trip, as far as the product can know it."""
        if d.counted or d.heading not in sites:
            return
        there = d.eta_min <= 0.2 or km(d, sites[d.heading].station) < 0.1
        if there:
            self.score["arrived_ok" if sites[d.heading].line.full >= d.needs else "wasted"] += 1
        elif d.range_km <= EMPTY_KM:
            self.score["stranded"] += 1
        d.counted = there or d.range_km <= EMPTY_KM
