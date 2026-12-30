import itertools
import random
from dataclasses import replace

import pytest
from feeder import Shop

from theek.drivers import Driver, Drivers, km, minutes_to_full, plan
from theek.rooms import layout
from theek.types import Claim

CITY = layout("city")
A, B, C = CITY[0], CITY[1], CITY[2]


def driver(name, heading, *, at=None, range_km=30.0, eta=10.0, needs=1):
    at = at or heading
    return Driver(name, 0.0, at.lat + 0.02, at.lon, heading.id, range_km, eta, needs)


def test_the_last_battery_goes_to_the_driver_who_has_no_other_way():
    near_b = km(driver("x", A), B)
    free = driver("free", A)
    stuck = driver("stuck", A, range_km=near_b * 0.9)
    stock = {A.id: [0.0], B.id: [0.0]}
    for order in ([free, stuck], [stuck, free]):
        assert dict(zip([d.id for d in order], plan(order, CITY, stock), strict=True)) == {"free": B.id, "stuck": A.id}


def test_two_batteries_come_from_one_station():
    assert plan([driver("d", A, needs=2)], CITY, {A.id: [0.0], B.id: [0.0]}) == [None]
    assert plan([driver("d", A, needs=2)], CITY, {A.id: [0.0], B.id: [0.0, 0.0]}) == [B.id]


def test_a_battery_counts_only_if_it_is_full_when_he_arrives():
    stock = {A.id: [9.0]}
    assert plan([driver("d", A, eta=8)], CITY, stock) == [None]
    assert plan([driver("d", A, eta=10)], CITY, stock) == [A.id]
    both = [driver("d", A, eta=10), driver("e", A, eta=20)]
    assert plan(both, CITY, {A.id: [9.0, 30.0]}).count(A.id) == 1


def test_nobody_is_sent_further_than_he_can_go():
    d = driver("d", A, range_km=km(driver("x", A), B) * 0.99)
    assert plan([d], CITY, {B.id: [0.0] * 5}) == [None]


@pytest.mark.parametrize("seed", range(25))
def test_the_plan_is_as_good_as_trying_everything(seed):
    """Two drivers and three stations are few enough to try every plan: stranded first, then wasted."""
    r = random.Random(seed)
    three = [A, B, C]
    drivers = [
        driver(str(i), r.choice(three), range_km=r.choice([1.0, 2.5, 4.0, 9.0]), eta=r.choice([4.0, 9.0]), needs=r.choice([1, 2]))
        for i in range(3)
    ]
    stock = {s.id: [r.choice([0.0, 0.0, 6.0]) for _ in range(r.choice([0, 1, 2]))] for s in three}

    def minute(d, s):
        here = next(x for x in three if x.id == d.heading)
        return d.eta_min if s is here else 60 * km(d, s) / min(60, max(8, 60 * km(d, here) / d.eta_min))

    def harm(choice):
        for s in three:
            coming = sorted((minute(d, s), d.needs) for d, c in zip(drivers, choice, strict=True) if c is s)
            for k, (t, _) in enumerate(coming):
                if sum(n for _, n in coming[: k + 1]) > sum(x <= t for x in stock[s.id]):
                    return None
        stranded = wasted = 0
        for d, c in zip(drivers, choice, strict=True):
            here = next(s for s in three if s.id == d.heading)
            if c is None:
                left = d.range_km - km(d, here)
                ok = any(km(here, s) <= left and stock[s.id] for s in three if s is not here)
                wasted, stranded = wasted + ok, stranded + (not ok)
            elif c is not here and km(d, c) > d.range_km:
                return None
        return stranded, wasted

    best = min(h for c in itertools.product([*three, None], repeat=3) if (h := harm(c)) is not None)
    found = [next((s for s in three if s.id == t), None) for t in plan(drivers, three, stock)]
    assert harm(found) == best


def city(dead=(), dark=()):
    shop = Shop("city", soc=0.97).run(1)
    for name in dark:
        for socket in range(1, 13):
            shop.soc[shop.place[name, socket]] = 0.3
    shop.dark = set(dark)
    return shop.run(3)


def drive(shop, *drivers):
    shop.engine.drivers.take([replace(d, ts=shop.t) for d in drivers], 100)
    shop.run(1)
    return {d.id: d.decision for d in shop.engine.drivers.known.values()}


def test_told_once_and_again_only_if_it_changes():
    shop = city()
    first = drive(shop, driver("d", A))["d"]
    assert (first["kind"], first["station"]) == ("keep", A.id)
    for n in range(8):
        assert drive(shop, driver("d", A, at=replace(A, lat=A.lat - 0.004 * n)))["d"] == first
    shop.dark = {A.id}
    for socket in range(1, 13):
        shop.soc[shop.place[A.id, socket]] = 0.3
    told = drive(shop, driver("d", A))["d"]
    assert told["kind"] == "redirect" and told["station"] != A.id
    # He follows: his heading is the new station now, and his message stays the same.
    there = next(s for s in CITY if s.id == told["station"])
    assert drive(shop, driver("d", there, at=A))["d"] == told


def test_who_is_about_to_arrive_is_not_sent_away():
    shop = city(dark=[A.id])
    assert drive(shop, driver("d", A, eta=0.8))["d"]["kind"] == "keep"
    assert drive(shop, driver("e", A, eta=8))["e"]["kind"] == "redirect"


def test_nobody_is_sent_to_a_station_in_danger_and_the_partner_sees_held_pairs():
    shop = city()
    shop.engine.claims(A.id, [Claim("hazard")])
    told = drive(shop, driver("d", A))["d"]
    assert told["kind"] == "redirect" and told["station"] != A.id
    shop.run(1)
    assert shop.engine.sites[told["station"]].line.held == 1
    assert shop.engine.sites[A.id].line.held == 0


def test_the_score_counts_each_trip_once():
    shop = city(dark=[B.id])
    drive(shop, driver("d", A, eta=0.0), driver("e", B, eta=0.0), driver("f", C, eta=5, range_km=0.0))
    drive(shop, driver("d", A, eta=0.0), driver("e", B, eta=0.0), driver("f", C, eta=5, range_km=0.0))
    assert shop.engine.drivers.score == {"arrived_ok": 1, "wasted": 1, "stranded": 1}


def test_who_can_no_longer_reach_the_station_he_was_sent_to_is_not_sent_there():
    d = driver("d", A, range_km=30.0)
    d.decision = {"kind": "redirect", "station": B.id}
    stock = {B.id: [0.0]}
    assert plan([d], CITY, stock) == [B.id]
    d.range_km = km(d, B) * 0.95  # he drives and uses his range
    assert plan([d], CITY, stock) == [B.id]
    d.range_km = km(d, B) * 0.5
    assert plan([d], CITY, stock) == [None]


def test_a_range_that_is_corrected_while_the_clock_stands_counts_at_once():
    known = Drivers()
    known.take([driver("d", A, range_km=30.0)], 10)
    known.urgent = False
    assert known.take([driver("d", A, range_km=2.0)], 10) == 1
    assert known.known["d"].range_km == 2.0 and known.urgent
    known.urgent = False
    assert known.take([driver("d", A, range_km=1.9)], 10) == 1 and not known.urgent
    assert known.take([replace(driver("d", A), ts=-1.0)], 10) == 0


def test_time_to_full_follows_the_charging_curve():
    assert minutes_to_full(0.95, 0.35) == pytest.approx(0)
    assert minutes_to_full(0.45, 0.35) - minutes_to_full(0.80, 0.35) == pytest.approx(60)
    soc, minutes = 0.6, 0.0
    while soc < 0.95:
        soc += 0.35 / 3600 * (1 if soc <= 0.8 else 1 - 0.9 * (soc - 0.8) / 0.15)
        minutes += 1 / 60
    assert minutes_to_full(0.6, 0.35) == pytest.approx(minutes, rel=0.01)


def test_the_room_learns_how_fast_batteries_fill():
    d = Drivers()
    for _ in range(600):
        d.learn_speed(0.7)
    assert d.per_hour == pytest.approx(0.7, abs=0.01)
