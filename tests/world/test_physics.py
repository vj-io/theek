import hashlib
import math
import subprocess
import sys

import pytest
from meter import meters, watch

from world import Refusal, World, city, table


def shop(seed=100_001, stations=3, warm=3600) -> World:
    world = World(city(stations), seed)
    world.step(warm)
    world.reports()
    return world


def charging(world, soc=None):
    """A socket of S01 with a battery that takes the full current; its charge can be set."""
    socket = next(s for s in world.stations["S01"].sockets.values() if s.battery and s.battery.amps == 25)
    socket.battery.soc = soc or socket.battery.soc
    return socket


def digest(seed=100_003, step=30) -> str:
    world = World(city(3), seed)
    seen = hashlib.sha256()
    for minute in range(120 * 60 // step):
        world.step(step)
        if (minute + 1) * step == 1800:
            world.sabotage("S01", "ROW_TRIP+CHARGER_DEAD")
        if (minute + 1) * step % 30 == 0:
            seen.update(repr((world.reports(), world.drivers())).encode())
    return seen.hexdigest()


def test_same_seed_same_world_in_any_process():
    code = "import sys; sys.path.insert(0, 'tests/world'); from test_physics import digest; print(digest())"
    runs = {
        subprocess.run(
            [sys.executable, "-c", code], env={"PYTHONHASHSEED": h}, capture_output=True, text=True, check=True
        ).stdout.strip()
        for h in ("1", "2")
    }
    assert runs == {digest()}
    assert digest(seed=100_004) not in runs


def test_the_size_of_a_step_does_not_matter():
    assert digest(step=30) == digest(step=1) == digest(step=15)


def test_current_follows_charge():
    world = shop()
    st = world.stations["S01"]
    s = charging(world)
    for soc, amps in ((0.3, 25), (0.8, 25), (0.875, 13.75), (0.9499, 2.5), (0.95, 0)):
        s.battery.soc = soc
        world.flow(st, 0)
        assert s.battery.amps == pytest.approx(amps, abs=0.05)
    s.battery.soc = 0.5
    world.flow(st, 0)
    world.step(600)
    assert s.battery.soc == pytest.approx(0.5 + 25 * 600 / 3600 / 39.06, abs=0.001)


@pytest.mark.parametrize("link", ["feeder", "meter", "main", "row", "wire", "switch", "charger", "plug", "battery"])
def test_current_needs_every_link(link):
    world = shop()
    st = world.stations["S01"]
    s = charging(world)
    if link == "feeder":
        st.feeder.cut_until = math.inf
    elif link == "meter":
        st.meter_empty = True
    elif link == "main":
        st.main.up = False
    elif link == "row":
        s.row.breaker.up = False
    elif link == "wire":
        s.row.cut = True
    elif link == "switch":
        s.on = False
    elif link == "charger":
        s.dead = True
    elif link == "plug":
        s.plug_in = False
    else:
        s.battery.locked = True
    world.flow(st, 0)
    assert s.battery.amps == 0


def test_reports_every_30_seconds_with_loss_delay_and_noise():
    world = World(city(3), 100_005)
    came, late, off = [], [], []
    for _ in range(4 * 720):
        world.step(5)
        for r in world.reports():
            came.append(r)
            late.append(world.now - r.ts)
            if r.station and r.soc < 0.79 and r.current_a > 5:
                off.append(r.current_a / 25 - 1)
    first = {}
    for r in came:
        first.setdefault(r.battery, r.ts)
        assert (r.ts - first[r.battery]) % 30 == pytest.approx(0, abs=1e-3) or (r.ts - first[r.battery]) % 30 > 29.99
    expected = len(world.batteries) * 4 * 120
    assert 0.003 < 1 - len(came) / expected < 0.007  # one in 200
    assert 0 <= min(late) and 9 < max(late) <= 15  # up to ten seconds, seen in ticks of five
    assert len({round(t % 30) for t in first.values()}) > 20  # random phases
    spread = (sum(x * x for x in off) / len(off)) ** 0.5
    assert 0.017 < spread < 0.023


def test_a_report_never_carries_the_socket():
    world = shop()
    world.step(60)
    fields = set(world.reports()[0].__slots__)
    assert fields == {"battery", "station", "ts", "soc", "current_a", "voltage_v", "temp_c", "source", "mains"}


def test_silent_battery_sends_nothing_and_charges():
    world = shop()
    b = charging(world, soc=0.3).battery
    b.silent_until, before = math.inf, b.soc
    world.step(600)
    assert b.id not in {r.battery for r in world.reports()}
    assert b.soc > before


def test_partner_fills_a_free_socket_with_the_emptiest_battery_after_a_minute_or_two():
    world = shop(stations=1)
    world.fleet.clear()
    st = world.stations["S01"]
    batteries = list(st.batteries.values())
    for b in batteries:
        world._take_off(b)
        b.soc = 0.95
    low, lower = batteries[:2]
    low.soc, lower.soc = 0.3, 0.2
    for s in list(st.sockets.values())[1:]:
        s.battery = batteries[-1]  # only one place is free
    world._call(st)
    world.step(25)
    assert lower.socket is None
    world.step(40)  # one more waits, so he is quick
    assert lower.socket is st.sockets[1] and low.socket is None
    st.sockets[2].battery = None
    world._call(st)
    world.step(40)
    assert low.socket is None
    world.step(65)
    assert low.socket is st.sockets[2]


def test_batteries_are_neither_lost_nor_made():
    world = shop()
    world.step(4 * 3600)
    held = [b.id for st in world.stations.values() for b in st.batteries.values()] + [
        b.id for d in world.fleet for b in d.batteries
    ]
    assert sorted(held) == sorted(b.id for b in world.batteries)
    for st in world.stations.values():
        assert 20 <= len(st.batteries) <= 24
        for s in st.sockets.values():
            assert s.battery is None or (s.battery.socket is s and s.battery.id in st.batteries)


def test_batteries_follow_from_sockets():
    for layout, sockets in ((table(), 4), (city(12), 12), (city(6, 5, 8), 40)):
        counts = [len(st.batteries) for st in World(layout, 100_007).stations.values()]
        assert all(1.75 * sockets <= n <= 2 * sockets for n in counts)
    assert 74 <= sum(counts) / len(counts) <= 78


def test_table_room_and_whole_city_stay_healthy():
    for layout in (table(), city(12)):
        world = World(layout, 100_006)
        assert watch(world, meters(world), 4 * 3600) == []
        assert world.score["arrived_ok"] >= len(world.fleet) // 2


# --- drivers ----------------------------------------------------------------------------------------------------------


def on_the_way(world):
    for _ in range(240):
        if any(d.heading for d in world.fleet):
            break
        world.step(30)
    return next(d for d in world.fleet if d.heading)


def test_range_falls_and_a_driver_leaves_with_full_batteries():
    world = shop()
    d = on_the_way(world)
    row = next(r for r in world.drivers() if r["driver"] == d.id)
    assert set(row) == {"driver", "ts", "lat", "lon", "heading", "range_km", "eta_min", "needs"}
    before, empties = d.range_km, d.batteries
    world.step(60)
    assert d.range_km < before
    station = d.heading
    world.step(3600)
    assert all(b.station is station for b in empties)
    assert world.score["arrived_ok"] > 0


def test_empty_shelf_is_a_wasted_visit_and_no_range_is_stranded():
    world = shop()
    for b in world.batteries:
        if b.station:
            b.soc, b.locked = 0.3, True  # nothing full anywhere, for ever
    world.step(4 * 3600)
    assert world.score["wasted"] > 5 and world.score["stranded"] > 5
    waiting = next(d for d in world.fleet if d.stranded)
    for b in waiting.heading.batteries.values():
        b.soc = 0.95
    world.step(3700)
    assert not waiting.stranded and waiting.range_km > 20


def test_driver_follows_a_message_with_probability_obeys():
    world = shop(stations=12)
    d = on_the_way(world)
    other = next(id for id in world.stations if id != d.heading.id)
    assert not world.tell(d.id, "redirect", other, obeys=0) and d.heading.id != other
    assert world.tell(d.id, "redirect", other) and d.heading.id == other
    follows = sum(world.tell(d.id, "keep", None, obeys=0.7) for _ in range(500))
    assert 310 < follows < 390
    with pytest.raises(Refusal):
        world.tell("D-999", "keep")


def test_a_held_pair_waits_for_its_driver():
    world = shop()
    d = on_the_way(world)
    st = d.heading
    world.tell(d.id, "hold", st.id)
    ready = st.full()
    for b in ready[len(d.batteries) :]:
        b.soc, b.locked = 0.3, True
    rival = next(x for x in world.fleet if x is not d)
    rival.heading = st
    world._arrive(rival)
    assert world.score["wasted"] == 1
    d.x, d.y = st.x, st.y
    world._arrive(d)
    assert d.range_km > 40 and not st.promised


# --- hands ------------------------------------------------------------------------------------------------------------


def test_impossible_acts_are_refused_and_change_nothing():
    world = shop()
    st = world.stations["S01"]
    s = charging(world)
    free = next(x for x in st.sockets.values() if x.battery is None)
    on_road = world.fleet[0].batteries[0].id
    impossible = [
        ("unplug", {"socket": free.n}, "socket_empty"),
        ("plug", {"socket": free.n}, "socket_empty"),
        ("plug", {"socket": s.n}, "already_in"),
        ("unplug", {"socket": 13}, "no_such_socket"),
        ("unplug", {"socket": None}, "no_such_socket"),
        ("move_battery", {"battery": on_road, "socket": 1}, "no_such_battery"),
        ("move_battery", {"battery": s.battery.id, "socket": s.n}, "already_there"),
        ("move_battery", {"battery": s.battery.id, "socket": "roof"}, "no_such_socket"),
        ("lever", {"which": "main", "up": True}, "already_up"),
        ("lever", {"which": 4, "up": True}, "no_such_lever"),
        ("lever", {"which": 1, "up": "down"}, "bad_args"),
        ("charger_switch", {"socket": s.n, "on": True}, "already_on"),
        ("take_out", {"battery": ["x"]}, "no_such_battery"),
        ("take_out", {}, "bad_args"),
        ("bypass", {"socket": 1}, "no_such_act"),
    ]
    before = world.truth("S01"), s.battery.amps
    for act, args, code in impossible:
        with pytest.raises(Refusal) as refusal:
            world.hands("S01", act, args)
        assert refusal.value.code == code, (act, args)
        assert refusal.value.en and refusal.value.hi
    assert (world.truth("S01"), s.battery.amps) == before == (set(), 25)
    with pytest.raises(Refusal):
        world.hands("S99", "plug", {"socket": 1})


def test_hands_act_at_once_and_truth_follows():
    world = shop()
    s = charging(world)
    b = s.battery
    world.hands("S01", "unplug", {"socket": s.n})
    assert b.amps == 0 and world.truth("S01") == {f"PLUG_LOOSE:{s.n}"}
    world.hands("S01", "plug", {"socket": s.n})
    world.hands("S01", "lever", {"which": "main", "up": False})
    assert b.amps == 0 and world.truth("S01") == {"MAIN_TRIP"} and not world.look("S01", "LOOK_LIGHTS")
    world.hands("S01", "lever", {"which": "main", "up": True})
    world.hands("S01", "charger_switch", {"socket": s.n, "on": False})
    assert b.amps == 0 and len(world.truth("S01")) == 1 and not world.look("S01", "LOOK_LAMP", (s.n,))
    world.hands("S01", "charger_switch", {"socket": s.n, "on": True})
    assert b.amps == 25 and world.truth("S01") == set()


def test_moving_onto_a_taken_socket_swaps_the_two():
    world = shop()
    a = charging(world)
    c = next(s for s in world.stations["S01"].sockets.values() if s.battery and s is not a)
    x, y = a.battery, c.battery
    world.hands("S01", "move_battery", {"battery": x.id, "socket": c.n})
    assert (a.battery, c.battery) == (y, x)
    world.hands("S01", "take_out", {"battery": x.id})
    world.reports()
    world.step(300)
    assert x.id not in {r.battery for r in world.reports()}  # switched off
    assert c.battery is not x


def test_partner_does_not_undo_what_hands_did():
    world = shop()
    s = charging(world, soc=0.2)
    world.hands("S01", "unplug", {"socket": s.n})
    world.step(1800)
    assert not s.plug_in and s.battery.amps == 0


def test_a_closed_socket_stays_empty_until_it_is_repaired():
    w = shop()
    w.hands("S01", "close_socket", {"socket": 4})
    seen = set()
    for _ in range(120):
        w.step(60)
        seen |= {n for n, s in w.station("S01").sockets.items() if s.battery}
    assert 4 not in seen and len(seen) == 11
    w.repair("S01", 4)
    w.step(3600)
    assert w.station("S01").sockets[4].battery


def test_the_stage_can_start_with_a_battery_that_wants_charge_in_every_socket():
    plain, full = World(city(3), 100_001), World(city(3), 100_001, full=True)
    sockets = full.stations["S01"].sockets.values()
    assert any(s.battery is None for s in plain.stations["S01"].sockets.values())
    assert all(s.battery and s.battery.soc <= 0.6 for s in sockets)
    for name in ("S02", "S03"):  # nobody else notices, and the same faults and drivers follow
        now = [(s.battery and (s.battery.id, s.battery.soc)) for s in full.stations[name].sockets.values()]
        assert now == [(s.battery and (s.battery.id, s.battery.soc)) for s in plain.stations[name].sockets.values()]
    full.step(120)
    amps = {r.battery: r.current_a or 0 for r in full.reports() if r.station == "S01"}
    assert all(amps[s.battery.id] > 1 for s in sockets if s.battery)
