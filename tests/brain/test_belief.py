from dataclasses import replace
from random import Random

import numpy as np
import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from theek.brain.belief import (
    Reliability,
    affected,
    first_prior,
    fold,
    hear,
    hear_outcome,
    learn,
    learn_partner,
    see,
    start,
    top,
    transition,
    where_is,
)
from theek.brain.readings import proof, proven
from theek.types import Claim, Line, Reading, Station, Status, Step

ROWS = ((1, 2, 3, 4), (5, 6, 7, 8), (9, 10, 11, 12))
STATION = Station("S1", "One", 0, 0, 12, ROWS, "F1")
R = Reliability()
NORMAL, DARK = Line(12, 12, 12, 12, 0, 0), Line(12, 0, 12, 0, 0, 0)


def shown(ts=0.0, **count):
    """shown(charging=11, none=5): B00 to B10 charge, B11 to B15 do not. Two reports each: one is no change."""
    states = [k for k, n in count.items() for _ in range(n)]
    return [Reading(f"B{i:02}", Status(s), ts + t, 0.5) for t in (0, 30) for i, s in enumerate(states)]


def opened(fell, siblings=(), **count):
    rs = shown(**count)
    low = [r.battery for r in rs if r.status in (Status.NONE, Status.WEAK)]
    return see(start(STATION), rs, low[:fell], siblings)


def one_down():
    """One battery fell, and the partner says that it is in socket 4."""
    return hear(opened(1, charging=11, none=5), Claim("where", None, 4, "B11"), R)


def chance(belief, cause):
    return dict(top(belief, 10_000)).get(cause, 0.0)


# Rule 6: a belief is a distribution, and the order of arrival does not matter.
report = st.tuples(
    st.integers(0, 9),
    st.sampled_from([0, 30, 60, 90, 120, 150, 900, 7200]),
    st.sampled_from(["charging", "weak", "none", "full", "silent"]),
)
STEPS = [None, Step("RESET", ("main",)), Step("REPLUG", ("4",)), Step("MOVE", ("B9", "2")), Step("WAIT_POWER")]


@settings(max_examples=300, deadline=None)
@given(
    st.lists(report, min_size=1, max_size=25),
    st.randoms(),
    st.sampled_from(STEPS),
    st.sets(st.integers(0, 9)),
    st.sets(st.integers(0, 9)),
)
@example([(9, 120, "full"), (9, 0, "charging")], Random(0), Step("MOVE", ("B9", "2")), set(), {9})
def test_order_of_readings_does_not_matter(raw, random, step, fell, road):
    """road: batteries that were with a driver after the first 100 seconds and came back emptier."""
    fell = [f"B{i}" for i in fell]
    first = {(b, t): s for b, t, s in raw}
    readings = [
        Reading(f"B{b}", Status(s), t + 60, 0.2 if b in road and t > 100 else 0.5) for (b, t), s in first.items()
    ]
    begin = start(STATION)
    if step:
        begin = transition(see(begin, shown(charging=5, none=6)), step)
    together = see(begin, readings, fell)
    random.shuffle(readings)
    single = begin
    for r in readings:
        single = see(single, [r], fell)
    for b in (together, single):
        assert b.p.min() >= 0
        assert b.p.sum() == pytest.approx(1, abs=1e-9)
    np.testing.assert_allclose(together.p, single.p, rtol=1e-9, atol=1e-15)
    assert (together.places, together.down) == (single.places, single.down)


def test_the_same_report_again_adds_nothing():
    b = opened(1, charging=11, none=5)
    later = b
    for i in range(1, 40):
        later = see(later, shown(30.0 * i, charging=11, none=5))
    np.testing.assert_allclose(b.p, later.p)


def test_one_report_after_a_step_is_no_change():
    b = transition(one_down(), Step("REPLUG", ("4",)))
    one, two = (see(b, shown(60, charging=12, none=4)[: 16 * n]) for n in (1, 2))
    assert one.places["B11"].source == "told"
    assert two.places["B11"].source == "measured"


def test_a_report_from_before_the_step_is_no_result_of_it():
    b = transition(one_down(), Step("REPLUG", ("4",)))
    late = see(b, shown(0, charging=12, none=4))
    np.testing.assert_array_equal(late.p, b.p)
    assert late.places == b.places


def test_one_bad_report_is_no_state():
    b = opened(0, charging=12, none=4)
    for i, s in enumerate(["charging", "none", "charging", "charging"], 1):
        rs = shown(30.0 * i, charging=12, none=4)
        rs[0] = Reading("B00", Status(s), 30.0 * i, 0.5)
        b = see(b, rs)
    assert top(b, 1)[0][0] == "NONE"
    assert b.places == {}


def test_a_cause_keeps_its_name_after_the_repair():
    b = opened(12, [NORMAL, NORMAL], none=16)
    assert top(b, 1)[0][0] == "MAIN_TRIP"
    b = see(transition(b, Step("RESET", ("main",))), shown(60, charging=12, none=4))
    assert top(b, 1)[0][0] == "MAIN_TRIP"
    assert top(b, 1)[0][1] > 0.9
    assert b.chance("MAIN_TRIP") < 0.05 < 0.9 < b.chance("MAIN_TRIP", active=False)


def test_the_feeder_tells_a_power_cut_from_a_breaker():
    assert chance(opened(12, [DARK, DARK], none=16), "GRID_CUT") > 0.7
    assert chance(opened(12, [NORMAL, NORMAL], none=16), "GRID_CUT") < 0.05


def test_done_without_effect_keeps_both_stories():
    """He may not have pulled the plug at all: the cause gets less likely, not impossible."""
    before = one_down()
    after = see(transition(before, Step("REPLUG", ("4",))), shown(60, charging=11, none=5))
    ratio = chance(after, "PLUG_LOOSE:4") / chance(before, "PLUG_LOOSE:4")
    assert 0.2 < ratio < 0.7
    never = see(transition(before, Step("REPLUG", ("4",)), done=0.0), shown(60, charging=11, none=5))
    assert chance(never, "PLUG_LOOSE:4") == pytest.approx(chance(before, "PLUG_LOOSE:4"), rel=0.02)


def test_a_touch_and_a_current_measure_the_place():
    b = one_down()
    assert b.places["B11"].source == "told"
    assert b.down == {4}
    b = see(transition(b, Step("REPLUG", ("4",))), shown(60, charging=12, none=4))
    assert (b.places["B11"].socket, b.places["B11"].source) == (4, "measured")
    assert b.down == frozenset()
    assert affected(b) == [4]


def test_a_battery_that_never_stopped_drawing_measures_nothing():
    """He says he moved a charging battery to socket 4. It still charges, perhaps where it was before."""
    b = transition(one_down(), Step("MOVE", ("B03", "4")))
    readings = [r for i in range(1, 6) for r in shown(30.0 * i, charging=11, none=5)]
    b = see(b, readings)
    assert b.places["B03"].source == "told"
    assert not proven(proof([4], readings, b.places, 12), NORMAL)


def test_a_battery_that_fails_in_a_good_socket_is_the_fault():
    b = one_down()
    b = see(transition(b, Step("MOVE", ("B11", "9"))), shown(60, charging=11, none=5))
    draws = [Reading("B12", Status.CHARGING, t, 0.5) for t in (120, 150)]
    b = see(transition(b, Step("MOVE", ("B12", "4"))), shown(120, charging=11, none=1) + draws)
    assert top(b, 1)[0][0] == "BATTERY_LOCKED:B11"


def test_a_battery_that_was_only_said_to_be_moved_does_not_prove_the_socket_after_a_long_wait():
    """He said that B12 is in socket 4 now, and it drew nothing. After the ten minutes of COOL it draws somewhere."""
    b = see(transition(one_down(), Step("MOVE", ("B12", "4"))), shown(60, charging=11, none=5))
    draws = [replace(r, status=Status.CHARGING) if r.battery == "B12" else r for r in shown(900, charging=11, none=5)]
    for step, source in (("REPLUG", "measured"), ("COOL", "told")):
        assert see(transition(b, Step(step, ("4",))), draws).places["B12"].source == source
    # the battery that stopped was in a socket for sure
    b = see(transition(one_down(), Step("COOL", ("4",))), shown(900, charging=12, none=4))
    assert b.places["B11"].source == "measured"


def test_one_false_report_puts_no_battery_into_a_socket():
    """B15 waits on the shelf. Its first report is wrong and says that it draws."""
    rs = shown(charging=11, none=5) + shown(60, charging=11, none=5)
    lie = [replace(r, status=Status.CHARGING) if (r.battery, r.ts) == ("B15", 0) else r for r in rs]
    b, lied = (see(start(STATION), x, ["B11"]) for x in (rs, lie))
    assert (lied.places, lied.down) == (b.places, b.down)
    np.testing.assert_allclose(lied.p, b.p)


def test_a_battery_that_left_does_not_draw_beside_the_one_that_took_its_place():
    """Eleven sockets work. B00 left with a driver, B12 took its socket: that makes eleven, not twelve."""
    b = transition(one_down(), Step("VERIFY"))
    states = ["charging"] * 11 + ["none", "charging"] + ["none"] * 3
    rs = [Reading(f"B{i:02}", Status(x), 60 + 30.0 * t, 0.5) for t in range(26) for i, x in enumerate(states)]
    for until in (180, 840):  # soon after, and much later
        assert see(b, [r for r in rs if r.ts < 120 or (r.battery != "B00" and r.ts <= until)]).down == {4}, until


def test_the_socket_of_a_battery_that_got_full_is_free_for_the_next_one():
    b = see(transition(one_down(), Step("REPLUG", ("4",))), shown(60, charging=12, none=4))
    assert b.places["B11"].source == "measured"
    assert 4 not in where_is(fold(b), "B12")[0]
    b = see(b, [Reading("B11", Status.FULL, 9000, 0.96)])
    assert 4 in where_is(fold(b), "B12")[0]


def test_two_faults_are_named_together():
    b = opened(12, [NORMAL], none=16)
    rs = shown(60, charging=11, none=5)
    b = see(transition(b, Step("RESET", ("main",))), rs)
    b = hear(b, Claim("where", None, 7, "B11"), R)
    b = see(transition(b, Step("REPLUG", ("7",))), shown(120, charging=12, none=4))
    assert top(b, 1)[0][0] == "MAIN_TRIP+PLUG_LOOSE:7"


# Rule 4: when nothing we know fits, "something else" rises, and no known cause is sure.
def test_a_pattern_nobody_knows_is_called_unknown():
    prior = first_prior().counts["UNKNOWN"] / 105
    weak = opened(4, charging=8, weak=4, none=4)  # four weak chargers in different places
    assert weak.chance("UNKNOWN") > 0.5
    three = opened(3, charging=9, none=7)
    assert three.chance("UNKNOWN") > prior
    for battery, socket in (("B09", 1), ("B10", 6), ("B11", 11)):
        three = hear(three, Claim("where", None, socket, battery), R)
    assert top(three, 1)[0][0] == "UNKNOWN"
    on_off = one_down()  # charges and stops again although nobody touches anything
    for i in range(1, 9):
        n = 12 if (i // 2) % 2 else 11
        on_off = see(transition(on_off, Step("VERIFY")), shown(60.0 * i, charging=n, none=16 - n))
    assert on_off.chance("UNKNOWN") > 0.5
    for b in (weak, three, on_off):
        assert max(p for cause, p in top(b, 50) if cause != "UNKNOWN") < 0.8


def test_a_socket_that_survives_every_cure_is_not_surely_a_dead_charger():
    b = one_down()
    for i, name in enumerate(("REPLUG", "POWER_CYCLE", "COOL"), 1):
        b = see(transition(b, Step(name, ("4",))), shown(60.0 * i, charging=11, none=5))
    assert chance(b, "CHARGER_DEAD:4") < 0.8


def test_words_do_not_pile_up():
    b = opened(12, none=16)
    look = Step("LOOK_LIGHTS")
    once = hear(b, Claim("answer", "yes"), R, look)
    many = b
    for _ in range(30):
        many = hear(many, Claim("answer", "yes"), R, look)
    np.testing.assert_allclose(once.p, many.p)
    assert once.chance("GRID_CUT") < b.chance("GRID_CUT")
    assert hear(b, Claim("answer", "yes", confidence=0.0), R, look).chance("GRID_CUT") == pytest.approx(
        b.chance("GRID_CUT")
    )
    with pytest.raises(ValueError):
        hear(b, Claim("answer", "yes"), R)


def test_danger_is_taken_at_its_worst():
    b = start(STATION)
    smell = Step("SMELL_HEAT")
    assert hear(b, Claim("answer", "no"), R, smell).smell_clear
    assert not hear(b, Claim("answer", "no"), R, smell).hazard
    assert hear(b, Claim("answer", "yes"), R, smell).hazard
    unsure = hear(b, Claim("answer", "I do not know"), R, smell)
    assert (unsure.hazard, unsure.smell_clear) == (False, False)
    assert hear(b, Claim("hazard"), R).hazard
    assert hear(hear(b, Claim("hazard"), R), Claim("answer", "no"), R, smell).hazard


# Rule 2: words alone never prove anything.
claim = st.builds(
    Claim,
    st.sampled_from(["answer", "done", "cannot", "fixed", "where", "unknown"]),
    st.sampled_from(["yes", "no", "it works"]),
    st.sampled_from([4, 5, None]),
    st.sampled_from(["B11", "B12", "B00"]),
)
asked = st.sampled_from([
    Step("LOOK_LIGHTS"), Step("LOOK_LAMP", ("4",)), Step("REPLUG", ("4",)), Step("MOVE", ("B00", "4")),
    Step("RESET", ("main",)),
])  # fmt: skip


@settings(max_examples=40, deadline=None)
@given(st.lists(st.tuples(claim, asked, st.booleans()), max_size=20))
def test_no_words_prove_a_socket(said):
    b = one_down()
    for c, step, worked in said:
        b = hear(b, c, R, step)
        b = hear_outcome(transition(b, step), step, worked, R)
        assert not any(p.source == "measured" for p in b.places.values())
    # the batteries have reported all the time: eleven draw, B11 does not
    readings = [r for i in range(5) for r in shown(30.0 * i, charging=11, none=5)]
    assert not proven(proof([4], readings, b.places, 12), NORMAL)


def test_the_word_and_the_current_differ_only_in_the_channel():
    """A partner who is always right gives almost the same belief as the battery."""
    sure = Reliability(1e9, 1)
    for step in (Step("REPLUG", ("4",)), Step("MOVE", ("B11", "9"))):
        for worked in (True, False):
            b = transition(one_down(), step)
            said = hear_outcome(b, step, worked, sure)
            rs = shown(60, charging=11, none=5)
            now = Status.CHARGING if worked else Status.NONE
            rs = [replace(r, status=now) if r.battery == "B11" else r for r in rs]
            seen = see(b, rs)
            assert [c for c, _ in top(said, 3)] == [c for c, _ in top(seen, 3)]
            assert dict(top(said, 3)) == pytest.approx(dict(top(seen, 3)), abs=0.05)


def test_drivers_who_come_and_go_change_no_belief():
    """A battery gets full and another one takes its socket: that socket was good before. It says nothing about 4."""
    b = one_down()
    for action in ("REPLUG", "POWER_CYCLE"):
        b = see(transition(b, Step(action, ("4",))), shown(60, charging=11, none=5))
    later = b
    for i in range(4):  # B00 to B03 get full, B12 to B15 come from the shelf
        rs = shown(660 + 600 * i, charging=11, none=5)
        now = {f"B{j:02}": Status.FULL for j in range(i + 1)} | {f"B{12 + j}": Status.CHARGING for j in range(i + 1)}
        later = see(transition(later, Step("VERIFY")), [replace(r, status=now.get(r.battery, r.status)) for r in rs])
    assert dict(top(later, 5)) == pytest.approx(dict(top(b, 5)), abs=0.02)


# A case that was proven stays watched, and opens again when charging stops.
def repaired(then=()):
    """Socket 4 failed, the plug was pushed in, current flowed, the case was proven and closed."""
    b = see(transition(one_down(), Step("REPLUG", ("4",))), shown(60, charging=12, none=4))
    assert b.places["B11"].source == "measured"
    b = transition(b, Step("CLOSE"))
    for readings in then:
        b = see(b, readings)
    return b


def test_a_cure_that_did_not_last_speaks_against_the_simple_cause():
    closed = repaired()
    again = see(transition(closed, Step("REOPEN")), shown(600, charging=11, none=5), ["B11"])
    for deeper in ("CHARGER_HOT:4", "CHARGER_DEAD:4", "UNKNOWN"):
        before, after = (chance(b, deeper) / chance(b, "PLUG_LOOSE:4") for b in (closed, again))
        assert after > 1.1 * before, deeper
    # and yet it is the old case: a new one at the same socket would not suspect the plug that much
    assert chance(again, "PLUG_LOOSE:4") > 1.5 * chance(one_down(), "PLUG_LOOSE:4")
    assert again.down == {4}  # nobody has to be asked where it is
    assert np.isclose(again.p.sum(), 1)


def test_what_was_seen_between_closing_and_opening_again_counts_once():
    stops = [shown(300, charging=12, none=4), *(shown(570.0 + t, charging=11, none=5) for t in (0, 30))]
    seen, not_seen = (
        see(transition(b, Step("REOPEN")), shown(630, charging=11, none=5), ["B11"])
        for b in (repaired(stops), repaired())
    )
    np.testing.assert_allclose(seen.p, not_seen.p, rtol=1e-9)


def test_another_fault_after_a_proven_repair_gets_its_own_name():
    """Hours later the whole rack stops. That is not the plug again, and nothing unknown either."""
    later = [r for r in shown(9000, none=16)]
    b = see(transition(repaired(), Step("REOPEN")), later, [f"B{i:02}" for i in range(12)], [NORMAL, NORMAL])
    assert top(b, 1)[0][0] == "MAIN_TRIP"


def test_a_battery_that_was_on_the_road_is_new_here():
    """It charged, a driver took it, it came back empty and waits on the shelf. That is no fault."""
    b = see(transition(opened(1, charging=11, none=5), Step("VERIFY")), shown(60, charging=11, none=5))
    back = [Reading("B03", Status.NONE, 3000 + 30.0 * i, 0.2) for i in range(3)]
    instead = [Reading("B12", Status.CHARGING, 3000 + 30.0 * i, 0.5) for i in range(3)]
    assert "B03" not in see(b, [*back, *instead]).places
    fell = [Reading("B03", Status.NONE, 3000 + 30.0 * i, 0.6) for i in range(3)]
    assert "B03" in see(b, [*fell, *instead]).places


def test_the_socket_of_a_full_battery_is_free_for_the_next_one():
    full = [replace(r, status=Status.FULL, soc=0.96) if r.battery == "B11" else r for r in shown(900, charging=12)]
    b = transition(see(transition(repaired(), Step("VERIFY")), full), Step("VERIFY"))
    drew = [Reading("B12", Status.CHARGING, 960 + 30.0 * i, 0.5) for i in range(3)]
    b = transition(see(b, drew), Step("VERIFY"))
    stopped = see(b, [Reading("B12", Status.NONE, 1200 + 30.0 * i, 0.5) for i in range(3)], ["B12"])
    # the old fault is back in its old socket: likelier than a fault in any other
    assert max(chance(stopped, f"{k}:4") for k in ("PLUG_LOOSE", "CHARGER_STUCK")) > 0.5


def test_a_place_is_forgotten_when_nobody_heard_of_the_battery_for_hours():
    b = transition(repaired(), Step("REOPEN"))
    assert see(b, shown(600, charging=11, none=5), ["B11"]).places["B11"].socket == 4
    assert see(b, shown(9000, charging=11, none=5), ["B11"]).places["B11"].socket is None


def test_learning():
    p = learn(learn(first_prior(), "GRID_CUT"), "MAIN_TRIP+PLUG_LOOSE:4")
    assert (p.cases, p.pairs, p.counts["PLUG_LOOSE"], p.counts["GRID_CUT"]) == (102, 9, 18, 21)
    assert first_prior().counts["GRID_CUT"] == 20
    assert learn_partner(R, True).mean > R.mean > learn_partner(R, False).mean
