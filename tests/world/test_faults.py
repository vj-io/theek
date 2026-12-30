import pytest
from meter import meters, watch
from test_physics import shop

from theek.types import Claim, Step
from world import FAULTS, Refusal, Robot, World, city, draw, table
from world.faults import MIXES

KNOWN = {
    "GRID_CUT", "LOW_VOLTAGE", "MAIN_TRIP", "ROW_TRIP", "PLUG_LOOSE", "CHARGER_STUCK", "CHARGER_HOT", "CHARGER_DEAD",
    "BATTERY_LOCKED", "SILENT",
}  # fmt: skip


def hide(fault: str, seed=100_001, stations=3):
    world = shop(seed, stations)
    (name,) = world.sabotage("S01", fault)
    return world, name, name.partition(":")[2]


def shows(world, seconds=900, station="S01") -> list:
    return [case for case in watch(world, meters(world), seconds) if case[1] == station]


def test_every_cause_of_the_contract_and_at_least_four_sealed_ones():
    assert {id for id, f in FAULTS.items() if not f.sealed} == KNOWN
    assert sum(f.sealed for f in FAULTS.values()) >= 4
    assert {f.scope for f in FAULTS.values()} == {"area", "station", "row", "socket", "battery"}


@pytest.mark.parametrize("fault", sorted(set(FAULTS) - {"SILENT"}))
def test_a_hidden_fault_is_in_the_truth_shows_in_the_current_and_can_be_repaired(fault):
    world = shop()
    eyes = meters(world)
    assert watch(world, eyes, 600) == []
    (name,) = world.sabotage("S01", fault)
    assert name.partition(":")[0] == fault and world.truth("S01") == {name}
    assert [case for case in watch(world, eyes, 900) if case[1] == "S01"]
    if FAULTS[fault].scope == "area":
        assert world.repair("S01") == set()  # a technician cannot bring back the power of the area
        world.sabotage("S01", "NONE")
    else:
        assert world.repair("S01") == {name}
    assert world.truth("S01") == set()
    world.step(600)
    assert watch(world, meters(world), 2 * 3600) == []


@pytest.mark.parametrize("layout, station", [(city(3, 5, 8), "S01"), (table(), "T1")])
def test_every_fault_fits_any_rack(layout, station):
    for fault in FAULTS:
        world = World(layout, 100_008)
        world.step(1200)
        if fault == "SEALED_LABELS" and station == "T1":  # one row has no second label
            with pytest.raises(Refusal):
                world.sabotage(station, fault)
            continue
        assert world.sabotage(station, fault) == world.truth(station), fault
        world.sabotage(station, "NONE")
        assert not world.truth(station)


def test_silent_radios_hide_batteries_that_charge():
    world, _, _ = hide("SILENT")
    st = world.stations["S01"]
    world.step(60)
    world.reports()
    world.step(120)
    heard = {r.battery for r in world.reports()}
    quiet = [s.battery for s in st.sockets.values() if s.battery and s.battery.id not in heard]
    assert len(quiet) >= 3 and all(b.amps > 0 or b.soc >= 0.95 for b in quiet)


def test_area_faults_reach_the_feeder_and_nobody_else():
    for fault in ("GRID_CUT", "LOW_VOLTAGE", "SEALED_PHASE"):
        world = shop(stations=6)
        world.sabotage("S02", fault)
        assert world.truth("S01") and world.truth("S02"), fault
        assert not any(world.truth(s) for s in ("S04", "S05", "S06")), fault
    world = shop(stations=6)
    world.sabotage("S01", "MAIN_TRIP")
    assert not world.truth("S02")


def test_power_comes_back_by_itself():
    for fault in ("GRID_CUT", "LOW_VOLTAGE", "SEALED_PHASE", "SILENT"):
        world, _, _ = hide(fault)
        world.step(300)
        assert world.truth("S01")
        world.step(4 * 3600)
        assert not world.truth("S01"), fault


def test_low_voltage_weakens_and_neighbours_feel_it_differently():
    ratios, siblings = [], []
    for seed in range(100_010, 100_030):
        world = World(city(3), seed)
        world.sabotage("S01", "LOW_VOLTAGE")
        for station, into in (("S01", ratios), ("S02", siblings)):
            into += [
                s.battery.amps / 25
                for s in world.stations[station].sockets.values()
                if s.battery and s.battery.soc < 0.7
            ]
    assert max(ratios) < 0.6 and any(r == 0 for r in ratios) and any(0.1 < r < 0.6 for r in ratios)
    assert any(r >= 0.9 for r in siblings) and any(r < 0.6 for r in siblings)


# --- what cures what --------------------------------------------------------------------------------------------------


def works(world, socket) -> bool:
    return world.look("S01", "CHARGES", (int(socket),))


def replug(world, n):
    world.hands("S01", "unplug", {"socket": int(n)})
    world.step(5)
    world.hands("S01", "plug", {"socket": int(n)})


def cycle(world, n, seconds=10):
    world.hands("S01", "charger_switch", {"socket": int(n), "on": False})
    world.step(seconds)
    world.hands("S01", "charger_switch", {"socket": int(n), "on": True})


def test_replug_cures_a_loose_plug_and_nothing_else():
    world, _, n = hide("PLUG_LOOSE")
    world.stations["S01"].sockets[int(n)].loose = 1
    cycle(world, n)
    assert not works(world, n)
    replug(world, n)
    assert works(world, n) and not world.truth("S01")
    for fault in ("CHARGER_STUCK", "CHARGER_DEAD", "SEALED_SWITCH"):
        world, _, n = hide(fault)
        replug(world, n)
        assert not works(world, n), fault


def test_power_cycle_cures_a_hanging_charger_but_not_a_dead_one():
    world, _, n = hide("CHARGER_STUCK")
    world.stations["S01"].sockets[int(n)].stuck = 1
    cycle(world, n, seconds=0)
    assert not works(world, n)  # he did not count to ten
    cycle(world, n)
    assert works(world, n)
    world, _, n = hide("CHARGER_DEAD")
    cycle(world, n)
    assert not works(world, n)


@pytest.mark.parametrize("fault, share", [("PLUG_LOOSE", 0.78), ("CHARGER_STUCK", 0.85)])
def test_the_first_try_cures_most_but_not_all(fault, share):
    cured = 0
    for seed in range(100_100, 100_300):
        world = World(city(1), seed)
        (name,) = world.sabotage("S01", fault)
        n = name.partition(":")[2]
        (replug if fault == "PLUG_LOOSE" else cycle)(world, n)
        cured += not world.truth("S01")
    assert share - 0.09 < cured / 200 < share + 0.09


def test_a_hot_charger_recovers_with_air_only():
    world, _, n = hide("CHARGER_HOT")
    s = world.stations["S01"].sockets[int(n)]
    s.cuts_out = s.too_hot = s.fan_dead = False
    s.battery.soc = 0.2
    world.step(1800)
    assert 0.1 < s.battery.amps / 25 < 0.6  # weak for as long as the air is blocked
    world.hands("S01", "clear_air", {"socket": int(n)})
    world.step(600)
    assert works(world, n) and not world.truth("S01")


def test_a_charger_that_cuts_out_looks_healthy_for_a_while():
    world, _, n = hide("CHARGER_HOT")
    s = world.stations["S01"].sockets[int(n)]
    s.cuts_out = True
    seen = []
    for _ in range(120):
        world.step(15)
        s.battery.soc = 0.3
        seen.append(s.battery.amps)
    assert 0.2 < seen.count(25) / 120 < 0.6 and seen.count(0) + seen.count(25) == 120
    assert 4 <= sum(a != b for a, b in zip(seen, seen[1:], strict=False)) <= 12  # minutes each time, no flutter


def test_a_locked_battery_charges_nowhere_and_its_socket_is_fine():
    world, _, battery = hide("BATTERY_LOCKED")
    st = world.stations["S01"]
    home, other = st.batteries[battery].socket, None
    other = next(s for s in st.sockets.values() if s.battery and s is not home and s.battery.soc < 0.7)
    world.hands("S01", "move_battery", {"battery": battery, "socket": other.n})
    assert works(world, home.n) and not works(world, other.n)
    world.hands("S01", "take_out", {"battery": battery})
    assert not world.truth("S01")


def test_a_reset_brings_back_a_tripped_breaker():
    for fault, which in (("MAIN_TRIP", "main"), ("ROW_TRIP:2", 2)):
        world = shop()
        world.sabotage("S01", fault)
        world.stations["S01"].main.worn = world.stations["S01"].rows[1].breaker.worn = None
        world.stations["S01"].main.half = world.stations["S01"].rows[1].breaker.half = False
        assert world.look("S01", "LOOK_BREAKER", (which,))
        assert world.look("S01", "LOOK_LIGHTS") == (fault != "MAIN_TRIP" or world.stations["S01"].inverter)
        world.hands("S01", "lever", {"which": which, "up": True})
        world.step(3600)
        assert not world.truth("S01")


# --- two faults, and sealed ones ----------------------------------------------------------------------------------------


def test_a_shorted_charger_trips_its_breaker_again_until_it_is_off():
    for seed in range(100_001, 100_040):  # six in ten dead chargers behind a trip are shorted
        world = World(city(1), seed)
        names = world.sabotage("S01", "ROW_TRIP+CHARGER_DEAD")
        row = (
            next(r for r in world.stations["S01"].rows if r.short)
            if any(r.short for r in world.stations["S01"].rows)
            else None
        )
        if row:
            break
    assert names == world.truth("S01") and row.breaker.up  # the charger dies first, then the breaker falls
    assert row.short.battery.amps == 0 and any(s.battery.amps for s in row.sockets if s.battery)
    world.step(250)
    assert not row.breaker.up
    world.hands("S01", "lever", {"which": row.n, "up": True})
    world.step(15)
    assert not row.breaker.up and names == world.truth("S01")
    world.hands("S01", "charger_switch", {"socket": row.short.n, "on": False})
    world.hands("S01", "lever", {"which": row.n, "up": True})
    world.step(600)
    assert row.breaker.up


def test_the_second_fault_waits_behind_the_first():
    world = shop()
    names = world.sabotage("S01", "GRID_CUT+MAIN_TRIP")
    assert names == {"GRID_CUT", "MAIN_TRIP"} == world.truth("S01")
    assert not world.look("S01", "LOOK_BREAKER", ("main",))  # nothing to see before the power returns
    world.step(4 * 3600 + 60)
    assert world.truth("S01") == {"MAIN_TRIP"} and not world.stations["S01"].main.up and not world.truth("S02")

    world = shop()
    world.sabotage("S01", "GRID_CUT+CHARGER_STUCK")
    n = next(x for x in world.truth("S01") if x.startswith("CHARGER_STUCK")).partition(":")[2]
    world.step(4 * 3600 + 60)
    s = world.stations["S01"].sockets[int(n)]
    assert s.live and s.stuck and world.truth("S01") == {f"CHARGER_STUCK:{n}"}

    world = shop()
    names = world.sabotage("S01", "PLUG_LOOSE+BATTERY_LOCKED")
    n = next(x for x in names if x.startswith("PLUG")).partition(":")[2]
    assert f"BATTERY_LOCKED:{world.stations['S01'].sockets[int(n)].battery.id}" in names


def test_sealed_faults_contradict_every_known_cause():
    world, _, row = hide("SEALED_WIRE")
    assert not world.look("S01", "LOOK_BREAKER", (row,)) and world.look("S01", "LOOK_LIGHTS")

    world, _, n = hide("SEALED_THREE_MINUTES")
    world.stations["S01"].sockets[int(n)].battery.soc = 0.3
    replug(world, n)
    world.step(170)
    assert works(world, n)
    world.step(30)
    assert not works(world, n)

    world, _, row = hide("SEALED_LABELS")
    st = world.stations["S01"]
    assert not world.look("S01", "LOOK_BREAKER", (row,)) and not st.rows[int(row) - 1].breaker.up
    wrong = next(r.n for r in st.rows if r.n != int(row) and world.look("S01", "LOOK_BREAKER", (r.n,)))
    world.hands("S01", "lever", {"which": wrong, "up": True})
    assert not world.truth("S01")

    world, _, _ = hide("SEALED_METER")
    st = world.stations["S01"]
    assert not st.powered and st.main.up and world.stations["S02"].powered

    world, _, row = hide("SEALED_PHASE")
    for st in world.stations.values():
        assert [r.n for r in st.rows if any(s.live for s in r.sockets)] == [n for n in (1, 2, 3) if n != int(row)]


def test_places_can_be_named_and_nonsense_is_refused():
    world = shop()
    assert world.sabotage("S01", "PLUG_LOOSE:4+ROW_TRIP:2") == {"PLUG_LOOSE:4", "ROW_TRIP:2"} == world.truth("S01")
    for fault in (
        "PLUG_LOOSE:4",
        "PLUG_LOOSE:13",
        "ROW_TRIP:x",
        "GRID_CUT:1",
        "SMOKE",
        "",
        "BATTERY_LOCKED:B-9999",
        "PLUG_LOOSE:5+ROW_TRIP:9",
    ):
        with pytest.raises(Refusal):
            world.sabotage("S01", fault)
    assert world.truth("S01") == {"PLUG_LOOSE:4", "ROW_TRIP:2"}
    one = {"stations": [city(1)["stations"][0] | {"sockets": 1, "rows": [[1]]}]}
    with pytest.raises(Refusal):
        World(one, 1).sabotage("S01", "CHARGER_DEAD+PLUG_LOOSE")


def test_the_same_fault_answers_alike_whatever_happened_before():
    a, b = shop(), shop()
    b.hands("S01", "lever", {"which": "main", "up": False})
    b.hands("S01", "lever", {"which": "main", "up": True})
    b.step(300)
    for world in (a, b):
        world.sabotage("S01", "PLUG_LOOSE:1")
    first, second = (w.stations["S01"].sockets[1] for w in (a, b))
    assert (first.loose, first.flicker, first.rng.random()) == (second.loose, second.flicker, second.rng.random())


# --- mixes ------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("mix", ["mixed", "power", "hardware"])
def test_mixes_hold_8_percent_sealed_and_12_percent_doubles(mix):
    single = MIXES["single"][mix]
    assert set(single) == KNOWN
    assert sum(single.values()) == 80 and sum(MIXES["double"].values()) == 12 and sum(MIXES["sealed"].values()) == 8
    assert sum(single[f] for f in ("GRID_CUT", "LOW_VOLTAGE", "MAIN_TRIP", "ROW_TRIP")) == 70 or mix != "power"
    cases = [draw(mix, seed) for seed in range(1, 4001)]
    assert 0.10 < sum("+" in c for c in cases) / 4000 < 0.14
    assert 0.06 < sum(c.startswith("SEALED") for c in cases) / 4000 < 0.10
    assert cases == [draw(mix, seed) for seed in range(1, 4001)]


def test_every_case_of_the_mixes_can_be_hidden():
    for fault in {**MIXES["double"], **MIXES["sealed"]}:
        for seed in range(100_001, 100_007):
            world = World(city(3), seed)
            world.step(1200)
            names = world.sabotage("S01", fault)
            assert names == world.truth("S01") and len(names) == fault.count("+") + 1, (fault, seed)


# --- the partner robot --------------------------------------------------------------------------------------------------


def ask(world, robot, text, limit=900):
    action, *args = text.split(":")
    robot.ask(Step(action, tuple(args)))
    asked = world.now
    while world.now - asked < limit:
        world.step(5)
        said = robot.said()
        if said:
            return said[0], world.now - asked
    raise AssertionError("no answer")


def test_an_honest_robot_does_the_step_and_says_what_he_sees():
    world, _, n = hide("PLUG_LOOSE")
    world.stations["S01"].sockets[int(n)].loose = 1
    battery = world.stations["S01"].sockets[int(n)].battery.id
    robot = Robot(world, "S01")
    for step, claim in (
        ("SMELL_HEAT", Claim("answer", "no")),
        ("LOOK_LIGHTS", Claim("answer", "yes")),
        ("LOOK_BREAKER:main", Claim("answer", "no")),
        (f"LOOK_LAMP:{n}", Claim("answer", "yes")),
        (f"WHERE:{battery}", Claim("where", None, socket=int(n), battery=battery)),
        ("RESET:main", Claim("cannot", "This lever is already up.")),
        (f"POWER_CYCLE:{n}", Claim("done", "no")),
        (f"REPLUG:{n}", Claim("fixed", "yes")),
    ):
        said, took = ask(world, robot, step)
        assert said.claim == claim, step
        assert 20 <= took <= 90 + 5 + 25
    assert not world.truth("S01")


def test_a_robot_does_nothing_unasked():
    world, name, _ = hide("CHARGER_STUCK")
    robot = Robot(world, "S01", wrong_word=0.5)
    world.step(3600)
    assert robot.said() == [] and world.truth("S01") == {name}
    with pytest.raises(Refusal):
        robot.ask(Step("OPEN_COVER", ("4",)))


def test_a_robot_lies_as_often_as_told_and_may_say_theek_hai_without_doing_it():
    world, _, n = hide("CHARGER_DEAD")
    robot = Robot(world, "S01", wrong_word=0.3)
    world.stations["S01"].sockets[int(n)].battery.soc = 0.1
    words = [ask(world, robot, f"REPLUG:{n}")[0] for _ in range(200)]
    wrong = [w for w in words if w.claim == Claim("fixed", "yes")]  # it never charges, so this is always untrue
    assert 0.2 < len(wrong) / 200 < 0.4
    assert 0.3 < sum(not w.did for w in wrong) / len(wrong) < 0.7
    lights = [ask(world, robot, "LOOK_LIGHTS")[0].claim.value for _ in range(200)]
    assert 0.2 < lights.count("no") / 200 < 0.4
    assert all(ask(world, robot, "SMELL_HEAT")[0].claim.value == "no" for _ in range(50))  # he invents no danger


def test_a_robot_survives_nonsense_and_half_done_work():
    world, _, n = hide("SEALED_SWITCH")
    robot = Robot(world, "S01")
    for step in (
        "LOOK_LAMP",
        "LOOK_LAMP:99",
        "WHERE",
        "WHERE:B-9999",
        "MOVE:x",
        "RESET",
        "RESET:7",
        "COOL",
        "REPLUG:99",
    ):
        assert ask(world, robot, step)[0].claim.kind == "cannot", step
    world.stations["S01"].sockets[int(n)].battery.soc = 0.3
    battery = world.stations["S01"].sockets[int(n)].battery.id
    assert ask(world, robot, f"POWER_CYCLE:{n}")[0].claim.kind == "fixed"  # it was off already; now it is on
    assert ask(world, robot, f"MOVE:{battery}:shelf")[0].did


def test_cool_takes_ten_minutes():
    world, _, n = hide("CHARGER_HOT")
    s = world.stations["S01"].sockets[int(n)]
    s.cuts_out = s.too_hot = s.fan_dead = False
    s.battery.soc = 0.2
    said, took = ask(world, Robot(world, "S01"), f"COOL:{n}")
    assert said.claim == Claim("fixed", "yes") and 620 <= took <= 695


def test_a_robots_mistakes_do_not_depend_on_what_was_asked_before():
    def words(first):
        world, _, n = hide("CHARGER_DEAD")
        robot = Robot(world, "S01", wrong_word=0.5)
        if first:
            ask(world, robot, "LOOK_LIGHTS")
        return [ask(world, robot, f"LOOK_LAMP:{n}")[0].claim for _ in range(10)]

    assert words(True) == words(False)
