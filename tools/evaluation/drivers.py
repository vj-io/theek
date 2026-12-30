"""Outages in a city of twelve stations, and three ways to deal with the drivers.

nobody:    nobody is told anything.
everybody: as long as the outage lasts, whoever is on his way to a dark station is sent to the nearest one with power
           that he can reach, but on one trip never twice to the same station and not to the one where he stands.
theek:     the engine of the service gets the reports and the drivers' positions, and its decisions are passed on.

Written before the first run: the outage begins after one healthy hour. An outage of one station is a tripped main
breaker that nobody touches until it is over. Every driver follows what he is told. Counted is from the beginning of the
outage to one hour after its end. Extra kilometres are those above the same city, seed and time without an outage.

In the service a plan gets at most 0.2 seconds of real time, and then the best one found so far is used. Here every plan
is finished, or the result would depend on how busy the machine was. `late_plans` counts those that needed more than
0.2 seconds of processor time: there the service would have used a plan that is perhaps not the best.
"""

import math
import pickle
import time
from collections import Counter
from contextlib import contextmanager

from world import World, city

from .arms import loud, start_engine
from .score import intervals
from .shop import HEALTHY_S, ID, TICK_S, stations

SEEDS = 100
HOURS = (3, 6)
AFTER_S = 3600
PATIENCE_S = 300
POLICIES = ("nobody", "everybody", "theek")
MEASURES = ("stranded", "wasted", "extra_km", "kept")


class City(World):
    """Counts the swaps at each station too."""

    def __init__(self, layout: dict, seed: int):
        super().__init__(layout, seed)
        self.swaps: Counter[str] = Counter()

    def _arrive(self, d) -> None:
        st = d.heading
        super()._arrive(d)
        self.swaps[st.id] += d.heading is None


def seed_rows(seed: int) -> list[dict]:
    layout = city(12)
    world, heard = City(layout, seed), []
    for _ in range(HEALTHY_S // TICK_S):
        world.step(TICK_S)
        heard.append((world.reports(), world.drivers()))
    world.swaps.clear()
    world.score = dict.fromkeys(world.score, 0)
    saved, rows = pickle.dumps(world), []
    for hours in HOURS:
        calm = _outage(saved, layout, heard, "none", hours, "nobody")
        for scope in ("feeder", "station"):
            for policy in POLICIES:
                with late_plans() as late:
                    world = _outage(saved, layout, heard, scope, hours, policy)
                rows.append({
                    "seed": seed, "scope": scope, "hours": hours, "policy": policy,
                    "stranded": world.score["stranded"], "wasted": world.score["wasted"],
                    "extra_km": round(world.score["km"] - calm.score["km"], 1),
                    "kept": sum(world.swaps[s] for s in _dark(world, scope)),
                    "kept_without_outage": sum(calm.swaps[s] for s in _dark(world, scope)),
                    "swaps": sum(world.swaps.values()), "stranded_without_outage": calm.score["stranded"],
                    "wasted_without_outage": calm.score["wasted"], "late_plans": sum(late),
                })  # fmt: skip
    return rows


@contextmanager
def late_plans():
    """For each plan of the engine: would its time have run out in the service?"""
    from theek import drivers

    solve, late = drivers.milp, []

    def milp(*args, options, **more):
        began = time.process_time()
        found = solve(*args, options=options | {"time_limit": PATIENCE_S}, **more)
        if found.status == 1:
            raise RuntimeError(f"a plan was not finished after {PATIENCE_S} seconds")
        late.append(time.process_time() - began > options["time_limit"])
        return found

    drivers.milp = milp
    try:
        yield late
    finally:
        drivers.milp = solve


def _dark(world: World, scope: str) -> list[str]:
    here = world.stations[ID].feeder
    return [ID] if scope == "station" else [s.id for s in world.stations.values() if s.feeder is here]


@loud()
def _outage(saved: bytes, layout: dict, heard: list, scope: str, hours: int, policy: str) -> City:
    world: City = pickle.loads(saved)  # noqa: S301  our own bytes
    over = world.now + hours * 3600
    if scope == "feeder":
        world.stations[ID].feeder.cut_until = over
    elif scope == "station":
        world.sabotage(ID, "MAIN_TRIP")
    engine, told = None, {}
    if policy == "theek":
        engine = start_engine(stations(layout))
        for reports, drivers in heard:
            _hear(engine, reports, drivers)
    while world.now < over + AFTER_S:
        world.step(TICK_S)
        if scope == "station" and world.now >= over and world.truth(ID):
            world.repair(ID)
        coming = world.drivers()
        if policy == "everybody" and world.now < over:
            _send_away(world, _dark(world, scope), told)
        elif engine:
            _hear(engine, world.reports(), coming)
            here = {d["driver"] for d in coming}
            told = {id: x for id, x in told.items() if id in here}  # a new trip, a new message
            for id in sorted(here):
                decision = engine.drivers.known[id].decision
                if decision and told.get(id) != (new := (decision["kind"], decision["station"])):
                    told[id] = new
                    world.tell(id, *new)
    return world


def _hear(engine, reports: list, drivers: list[dict]) -> None:
    from theek.drivers import Driver

    engine.take(reports)
    engine.drivers.take([Driver(d["driver"], *list(d.values())[1:]) for d in drivers], 10_000)
    engine.tick()


def _far(station, driver) -> float:
    return math.hypot(station.x - driver.x, station.y - driver.y)


def _send_away(world: World, dark: list[str], told: dict[str, set[str]]) -> None:
    lit = [s for s in world.stations.values() if s.id not in dark]
    for d in world.fleet:
        if not d.heading:
            told.pop(d.id, None)
        elif d.heading.id in dark and not d.wait_until:
            been = told.setdefault(d.id, set())
            reach = [(far, s.id) for s in lit if 0.1 < (far := _far(s, d)) <= d.range_km and s.id not in been]
            if reach:
                been.add(min(reach)[1])
                world.tell(d.id, "redirect", min(reach)[1])


def summary(rows: list[dict]) -> dict:
    """Means for one outage with 95 percent intervals over seeds, and what Theek changes, seed by seed."""
    outages = []
    for scope, hours in dict.fromkeys((r["scope"], r["hours"]) for r in rows):
        some = sorted((r for r in rows if (r["scope"], r["hours"]) == (scope, hours)), key=lambda r: r["seed"])
        by = {p: [r for r in some if r["policy"] == p] for p in POLICIES}
        found = {"scope": scope, "hours": hours, "outages": len(by["theek"]), "policies": POLICIES, "measures": []}
        for m in MEASURES:
            x = {p: [r[m] for r in by[p]] for p in POLICIES}
            minus = [[a - b for a, b in zip(x["theek"], x[p], strict=True)] for p in ("nobody", "everybody")]
            means = [_mean(i) for i in intervals([*x.values(), *minus])]
            found["measures"].append({
                "measure": m, "better": "high" if m == "kept" else "low", "values": means[:3],
                "theek_minus_nobody": means[3], "theek_minus_everybody": means[4],
            })  # fmt: skip
        without = ("stranded_without_outage", "wasted_without_outage", "kept_without_outage")
        found |= {k: round(sum(r[k] for r in by["nobody"]) / len(by["nobody"]), 2) for k in without}
        found["late_plans"] = sum(r["late_plans"] for r in some)
        outages.append(found)
    return {"stations": 12, "outages": outages}


def _mean(x: dict) -> dict:
    return {"mean": round(x["share"], 2), "lo": round(x["lo"], 2), "hi": round(x["hi"], 2)}
