from hypothesis import given
from hypothesis import strategies as st

from theek.brain.readings import Place, line, proof, proven, read
from theek.types import Line, Reading, Report, Station, Status

STATION = Station("S1", "One", 0, 0, 12, ((1, 2, 3, 4), (5, 6, 7, 8), (9, 10, 11, 12)), "F1")
GOOD = Line(12, 12, 12, 12, 0, 0)


def report(soc=0.5, current=10.0, ts=1000.0, **more):
    return Report("B-0001", "S1", ts, soc, current, **more)


def runs(battery, *statuses, start=0.0):
    return [Reading(battery, Status(s), start + 30.0 * i, 0.5) for i, s in enumerate(statuses)]


def test_a_reading_follows_the_charge_level():
    assert read(report(), 1000, 10).status is Status.CHARGING
    assert read(report(current=5.9), 1000, 10).status is Status.WEAK
    assert read(report(current=0.9), 1000, 10).status is Status.NONE
    assert read(report(soc=0.875, current=3.4), 1000, 10).status is Status.CHARGING  # 5.5 A is all it should draw
    assert read(report(soc=0.95, current=0.0), 1000, 10).status is Status.FULL
    assert read(report(), 1090, 10).status is Status.CHARGING
    assert read(report(), 1091, 10).status is Status.SILENT
    assert read(report(current=None), 1000, 10).status is Status.SILENT


def test_a_real_device_is_read_by_mains_at_every_charge_level():
    full = read(report(soc=1.0, current=None, source="laptop", mains=True), 1000, 10)
    assert (full.status, full.basis) == (Status.CHARGING, "mains")
    assert read(report(soc=1.0, current=None, source="browser", mains=False), 1000, 10).status is Status.NONE
    assert read(report(current=1.2, source="laptop", mains=True), 1000, 10).basis == "current"


# Rule 1: a full battery is no shortfall and proves nothing.
@given(st.integers(0, 40), st.lists(st.floats(0.95, 1.0), max_size=40))
def test_full_batteries_never_make_a_shortfall(sockets, socs):
    station = Station("S", "S", 0, 0, sockets, (tuple(range(1, sockets + 1)),))
    readings = [read(Report(f"B{i}", "S", 0, soc, 0.0), 0, 10) for i, soc in enumerate(socs)]
    assert line(station, readings).shortfall == 0
    assert line(station, readings).working == sockets


def test_a_full_battery_never_proves_a_socket():
    here = {"A": Place(4, "measured")}
    assert not proven(proof([4], runs("A", *["full"] * 9), here, 12), GOOD)
    assert proven(proof([4], runs("A", *["charging"] * 3), here, 12), GOOD)


def test_the_line_counts():
    seen = [Reading(f"B{i}", s, 0, 0.5) for i, s in enumerate(["charging"] * 9 + ["none"] * 5 + ["weak", "full"])]
    now = line(STATION, [Reading(r.battery, Status(r.status), 0, 0.5) for r in seen])
    assert (now.wanting, now.drawing, now.shortfall, now.working, now.full) == (15, 9, 3, 9, 1)


def test_silence_is_unknown_and_never_a_fault():
    states = ["charging"] * 9 + ["none"] * 5
    for silent, missing in ((0, 3), (1, 2), (3, 0), (20, 0)):
        rs = [Reading(f"B{i}", Status(s), 0, 0.5) for i, s in enumerate(states + ["silent"] * silent)]
        now = line(STATION, rs)
        assert (now.silent, now.shortfall, now.working) == (silent, missing, 12 - missing)


def test_proof_needs_three_reports_in_a_row():
    here = {"A": Place(4, "measured")}
    for statuses, ok in [
        (["charging"] * 2, False),
        (["charging", "charging", "none", "charging"], False),
        (["charging"] * 3 + ["none"], False),
        (["charging"] * 4 + ["none"] * 3 + ["charging"] * 2, False),  # a plug that flickers starts again
        (["none"] + ["charging"] * 3, True),
        (["charging"] * 3 + ["full"], True),
    ]:
        assert proven(proof([4], runs("A", *statuses), here, 12), GOOD) is ok, statuses
    same_report_twice = runs("A", "charging") * 5
    assert not proven(proof([4], same_report_twice, here, 12), GOOD)


def test_a_tapped_place_does_not_prove_and_every_affected_socket_is_needed():
    charging = runs("A", *["charging"] * 5)
    assert not proven(proof([4], charging, {"A": Place(4, "told")}, 12), GOOD)
    assert not proven(proof([4, 7], charging, {"A": Place(4, "measured")}, 12), GOOD)
    assert not proven(proof([], charging, {}, 12), GOOD)
    assert not proven(proof([4], charging, {"A": Place(4, "measured")}, 12), Line(12, 11, 14, 11, 0, 0))


def test_one_bad_report_hides_no_fault():
    drawn = [r for i in range(11) for r in runs(f"A{i}", *["charging"] * 3)]
    shelf = [r for i in range(4) for r in runs(f"W{i}", "none", "none", "none")]
    assert line(STATION, [*drawn, *shelf]).shortfall == 1
    for lie in (("none", "none", "charging"), ("none", "weak", "charging"), ("none", "charging")):
        assert line(STATION, [*drawn, *shelf[3:], *runs("W0", *lie)]).shortfall == 1, lie


def test_a_battery_that_left_and_the_next_one_in_its_socket_are_one_socket():
    """Socket 12 is dead. A driver takes the battery out of socket 11, and in the next minute a new one stands there."""
    rs = [r for i in range(10) for r in runs(f"A{i}", *["charging"] * 12)]
    rs += [
        *runs("LEFT", *["charging"] * 5),
        *runs("NEXT", *["none"] * 5, *["charging"] * 7),
        *runs("W", *["none"] * 12),
    ]
    for now in range(90, 331, 30):
        heard = [r for r in rs if r.ts <= now]
        last = {b: [r for r in heard if r.battery == b][-3:] for b in {r.battery for r in heard}}
        now_line = line(STATION, [r for x in last.values() for r in x])
        assert now_line.shortfall >= 1, now
        assert not proven(proof([12], heard, {}, 12), GOOD), now


def test_a_battery_that_stops_later_in_the_same_socket_takes_the_proof_back():
    here = {"A": Place(4, "measured"), "B": Place(4, "told")}
    readings = runs("A", *["charging"] * 3, "full")
    assert proven(proof([4], readings, here, 12), GOOD)
    assert not proven(proof([4], readings + runs("B", "charging", "none", start=600), here, 12), GOOD)


def test_proof_by_counting():
    twelve = [r for i in range(12) for r in runs(f"B{i}", *["charging"] * 3)]
    assert proven(proof(range(1, 13), twelve, {}, 12), GOOD)
    assert not proven(proof(range(1, 13), twelve[3:], {}, 12), GOOD)  # eleven cannot prove twelve
    assert proven(proof([5, 6], twelve, {}, 12), GOOD)  # ten others can hold only ten of the twelve
    assert not proven(proof([5, 6], twelve[3:], {}, 12), GOOD)
    # two batteries one after the other in the same socket are not two sockets
    late = [Reading("B0", Status.CHARGING, 1000 + 30.0 * i, 0.5) for i in range(3)]
    assert not proven(proof(range(1, 13), twelve[3:] + late, {}, 12), GOOD)
    # one that charged long ago, and is back on a charger for one report, in the socket of one that just left
    again = runs("B0", *["charging"] * 9, *["none"] * 9, "charging")
    others = [r for i in range(1, 12) for r in runs(f"B{i}", *["charging"] * (18 if i == 1 else 19))]
    assert not proven(proof([5], again + others, {}, 12), GOOD)
    back = {f"B{i}": Place(None, "together") for i in range(4)}
    assert proven(proof([5, 6, 7, 8], twelve[:12], back, 12), GOOD)
    assert not proven(proof([5, 6, 7, 8], twelve[:9], back, 12), GOOD)
