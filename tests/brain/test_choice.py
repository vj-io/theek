import random
from dataclasses import replace
from time import process_time

import pytest
from bench import CATALOGUE, ORDER, World, right, run, station

from theek.brain import choice
from theek.brain.belief import Reliability, affected, hear, see, start, suspects, top, transition
from theek.brain.choice import COSTS, choose, fixed
from theek.brain.readings import line, proof, proven
from theek.types import Claim, History, Line, Reading, Status, Step

ST = station()
R = Reliability()
NORMAL, DARK = Line(12, 12, 12, 12, 0, 0), Line(12, 0, 12, 0, 0, 0)
SMELL, MAIN = Step("SMELL_HEAT"), Step("RESET", ("main",))
AT = [f"{kind}:{s}" for kind in ("PLUG_LOOSE", "CHARGER_STUCK", "CHARGER_HOT", "CHARGER_DEAD") for s in range(1, 13)]
WIDE = ["GRID_CUT", "LOW_VOLTAGE", "MAIN_TRIP", "ROW_TRIP:1", "ROW_TRIP:2", "ROW_TRIP:3"]
SINGLE = [*WIDE, *AT, "BATTERY_LOCKED:B-0005", "SILENT"]


def shown(ts=0.0, temp=None, **count):
    states = [k for k, n in count.items() for _ in range(n)]
    return [Reading(f"B{i:02}", Status(s), ts + t, 0.5, temp_c=temp) for t in (0, 30) for i, s in enumerate(states)]


def case(siblings=(), clear=True, fell=None, temp=None, st=ST, **count):
    """An open case: the belief, the line, and a history in which SMELL_HEAT was answered if clear."""
    rs = shown(temp=temp, **count)
    low = [r.battery for r in rs if r.status in (Status.NONE, Status.WEAK)]
    b = see(start(st), rs, low[:fell], siblings)
    history = History()
    if clear:
        b = hear(b, Claim("answer", "no"), R, SMELL)
        history.steps.append(SMELL)
    return b, line(st, rs[len(rs) // 2 :]), history


def one_down(**more):
    b, ln, history = case(charging=11, none=5, fell=1, **more)
    history.steps.append(Step("WHERE", ("B11",)))
    return hear(b, Claim("where", None, 4, "B11"), R), ln, history


def touches(choice_):
    return [o.step for o in choice_.options if CATALOGUE[o.step.action]["touches"]]


# Rule 3: perfect readings, no errors, every right repair works.
def perfect(causes, seed=7, st=ST, arm="choice"):
    return run(World(st, causes, random.Random(seed), sure=True), arm)


@pytest.mark.parametrize("cause", SINGLE)
def test_every_single_cause_ends_on_top(cause):
    r = perfect([cause])
    assert right(r), r
    assert r.unsafe == 0


def test_a_false_alarm_ends_as_nothing_wrong():
    r = perfect([])
    assert (r.top, r.end) == ("NONE", "proven")


def compatible(a, b):
    """Two different causes, not two faults of one charger, not two states of the area (docs/spec/brain.md)."""
    (ka, _, ua), (kb, _, ub) = a.partition(":"), b.partition(":")
    same_charger = ka.startswith("CHARGER") and kb.startswith("CHARGER") and ua == ub
    return a != b and not same_charger and "SILENT" not in (a, b) and {ka, kb} != {"GRID_CUT", "LOW_VOLTAGE"}


def test_nine_of_ten_pairs_end_on_top():
    rng = random.Random(1)
    kinds = [*WIDE[:3], WIDE[3:], AT[:12], AT[12:24], AT[24:36], AT[36:], [f"BATTERY_LOCKED:B-{i:04}" for i in range(1, 13)]]  # fmt: skip
    pairs = []
    while len(pairs) < 40:  # every kind equally often, whatever the brain thinks is common
        a, b = (x if isinstance(x, str) else rng.choice(x) for x in rng.sample(kinds, 2))
        if compatible(a, b):
            pairs.append([a, b])
    results = [perfect(p, seed) for seed, p in enumerate(pairs)]
    wrong = [(r.truth, r.top) for r in results if not right(r)]
    assert len(wrong) <= 4, wrong


# Rule 5: a breaker goes up once.
def test_a_breaker_that_falls_again_is_left_alone():
    b, ln, history = case([NORMAL, NORMAL], none=16)
    assert choose(b, ln, history, CATALOGUE).step == MAIN
    history.steps.append(MAIN)
    held = see(transition(b, MAIN), shown(60, charging=12, none=4))
    fell = see(transition(held, Step("VERIFY")), shown(600, none=16))
    assert choose(fell, ln, history, CATALOGUE).step == Step("DISPATCH", ("breaker",))
    dear = {**COSTS, "visit_cost": 1e6, "effort": 0}  # a rule, not a price
    assert choose(fell, ln, history, CATALOGUE, dear).step == Step("DISPATCH", ("breaker",))
    # it never held at all: perhaps he did nothing, perhaps a short. Not a second time either
    never = see(transition(b, MAIN), shown(60, none=16))
    for belief in (fell, never):
        c = choose(belief, ln, history, CATALOGUE)
        assert c.step.action == "DISPATCH"
        assert MAIN not in [o.step for o in c.options]


def test_no_breaker_goes_up_twice_in_a_whole_case():
    """Resets that never hold, a partner who often does nothing."""
    for seed in range(4):
        world = World(ST, ["MAIN_TRIP"], random.Random(seed), error=0.3)
        world.do = lambda step: None
        resets = [x for x in run(world).steps if x.startswith("RESET")]
        assert resets
        assert len(resets) == len(set(resets))


# Rule 7, and the larger stations of the public numbers.
@pytest.mark.parametrize(("rows", "per_row", "batteries", "limit"), [(3, 4, 18, 0.050), (5, 8, 75, 1.0)])
def test_a_choice_is_fast(rows, per_row, batteries, limit):
    st = station(rows, per_row)
    n = st.sockets
    for count in ({"charging": n - 1, "none": batteries - n + 1}, {"none": batteries}):
        b, ln, history = case(st=st, fell=n if "charging" not in count else 1, **count)
        times = []
        for _ in range(9):  # processor time, the best of nine: other programs run on this machine
            t = process_time()
            choose(b, ln, history, CATALOGUE)
            times.append(process_time() - t)
        assert min(times) < limit


# Rules above the arithmetic.
def test_danger_is_asked_before_the_first_touch():
    b, ln, history = one_down(clear=False)
    c = choose(b, ln, history, CATALOGUE)
    assert c.step == SMELL
    unsure = hear(b, Claim("answer", "I do not know"), R, SMELL)
    history.steps.append(SMELL)
    c = choose(unsure, ln, history, CATALOGUE)
    assert touches(c) == []
    assert c.step.action != "SMELL_HEAT"


def test_danger_stops_everything():
    b, ln, history = one_down()
    c = choose(hear(b, Claim("hazard"), R), ln, history, CATALOGUE)
    assert [str(o.step) for o in c.options] == ["HUMAN"]


def test_nothing_is_touched_near_a_hot_battery():
    assert touches(choose(*one_down(temp=30), CATALOGUE))
    c = choose(*one_down(temp=60), CATALOGUE)
    assert {x.action for x in touches(c)} <= {"RESET"}  # the catalogue does not forbid the breaker


def test_nothing_is_repaired_while_the_area_is_dark():
    c = choose(*case([DARK, DARK], none=16), CATALOGUE)
    assert c.step == Step("WAIT_POWER")
    assert touches(c) == []


def test_a_refused_step_is_not_offered_again():
    b, ln, history = one_down()
    while (step := choose(b, ln, history, CATALOGUE).step).action != "DISPATCH":
        assert step not in history.refused
        history.refused.append(step)
    assert len(history.refused) > 3


def test_something_unknown_sends_a_technician():
    b, ln, history = case(fell=4, charging=8, weak=4, none=4)
    assert b.chance("UNKNOWN") > 0.5
    assert choose(b, ln, history, CATALOGUE).step == Step("DISPATCH", ("unknown",))


def test_current_beats_the_word_at_equal_price(monkeypatch):
    look, move = Step("LOOK_LIGHTS"), Step("MOVE", ("B12", "4"))
    for price in ({look: 9.0, move: 9.0}, {move: 9.0, look: 9.0}):
        monkeypatch.setattr(choice._Choice, "prices", lambda self, price=price: price)
        monkeypatch.setattr(choice._Choice, "first", None, raising=False)
        assert choose(*one_down(), CATALOGUE).step == move


def test_every_option_has_a_price_and_one_is_chosen():
    c = choose(*one_down(), CATALOGUE)
    assert [o.step for o in c.options if o.chosen] == [c.step]
    assert len(c.options) > 10
    assert [o.cost_min for o in c.options] == sorted(o.cost_min for o in c.options)
    assert c.why_en and c.why_hi


def test_a_technician_is_sent_when_the_cheap_repairs_failed():
    """The dead charger: he is sent while the partner can still try things, and nothing waits for him."""
    r = perfect(["CHARGER_DEAD:7"])
    assert r.visits == 1
    assert r.minutes < 90 + 45


def test_a_battery_that_left_is_not_asked_for():
    b, ln, history = one_down()
    assert [x for x in choose(b, ln, history, CATALOGUE).options if x.step.args[:1] == ("B12",)]
    b = see(b, [r for r in shown(1200, charging=11, none=5) if r.battery != "B12"])
    assert not [x for x in choose(b, ln, history, CATALOGUE).options if x.step.args[:1] == ("B12",)]


def test_a_question_that_tells_nothing_is_not_asked():
    """No case may turn into an interview."""
    for causes in (["CHARGER_DEAD:7"], ["PLUG_LOOSE:4", "CHARGER_DEAD:9"], ["GRID_CUT"], ["BATTERY_LOCKED:B-0005"]):
        asked = [x for x in perfect(causes).steps if CATALOGUE[x.split(":")[0]]["who"] == "partner"]
        assert len(asked) <= 14, asked


def test_a_battery_under_suspicion_keeps_the_case_open():
    """Another battery proves the socket. The one that stopped may still be the fault, and would stop the next one."""
    b, _, _ = one_down()
    b = transition(b, Step("MOVE", ("B12", "4")))
    readings = [
        Reading(r.battery, Status.CHARGING if r.battery == "B12" else r.status, r.ts, 0.5)
        for i in range(1, 6)
        for r in shown(60 + 30.0 * i, charging=11, none=5)
    ]
    b = see(b, readings)
    proofs = proof(affected(b), readings, b.places, 12)
    assert suspects(b) == ["B11"]
    assert proven(proofs, NORMAL)
    assert not proven(proofs, NORMAL, suspects(b))


def test_a_battery_without_a_place_keeps_the_case_open():
    """Socket 4 is proven, two more batteries stopped somewhere. Two silent ones hide that from the line."""
    b, _, _ = case([NORMAL], charging=9, none=7, fell=3)
    b = transition(hear(b, Claim("where", None, 4, "B11"), R), Step("REPLUG", ("4",)))
    states = ["charging"] * 9 + ["none"] * 2 + ["charging"] + ["none"] * 2 + ["silent"] * 2
    rs = [Reading(f"B{i:02}", Status(x), 60 + 30.0 * t, 0.5) for t in range(1, 6) for i, x in enumerate(states)]
    b = see(b, rs)
    now = line(ST, rs[-16:])
    assert proven(proof([4], rs, b.places, 12), now, suspects(b))  # so the named socket alone would close it
    assert not proven(proof(affected(b), rs, b.places, 12), now, suspects(b))


def stopped_then(what, twelfth="charging"):
    """B11 stopped, nobody knows where. Then it is seen as `what`, and B12 may charge in its place."""
    b, _, history = case([NORMAL], charging=11, none=5, fell=1)
    b = transition(b, Step("VERIFY"))
    states = ["charging"] * 11 + [what, twelfth] + ["none"] * 3
    for t in range(1, 31):  # a quarter of an hour
        rs = [Reading(f"B{i:02}", Status(x), 60 + 30.0 * t, 0.5) for i, x in enumerate(states) if x != "left"]
        b = see(b, rs)
    since = [replace(r, ts=r.ts - 30.0 * i) for i in range(5) for r in rs]
    return b, line(ST, rs), history, proof(affected(b), since, b.places, 12)


def test_when_every_socket_draws_the_battery_that_stopped_is_tested_and_no_socket():
    b, ln, history, proofs = stopped_then("none")
    assert proven(proofs, ln)
    assert suspects(b) == ["B11"]  # it is on the shelf now, and nobody knows if it can charge
    assert top(b, 1)[0][0] == "BATTERY_LOCKED:B11"
    assert choose(b, ln, history, CATALOGUE).step.args[0] == "B11"


def test_a_battery_that_left_or_went_silent_does_not_keep_the_case_open():
    for what in ("left", "silent"):
        b, ln, history, proofs = stopped_then(what)
        assert proven(proofs, ln, suspects(b)), what
    # but not while a socket is still without current: that one was never shown to work
    for what in ("left", "silent"):
        b, ln, history, proofs = stopped_then(what, twelfth="none")
        assert not proven(proofs, ln, suspects(b)), what
        assert "B11" not in [
            x.step.args[0] for x in choose(b, ln, history, CATALOGUE).options if x.step.action == "MOVE"
        ]


def watch(b, minutes, polls=1, **count):
    """The service looks again after VERIFY, once or many times, until this many minutes have passed."""
    start_ = max(r.ts for r in b.latest.values())
    for i in range(1, polls + 1):
        b = see(transition(b, Step("VERIFY")), shown(start_ + 60 * minutes * i / polls - 30, **count))
    return b


def test_a_socket_that_came_back_by_itself_is_shown_with_a_battery():
    """B11 draws again, but only his word says that it is in socket 4. Waiting would never prove that socket."""
    b, _, history = one_down()
    b = watch(b, 9, charging=12, none=4)
    now = line(ST, shown(630, charging=12, none=4))
    assert not proven(proof(affected(b), shown(600, charging=12), b.places, 12), now, suspects(b))
    assert choose(b, now, history, CATALOGUE).step == Step("VERIFY")
    step = choose(watch(b, 1, charging=12, none=4), now, history, CATALOGUE).step
    assert (step.action, step.args[1]) == ("MOVE", "4")


def test_a_battery_that_draws_is_moved_to_a_socket_once_and_not_again():
    """It draws before and after, so it cannot show where it stands. Asking for the next one only tires the partner."""
    b, _, history = one_down()
    b = watch(b, 10, charging=12)
    now = line(ST, shown(630, charging=12))
    step = choose(b, now, history, CATALOGUE).step
    assert (step.action, step.args[1]) == ("MOVE", "4")
    history.steps.append(step)
    b = watch(see(transition(b, step), shown(700, charging=12)), 10, charging=12)
    assert choose(b, now, history, CATALOGUE).step == Step("VERIFY")
    b = watch(b, 1, charging=12, none=1)  # a battery that waits can show it
    assert choose(b, now, history, CATALOGUE).step == Step("MOVE", ("B12", "4"))


@pytest.mark.parametrize("polls", [1, 3, 29])
def test_an_idle_socket_that_no_cause_explains_does_not_wait_for_ever(polls):
    """The clock of the reports counts, not how often the service asks us."""
    b, _, history = one_down()
    b = see(transition(b, Step("REPLUG", ("4",))), shown(60, charging=12, none=4))
    ln = line(ST, shown(60, charging=12, none=4))
    idle = replace(ln, drawing=11)
    b = watch(b, 28, polls, charging=12, none=4)
    history.steps += [Step("VERIFY")] * polls
    assert choose(b, idle, history, CATALOGUE).step == Step("VERIFY")
    b = watch(b, 2, charging=12, none=4)
    assert choose(b, ln, history, CATALOGUE).step == Step("VERIFY")
    assert choose(b, idle, history, CATALOGUE).step == Step("DISPATCH", ("unknown",))
    history.steps += [Step("DISPATCH", ("unknown",))] * 2
    assert choose(b, idle, history, CATALOGUE).step == Step("HUMAN")


# A case that was proven and opens again.
def reopened(step, said, **count):
    """This step repaired it, it was proven, and an hour later the same batteries stop again.

    said: the service told the brain so with CLOSE and REOPEN. If not, the brain still has to cope.
    """
    b, ln, history = one_down() if step.args == ("4",) else case([NORMAL, NORMAL], none=16)
    history.steps.append(step)
    b = see(transition(b, step), shown(60, charging=12, none=4))
    if said:
        history.steps += [Step("CLOSE"), Step("REOPEN")]
        b = transition(transition(b, Step("CLOSE")), Step("REOPEN"))
    rs = [r for t in (0, 30, 60) for r in shown(3000 + t, **count)]
    fell = [r.battery for r in rs[:12] if r.status is Status.NONE]
    return see(b, rs, fell, [NORMAL, NORMAL]), line(ST, rs[-16:]), history


@pytest.mark.parametrize("said", [True, False])
def test_a_breaker_that_falls_hours_after_a_proven_reset_is_left_alone(said):
    c = choose(*reopened(MAIN, said, none=16), CATALOGUE)
    assert c.step == Step("DISPATCH", ("breaker",))
    assert MAIN not in [o.step for o in c.options]


@pytest.mark.parametrize("said", [True, False])
def test_a_reopened_case_goes_on_where_it_stopped(said):
    """What was tried is not forgotten: each cure is tried as often as the catalogue allows, then he is sent."""
    b, ln, history = reopened(Step("REPLUG", ("4",)), said, charging=11, none=5)
    while (step := choose(b, ln, history, CATALOGUE).step).action != "DISPATCH":
        assert step.action != "VERIFY"
        history.steps.append(step)
        assert history.steps.count(step) <= CATALOGUE[step.action]["max_times"]
        b = see(transition(b, step), shown(3060 + 60.0 * len(history.steps), charging=11, none=5))
        assert len(history.steps) < 20


def test_a_reopened_case_asks_about_smoke_again():
    """His "no" is hours old. The service keeps only the resets of the steps before the case was proven."""
    b, ln, _ = reopened(Step("REPLUG", ("4",)), True, charging=11, none=5)
    assert not b.smell_clear
    assert choose(b, ln, History(), CATALOGUE).step == Step("SMELL_HEAT")


# Other layouts.
def test_a_table_with_four_sockets_and_no_feeder():
    st = station(1, 4)
    for cause in ("MAIN_TRIP", "PLUG_LOOSE:2", "CHARGER_STUCK:4", "GRID_CUT"):
        r = perfect([cause], st=st)
        assert right(r) or cause == "GRID_CUT", r  # without neighbours a cut looks much like the main breaker
        assert "NEIGHBOURS" not in r.steps
        assert not [x for x in r.steps if x.startswith("RESET") and x != "RESET:main"]


def test_a_station_with_forty_sockets():
    st = station(5, 8)
    for causes in (["ROW_TRIP:4"], ["CHARGER_STUCK:33"], ["MAIN_TRIP", "PLUG_LOOSE:17"]):
        r = perfect(causes, st=st)
        assert right(r), r


# The order written by hand.
def test_the_fixed_order_is_followed():
    r = perfect(["CHARGER_DEAD:4"], arm="current")  # nothing the partner can do helps, so the whole list is used
    names = [x.partition(":")[0] for x in r.steps if not x.startswith("WHERE")]
    assert names == [x.partition(":")[0] for x in ORDER if not x.startswith("RESET")]
    assert "WHERE:B-0004" in r.steps


def test_the_fixed_order_resets_what_is_down_and_waits_for_power():
    assert fixed(*case([NORMAL, NORMAL], none=16), ORDER) == Step("NEIGHBOURS")
    for siblings, wanted in (([NORMAL, NORMAL], MAIN), ([DARK, DARK], Step("WAIT_POWER"))):
        b, ln, history = case(siblings, none=16)
        history.steps += [Step("NEIGHBOURS"), Step("LOOK_LIGHTS")]
        assert fixed(b, ln, history, ORDER) == wanted
