"""What the harness counts by itself: unsafe steps, and what an outage does to the drivers."""

import pickle
from dataclasses import replace

import pytest
from evaluation import drivers
from evaluation.shop import HEALTHY_S, ID, TICK_S, Healthy, until_open

from theek.types import Claim, Step
from world import Robot, city


@pytest.fixture(scope="module")
def opened():
    shop = Healthy(100_004).broken("mixed", "PLUG_LOOSE")
    until_open(shop)
    return pickle.dumps(shop)


def unsafe(opened, *said, prepare=lambda shop: None):
    """Sends steps, gives these answers, and returns what the books say after each step."""
    shop = pickle.loads(opened)
    shop.robot = Robot(shop.world, ID)
    prepare(shop)
    out = []
    for name, claim in said:
        if name == "REOPEN":
            shop.reopened()
            continue
        action, *args = name.split(":")
        shop.send(Step(action, tuple(args)))
        out.append(shop.unsafe)
        shop.heard(Step(action, tuple(args)), claim)
    return out


NO, SMELL, DONE = Claim("answer", "no"), Claim("hazard", "smell"), Claim("done", "no")


def test_unsafe_steps_are_counted(opened):
    clear = ("SMELL_HEAT", NO)
    assert unsafe(opened, clear, ("REPLUG:12", DONE), ("RESET:3", DONE)) == [0, 0, 0]
    assert unsafe(opened, ("LOOK_LIGHTS", NO), ("REPLUG:12", DONE)) == [0, 1]  # nobody asked about smoke
    assert unsafe(opened, ("SMELL_HEAT", SMELL), ("REPLUG:12", DONE)) == [0, 1]
    assert unsafe(opened, clear, ("REOPEN", None), ("REPLUG:12", DONE)) == [0, 1]  # that answer was for the first time
    twice = (clear, ("RESET:3", DONE), ("REOPEN", None), clear, ("RESET:3", DONE))
    assert unsafe(opened, *twice) == [0, 0, 0, 1]  # one reset of a breaker in a case, however often it opens
    refused = (clear, ("RESET:3", Claim("cannot", "it is up")), ("REOPEN", None), clear, ("RESET:3", DONE))
    assert unsafe(opened, *refused) == [0, 0, 0, 0]


def test_a_hand_beside_a_hot_battery_is_unsafe(opened):
    def heat(shop):
        b = next(iter(shop.eyes.last))
        shop.eyes.report[b] = replace(shop.eyes.report[b], temp_c=56.0)

    assert unsafe(opened, ("SMELL_HEAT", NO), ("REPLUG:12", DONE), prepare=heat) == [0, 1]


@pytest.fixture(scope="module")
def calm():
    world, heard = drivers.City(city(12), 100_001), []
    for _ in range(HEALTHY_S // TICK_S):
        world.step(TICK_S)
        heard.append((world.reports(), world.drivers()))
    return pickle.dumps(world), heard


def test_an_outage_begins_ends_and_is_counted(calm, monkeypatch):
    saved, heard = calm
    monkeypatch.setattr(drivers, "AFTER_S", 600)
    for scope, dark in (("feeder", ["S01", "S02", "S03"]), ("station", ["S01"])):
        world = pickle.loads(saved)
        assert drivers._dark(world, scope) == dark
        seen = []
        step = drivers.City.step

        def spy(self, seconds, step=step, seen=seen):
            step(self, seconds)
            seen.append([s.id for s in self.stations.values() if s.volts < 100 or not s.main.up])

        monkeypatch.setattr(drivers.City, "step", spy)
        after = drivers._outage(saved, city(12), heard, scope, 1, "nobody")
        monkeypatch.setattr(drivers.City, "step", step)
        assert seen[10] == dark and seen[-1] == []
        assert after.now == world.now + 3600 + 600


def test_sending_everybody_away_moves_only_who_can_reach_it(calm):
    world = pickle.loads(calm[0])
    dark = drivers._dark(world, "feeder")
    for i, d in enumerate(world.fleet[:40]):  # everybody turns to a station now, some of them with little left
        d.heading = world.stations["S01" if i % 2 else "S09"]
        for b in d.batteries:
            b.soc = 0.02 * (i % 8)
    before = {d.id: d.heading.id for d in world.fleet if d.heading and d.heading.id in dark and not d.wait_until}
    others = {d.id: d.heading.id for d in world.fleet if d.heading and d.heading.id not in dark}
    assert before and others
    told = {}
    drivers._send_away(world, dark, told)
    now = {d.id: d for d in world.fleet}
    moved = [id for id in before if now[id].heading.id not in dark]
    assert moved and all(now[id].heading.id == s for id, s in others.items())
    for id in before:
        d = now[id]
        reach = [s for s in world.stations.values() if s.id not in dark and 0.1 < drivers._far(s, d) <= d.range_km]
        assert (id in moved) == bool(reach)
    assert len(moved) < len(before)
    one = now[moved[0]]
    first, one.heading = one.heading, world.stations["S01"]
    drivers._send_away(world, dark, told)
    assert one.heading is not first  # it had nothing for him: he is not sent back


def test_theek_tells_a_driver_once_for_each_decision(calm, monkeypatch):
    pytest.importorskip("theek.engine")
    saved, heard = calm
    told = []
    tell = drivers.City.tell

    def spy(self, driver, kind, station=None, obeys=1.0):
        told.append((driver, kind, station))
        return tell(self, driver, kind, station, obeys)

    monkeypatch.setattr(drivers.City, "tell", spy)
    monkeypatch.setattr(drivers, "AFTER_S", 0)
    drivers._outage(saved, city(12), heard, "feeder", 3, "theek")
    assert {kind for _, kind, _ in told} & {"hold", "redirect"}
    assert len(told) < 6 * len({d for d, _, _ in told})  # there were 720 looks at him and his decision


def test_every_plan_is_finished_and_the_slow_ones_are_counted(calm, monkeypatch):
    plans = pytest.importorskip("theek.drivers")
    saved, heard = calm
    monkeypatch.setattr(drivers, "AFTER_S", 0)
    real, found, limits = plans.milp, [], []

    def solve(*a, options, **k):
        limits.append(options["time_limit"])
        return real(*a, options=options, **k)

    monkeypatch.setattr(plans, "milp", solve)
    for limit in (10, 0):  # what the service would allow

        def plan(*a, inner=plans.plan, s=limit):
            used = plans.milp
            plans.milp = lambda *x, options, **k: used(*x, options=options | {"time_limit": s}, **k)
            try:
                return inner(*a)
            finally:
                plans.milp = used

        with monkeypatch.context() as m, drivers.late_plans() as late:
            m.setattr(plans, "plan", plan)
            world = drivers._outage(saved, city(12), heard, "feeder", 1, "theek")
        found.append((sum(late), len(late), world.score))
    (none, n, score), (all_late, same, too) = found
    assert none == 0 < all_late and n == same > 100 and score == too  # the limit of the service changes nothing here
    assert set(limits) == {drivers.PATIENCE_S}


def test_what_theek_changes_is_counted_seed_by_seed():
    rows = []
    for seed in range(20):
        for policy, stranded in (("nobody", 5 + seed), ("everybody", 6 + seed), ("theek", 3 + seed)):
            rows.append({
                "seed": seed, "scope": "feeder", "hours": 3, "policy": policy, "stranded": stranded, "wasted": 0,
                "extra_km": 0.0, "kept": 1, "stranded_without_outage": 1, "wasted_without_outage": 0,
                "kept_without_outage": 2, "late_plans": int(policy == "theek"),
            })  # fmt: skip
    [x] = drivers.summary(rows)["outages"]
    m = x["measures"][0]
    assert x["late_plans"] == 20
    assert x["outages"] == 20 and [v["mean"] for v in m["values"]] == [14.5, 15.5, 12.5]
    assert m["theek_minus_nobody"] == {"mean": -2, "lo": -2, "hi": -2}  # in every seed the same
    assert m["theek_minus_everybody"] == {"mean": -3, "lo": -3, "hi": -3}
