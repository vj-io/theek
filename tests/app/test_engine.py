import random

import pytest
from feeder import T0, Shop, honest

from theek import engine as engine_module
from theek.texts import Refused
from theek.types import Choice, Claim, Option, Report, Station, Status, Step

YES, NO, DONE, FIXED = Claim("answer", "yes"), Claim("answer", "no"), Claim("done"), Claim("fixed")


def broken_socket():
    """A table with a dead socket 2: the case is open and the smell question has been asked."""
    shop = Shop().run(4)
    shop.dead.add(("T1", 2))
    shop.run(3)
    return shop


def script(monkeypatch, *steps):
    """The brain wants exactly these steps, one after the other; the last one for ever."""
    left = [Step(s.split(":")[0], tuple(s.split(":")[1:])) for s in steps]

    def choose(belief, line, history, catalogue):
        step = left.pop(0) if len(left) > 1 else left[0]
        return Choice(step, (Option(step, 1.0),), "scripted", "scripted")

    monkeypatch.setattr(engine_module, "choose", choose)


# Opening -------------------------------------------------------------------------------------------------------


def test_a_healthy_station_has_no_case():
    assert Shop().run(60).case is None


def test_way_a_opens_at_the_third_report_and_not_before():
    shop = Shop().run(4)
    shop.dead.add(("T1", 2))
    assert shop.run(2).case is None
    assert shop.run(1).case.opened_by == "batteries"


def test_way_b_opens_after_ten_idle_minutes():
    shop = Shop()
    shop.dead.add(("T1", 2))  # never charged, so nothing "stopped"
    shop.run(20)
    assert shop.case is None
    shop.run(1)
    assert shop.case is not None


def test_each_idle_socket_needs_its_own_ten_minutes():
    """Seen beside the real world: one loose plug was counted as three, because batteries come and wait a minute."""
    shop = Shop()
    shop.dead.add(("T1", 2))
    shop.run(25)
    assert shop.case.idle == 1
    shop.extra["B-0004"] = {"station": None}  # a driver takes it, and the one he brings waits for its socket
    shop.shelf["B-0099"], shop.soc["B-0099"] = "T1", 0.4
    shop.run(20)
    assert shop.site.line.shortfall == 2 and shop.case.idle == 1
    shop.run(1)
    assert shop.case.idle == 2


def test_way_b_waits_fifteen_minutes_in_a_large_station():
    rows = tuple(tuple(range(n, n + 8)) for n in range(1, 41, 8))
    shop = Shop(stations=[Station("L1", "Large", 28.6, 77.2, 40, rows, None)])
    shop.dead.add(("L1", 2))
    shop.run(30)
    assert shop.case is None
    shop.run(1)
    assert shop.case is not None


def test_a_battery_that_leaves_or_is_full_is_no_fault():
    shop = Shop().run(4)
    shop.extra["B-0002"] = {"station": None, "current_a": 0.0}
    shop.extra["B-0003"] = {"soc": 0.97, "current_a": 0.0}
    assert shop.run(30).case is None


# Late, missing and impossible reports ----------------------------------------------------------------------------


def test_late_reports_are_dropped_and_counted():
    shop = Shop().run(4)
    old = Report("B-0001", "T1", T0 + 30, 0.4, 0.0)
    assert shop.engine.take([old]) == 0
    assert shop.engine.dropped["late"] == 1


def test_one_report_from_the_future_is_dropped_but_a_new_time_is_believed_in_the_end():
    shop = Shop().run(4)
    assert shop.engine.take([Report("B-0001", "T1", shop.t + 7200, 0.4, 10.0)]) == 0
    assert shop.engine.clock == shop.t + 60  # as far as one battery can move it
    shop.t += 7200
    shop.run(4)
    assert shop.engine.clock == shop.t


def test_when_reports_stop_nothing_is_decided():
    shop = broken_socket()
    before = (shop.case.state, shop.step.id, len(shop.case.trace))
    for _ in range(5000):
        shop.engine.tick()
    assert (shop.case.state, shop.step.id, len(shop.case.trace)) == before


def test_silent_batteries_are_unknown_not_broken():
    shop = Shop("city").run(4)
    quiet = shop.engine.sites["S05"]
    shop.place = {k: b for k, b in shop.place.items() if k[0] != "S05"}
    shop.run(30)
    assert quiet.line.silent == 12
    assert quiet.case is None


def test_an_outage_of_the_feed_does_not_count_as_idle_time():
    shop = Shop().run(4)
    shop.dead.add(("T1", 2))
    shop.extra["B-0002"] = {"station": None}
    shop.shelf["B-0099"] = "T1"
    shop.soc["B-0099"] = 0.2
    shop.run(2)
    shop.t += 1800
    assert shop.run(1).case is None


# His word against the current ----------------------------------------------------------------------------------


def test_theek_hai_without_current_keeps_the_case_open_and_with_current_closes_it():
    shop = broken_socket()
    for _ in range(40):
        shop.say(FIXED)
        shop.run(1)
        assert shop.case.state not in ("watching", "closed")
    shop.dead.clear()
    shop.run(3)
    assert shop.case.state == "watching"


def test_moving_a_charging_battery_in_words_only_proves_nothing(monkeypatch):
    script(monkeypatch, "SMELL_HEAT", "WHERE:B-0002", "MOVE:B-0001:2", "VERIFY")
    shop = broken_socket()
    shop.say(NO)
    shop.say(Claim("where", socket=2, battery="B-0002"))
    # Three batteries want, three draw: only the place of B-0001 is his word.
    shop.extra["B-0002"] = {"station": None}
    assert shop.step.step == Step("MOVE", ("B-0001", "2"))
    shop.say(FIXED)
    shop.run(10)
    assert shop.case.state != "watching"
    assert [p.ok for p in shop.case.proof] == [False]
    assert not shop.case.history.failed and not shop.site.judged  # and it says nothing against him either


def test_a_battery_that_has_proven_one_socket_does_not_prove_the_next_by_his_word(monkeypatch):
    script(monkeypatch, "SMELL_HEAT", "WHERE:B-0002", "WHERE:B-0003", "REPLUG:2", "MOVE:B-0002:3", "VERIFY")
    shop = Shop().run(4)
    shop.dead |= {("T1", 2), ("T1", 3)}
    shop.run(3)
    shop.say(NO)
    shop.say(Claim("where", socket=2))
    shop.say(Claim("where", socket=3))
    shop.dead.remove(("T1", 2))
    shop.say(DONE)
    shop.run(3)
    assert shop.case.belief.places["B-0002"].source == "measured" and shop.step.step == Step("MOVE", ("B-0002", "3"))
    shop.say(DONE)  # it still sits in socket 2 and charges there
    shop.run(5)
    assert {p.socket: p.ok for p in shop.case.proof} == {2: False, 3: False}


def test_current_that_returns_before_he_presses_done_counts_as_done(monkeypatch):
    script(monkeypatch, "SMELL_HEAT", "REPLUG:2", "VERIFY")
    shop = broken_socket()
    shop.say(NO)
    shop.dead.clear()
    shop.run(6)
    assert shop.case.state == "watching"
    assert shop.engine.mix == {"PLUG_LOOSE": 1}


def test_a_step_without_current_in_three_reports_has_failed(monkeypatch):
    script(monkeypatch, "SMELL_HEAT", "REPLUG:2", "POWER_CYCLE:2")
    shop = broken_socket()
    shop.say(NO)
    shop.say(DONE)
    shop.run(2)
    assert shop.case.history.failed == []
    shop.run(1)
    assert shop.case.history.failed == [Step("REPLUG", ("2",))]


def test_a_partner_report_closes_by_current_only():
    shop = Shop().run(4)
    shop.engine.report("T1")
    shop.engine.tick()
    assert shop.case.state != "watching"
    shop.run(2)
    assert shop.case.state != "watching"
    shop.run(1)
    assert shop.case.state == "watching"


# Two people, no people -------------------------------------------------------------------------------------------


def test_the_second_answer_to_one_step_is_refused():
    shop = broken_socket()
    first = shop.step.id
    shop.say(NO, step=first)
    n = len(shop.case.trace)
    with pytest.raises(Refused) as e:
        shop.say(NO, step=first)
    assert e.value.status == 409
    assert len(shop.case.trace) == n


@pytest.mark.parametrize("claim", [DONE, Claim("cannot"), FIXED])
def test_done_cannot_and_fixed_are_taken_at_any_time_but_act_only_on_their_own_step(claim):
    shop = broken_socket()
    first = shop.step.id
    shop.say(NO)
    now = shop.step
    shop.say(claim, step=first)  # his button is older than the step
    assert shop.step is now and now.done is None
    shop.engine.clock += 60  # within a minute the same word is written down once
    shop.say(claim, step=None)
    assert shop.step is now and now.done is None and now.step not in shop.case.history.refused
    said = [r["claim"]["kind"] for r in shop.case.trace if r["kind"] == "heard"]
    assert said == ["answer", claim.kind, claim.kind]
    healthy = Shop().run(4)
    assert healthy.say(claim) == ("all_well" if claim == FIXED else "noted") and healthy.case is None


def test_fixed_at_the_safety_question_is_heard_answered_by_the_batteries_and_changes_nothing(monkeypatch):
    """The moment of the demo: he presses "theek hai" while the question about smoke is open."""
    script(monkeypatch, "SMELL_HEAT")
    shop = broken_socket()
    question, asked = shop.step, shop.step.asked
    shop.run(1)
    assert shop.say(FIXED) == "no_current"
    row = shop.case.trace[-1]
    assert (row["kind"], row["claim"]["kind"], row["claim"]["value"]) == ("heard", "fixed", None)
    assert shop.step is question and question.asked == asked and not shop.case.smell_clear
    shop.run(3)
    row = shop.case.trace[-1]
    assert row["kind"] == "measured" and "no current" in row["text_en"]  # his word was compared
    assert shop.site.judged == 1 and shop.site.right == 0 and shop.step is question


def test_fixed_while_a_danger_is_asked_back_is_written_down_and_buys_no_time():
    shop = broken_socket()
    shop.say(SMOKE, heard="smoke")
    question = shop.run(3).step
    assert shop.say(FIXED) == "no_current" and shop.step is question
    assert shop.case.trace[-1]["claim"]["kind"] == "fixed"
    assert shop.run(1).case.state == "hazard"


def test_a_step_has_a_new_id_each_time_it_is_asked(monkeypatch):
    script(monkeypatch, "SMELL_HEAT", "RESET:main")
    shop = broken_socket()
    first = shop.step.id
    shop.run(11)
    assert shop.step.again and shop.step.id != first
    with pytest.raises(Refused):
        shop.say(NO, step=first)
    assert shop.say(YES, step=first) == "danger"  # but an old yes to this question is still a danger


def test_a_step_restarts_the_proof_only_where_it_touched(monkeypatch):
    script(monkeypatch, "SMELL_HEAT", "WHERE:B-0002", "WHERE:B-0003", "REPLUG:2", "REPLUG:3")
    shop = broken_socket()
    shop.dead.add(("T1", 3))
    shop.run(3)
    shop.say(NO)
    shop.say(Claim("where", socket=2))
    shop.say(Claim("where", socket=3))
    shop.dead.discard(("T1", 2))
    shop.say(DONE)
    shop.run(4)
    assert shop.step.step == Step("REPLUG", ("3",))
    assert [(p.socket, p.ok) for p in shop.case.proof] == [(2, True), (3, False)]
    shop.dead.clear()
    shop.say(DONE)
    shop.run(2)
    assert [(p.socket, p.ok) for p in shop.case.proof] == [(2, True), (3, False)]
    assert shop.case.state != "watching" and shop.run(1).case.state == "watching"


SMOKE = Claim("hazard", "smoke")


def heard(monkeypatch, *steps):
    """The steps are done up to the last one; then he is heard to speak of smoke."""
    script(monkeypatch, "SMELL_HEAT", *steps)
    shop = broken_socket()
    shop.say(NO)
    before = shop.step
    assert shop.say(SMOKE, heard="smoke") == "alarm"
    assert shop.step.step == Step("SMELL_HEAT") and shop.step.heard == "smoke"
    return shop, before


def test_a_tapped_no_to_a_danger_that_was_heard_gives_the_same_step_back(monkeypatch):
    shop, before = heard(monkeypatch, "RESET:main")
    assert not shop.case.smell_clear
    shop.run(3)
    assert shop.say(NO) == "noted"
    assert shop.step is before and shop.case.smell_clear and shop.case.asked["RESET:main"] == 1
    shop.dead.clear()
    shop.say(DONE)
    shop.run(3)
    assert shop.case.state == "watching"


@pytest.mark.parametrize("then", ["tapped yes", "two minutes"])
def test_a_danger_that_was_heard_becomes_one(monkeypatch, then):
    shop, _ = heard(monkeypatch, "RESET:main")
    if then == "tapped yes":
        shop.say(SMOKE)
    else:
        question = shop.run(3).step
        assert shop.say(SMOKE, heard="smoke!") == "alarm"  # heard again is still only heard, and buys no time
        assert shop.case.state == "working" and shop.step is question
        shop.run(1)
    assert shop.case.state == "hazard" and shop.step is None


def test_a_danger_that_was_heard_waits_for_a_tap_in_every_state(monkeypatch):
    shop = repaired()
    shop.say(SMOKE, heard="smoke")
    shop.dead.add(("T1", 2))
    shop.run(3)
    assert shop.case.state == "working" and shop.step.heard  # the fault is seen, but the question stays
    shop.say(NO)
    shop.run(1)
    assert not shop.step.heard
    healthy = Shop().run(4)
    healthy.say(SMOKE, heard="smoke")
    assert healthy.case.opened_by == "partner" and healthy.step.heard
    early = Shop()  # no battery has reported, so there is no station time to wait for
    assert early.say(SMOKE, heard="smoke") == "danger"


@pytest.mark.parametrize("claim", [NO, YES, Claim("cannot"), DONE, FIXED])
def test_speech_never_clears_the_safety_question(monkeypatch, claim):
    script(monkeypatch, "SMELL_HEAT", "VERIFY")
    shop = broken_socket()
    shop.run(9)
    asked = shop.step
    assert asked.step == Step("SMELL_HEAT")
    if claim == YES:
        assert shop.say(claim, heard="yes") == "alarm"
        return
    assert shop.say(claim, heard="...") == ("no_current" if claim == FIXED else "tap")
    shop.run(9)
    assert shop.step is asked and not asked.again and not shop.case.smell_clear  # but he reacted, so he has time
    assert shop.say(NO) == "noted" and shop.case.smell_clear


def test_what_stops_during_a_danger_stop_is_not_forgotten():
    shop = repaired()
    shop.say(SMOKE)
    shop.dead.add(("T1", 3))
    shop.run(3)
    del shop.place["T1", 3]  # and then its radio is silent
    shop.run(5)
    shop.engine.control(shop.case.id, "lift_hazard")
    shop.run(10)
    assert shop.site.line.silent == 1 and shop.site.line.shortfall == 0
    assert shop.case.state not in ("watching", "closed")


def test_what_was_proven_before_a_danger_proves_nothing_after_it():
    shop = repaired()
    shop.say(SMOKE)
    shop.engine.control(shop.case.id, "lift_hazard")
    assert shop.run(1).case.state == "verifying"
    assert shop.run(3).case.state == "watching"


def test_sockets_that_nobody_may_touch_do_not_count_as_idle():
    shop = broken_socket()
    shop.say(SMOKE)
    shop.extra["B-0003"] = {"station": None}
    shop.shelf["B-0099"], shop.soc["B-0099"] = "T1", 0.4
    shop.run(60)
    shop.engine.control(shop.case.id, "lift_hazard")
    shop.run(1)
    assert shop.site.line.shortfall == 2 and shop.case.idle == 0


def test_a_spoken_battery_number_must_be_the_one_that_was_asked_for(monkeypatch):
    script(monkeypatch, "SMELL_HEAT", "WHERE:B-0002", "VERIFY")
    shop = broken_socket()
    shop.say(NO)
    assert shop.say(Claim("where", socket=2, battery="03"), heard="...") == "repeat"
    shop.shelf["B-0102"], shop.soc["B-0102"] = "T1", 0.97
    shop.run(1)
    assert shop.say(Claim("where", socket=2, battery="02"), heard="...") == "repeat"  # two of them end in 02
    shop.shelf["B-0102"] = None
    shop.run(1)
    assert shop.say(Claim("where", socket=2, battery="02"), heard="...") == "noted"
    assert shop.case.belief.places["B-0002"].socket == 2


def test_a_late_yes_to_the_smell_question_still_stops_everything(monkeypatch):
    script(monkeypatch, "SMELL_HEAT", "VERIFY")
    shop = broken_socket()
    first = shop.step.id
    shop.say(NO, step=first)
    assert shop.say(YES, step=first) == "danger"
    assert shop.case.state == "hazard"


def test_no_reaction_asks_once_more_and_then_calls_a_person():
    shop = broken_socket()
    shop.run(10)
    assert shop.step.again and shop.case.state == "working"
    shop.run(10)
    assert shop.case.state == "human" and shop.case.step is None


def test_a_charger_may_cool_for_ten_minutes_before_he_says_anything(monkeypatch):
    script(monkeypatch, "SMELL_HEAT", "COOL:2")
    shop = broken_socket()
    shop.say(NO)
    shop.run(1)
    first = shop.step
    assert first.step == Step("COOL", ("2",))
    shop.run(28)
    assert shop.step is first and not first.again
    shop.run(1)
    assert first.again  # five minutes later he is asked once more


# Watching, reopening, closing --------------------------------------------------------------------------------------


def repaired():
    shop = broken_socket()
    shop.dead.clear()
    shop.run(3)
    assert shop.case.state == "watching"
    return shop


def test_it_reopens_by_itself():
    shop = repaired()
    same = shop.case
    shop.dead.add(("T1", 2))
    shop.run(3)
    assert shop.case is same and shop.case.state == "working"


def test_it_closes_after_48_hours_of_station_time():
    shop = repaired()
    case = shop.case
    shop.run(48 * 120 - 1)
    assert case.state == "watching"
    shop.run(2)
    assert case.state == "closed" and shop.case is None


def test_a_breaker_that_trips_again_is_not_reset_again(monkeypatch):
    script(monkeypatch, "SMELL_HEAT", "RESET:main")
    shop = Shop().run(4)
    shop.dark.add("T1")
    shop.run(3)
    shop.say(NO)
    assert shop.step.step == Step("RESET", ("main",))
    shop.dark.clear()
    shop.say(DONE)
    shop.run(4)
    assert shop.case.state == "watching" and shop.engine.mix == {"MAIN_TRIP": 1}
    script(monkeypatch, "SMELL_HEAT", "RESET:main")
    shop.dark.add("T1")
    shop.run(3)
    shop.say(NO)
    assert shop.case.step is None and shop.case.state == "human"
    assert [r["text_en"] for r in shop.case.trace if r["kind"] == "refused"] == ["Not allowed: RESET:main (tripped_again)."]


def test_a_dark_feeder_waits_for_power_and_sends_nobody_to_the_breaker():
    shop = Shop("city").run(4)
    shop.dark = {"S01", "S02", "S03"}
    shop.run(5)
    for name in shop.dark:
        assert shop.engine.sites[name].case.state == "waiting_power"
    assert not any(r["kind"] == "asked" for c in shop.engine.cases for r in c.trace)
    shop.dark = set()
    shop.run(4)
    assert {c.state for c in shop.engine.cases} == {"watching"}


@pytest.mark.parametrize("order", [("S02", "S01", "S03"), ("S01", "S02", "S03"), ("S03", "S02", "S01")])
def test_stations_that_get_their_power_back_one_after_the_other_need_nobody(order):
    """Seen beside the real world: for 15 seconds one neighbour was lit and one dark, and a technician was sent."""
    shop = Shop("city").run(4)
    shop.dark = set(order)
    shop.run(20)
    for name in order:
        shop.dark.discard(name)
        shop.run(1)
    shop.run(6)
    assert {c.state for c in shop.engine.cases} == {"watching"}
    assert not [r["text_en"] for c in shop.engine.cases for r in c.trace if r["kind"] in ("sent", "asked")]


def test_neighbours_that_go_dark_a_little_later_are_still_a_power_cut():
    """Seen beside the real world: compared 15 seconds too early, a power cut was called a main breaker."""
    shop = Shop("city").run(4)
    for name in ("S01", "S02", "S03"):
        shop.dark.add(name)
        shop.run(1)
    shop.run(6)
    assert shop.case.state == "waiting_power" and shop.case.belief and shop.case.compared == 2
    assert not any(r["kind"] == "asked" for r in shop.case.trace)


def test_the_phone_does_not_say_that_the_area_is_dark_unless_that_is_likely(monkeypatch):
    """Seen on the stage: somebody played with the main lever, and beside a full needle stood "no power in the area"."""
    script(monkeypatch, "WAIT_POWER")
    shop = broken_socket()
    assert shop.case.belief.chance("GRID_CUT", "LOW_VOLTAGE") < 0.5 and shop.case.state == "verifying"


def test_a_breaker_step_that_is_out_is_withdrawn_when_the_area_goes_dark(monkeypatch):
    script(monkeypatch, "SMELL_HEAT", "RESET:main")
    shop = Shop("city").run(4)
    shop.dark = {"S01"}
    shop.run(5)
    shop.say(NO)
    out = shop.step
    assert out.step == Step("RESET", ("main",))
    shop.dark = {"S01", "S02", "S03"}
    shop.run(4)
    assert shop.step is None
    assert "RESET:main (area_dark)" in next(r["text_en"] for r in shop.case.trace if r["kind"] == "refused")
    asked = shop.case.trace[-1]["n"]
    shop.say(DONE, step=out.id)  # taken, and nothing comes of it
    assert shop.step is None and [r["kind"] for r in shop.case.trace if r["n"] > asked] == ["heard"]


# Technician ----------------------------------------------------------------------------------------------------------


def test_the_technician_is_cancelled_when_current_returns_first(monkeypatch):
    script(monkeypatch, "DISPATCH:charger", "VERIFY")
    shop = broken_socket()
    assert shop.case.state == "waiting_technician" and shop.case.technician["state"] == "sent"
    shop.dead.clear()
    shop.run(3)
    assert shop.case.state == "watching" and shop.case.technician["state"] == "cancelled"


def flickers(times):
    """The current comes back and goes again, so often that the case is proven and opens again."""
    shop = repaired()
    for _ in range(times):
        shop.dead.add(("T1", 2))
        shop.run(4)
        assert shop.case.state != "watching"
        shop.dead.clear()
        shop.run(5)
        assert shop.case.state == "watching"
    return shop


def test_a_repair_that_did_not_last_twice_brings_a_technician_who_is_not_called_off():
    """Found by the evaluation: a fault that comes and goes was proven and opened again up to 57 times."""
    assert not (flickers(1).case.technician or {}).get("state") == "sent"
    shop = flickers(2)
    case = shop.case
    assert case.technician["state"] == "sent" and case.history.dispatched
    assert any("did not last" in r["text_en"] for r in case.trace)
    shop.dead.add(("T1", 2))
    shop.run(4)
    shop.dead.clear()
    shop.run(5)
    assert case.technician["state"] == "sent"  # the third time changes nothing: he is on his way
    assert sum(r["text_en"].startswith("Technician sent") for r in case.trace) == 1


def test_a_technician_can_say_that_he_is_done_while_the_case_is_only_watched():
    shop = flickers(2)
    shop.engine.technician(shop.case.id, "arrived")
    shop.run(4)
    shop.engine.technician(shop.case.id, "done")
    assert shop.case.state == "verifying"  # his work must be measured like everybody's
    shop.run(5)
    assert shop.case.state == "watching" and shop.case.technician["state"] == "done"


def test_a_fault_that_returns_after_the_technician_was_there_brings_a_new_one():
    shop = flickers(2)
    shop.engine.technician(shop.case.id, "arrived")
    shop.engine.technician(shop.case.id, "done")
    shop.run(5)
    assert shop.case.state == "watching" and shop.case.technician["state"] == "done"
    shop.dead.add(("T1", 2))
    shop.run(6)
    assert shop.case.technician["state"] == "sent" and shop.case.history.dispatched
    assert sum(r["text_en"].startswith("Technician sent") for r in shop.case.trace) == 2


def steps_out(shop, n):
    """What the partner is asked in the next n rounds. He answers every question honestly and does nothing with his hands."""
    seen = []
    for _ in range(n):
        shop.run(1)
        while shop.case.step and shop.step.done is None and shop.step.id not in [x for x, _ in seen]:
            seen.append((shop.step.id, shop.step.step.action))
            if shop.step.waits_for == "word":
                shop.say(honest(shop.step.step))
    return [action for _, action in seen]


@pytest.mark.parametrize("event", ["done", "hand_back"])
def test_after_somebody_else_had_the_case_he_is_asked_about_smoke_again(event):
    """Found by the published evaluation: hours after a visit he was sent to a socket on his old "no smoke"."""
    shop = broken_socket()
    assert "SMELL_HEAT" in steps_out(shop, 1) and shop.case.smell_clear
    if event == "done":
        shop.case.technician = {"state": "sent", "part": "plug", "sent": shop.engine.clock}
        shop.engine.technician(shop.case.id, "arrived")
        shop.engine.technician(shop.case.id, "done")
    else:
        shop.engine.control(shop.case.id, "take_over")
        shop.engine.control(shop.case.id, "hand_back")
    assert not shop.case.smell_clear and not shop.case.belief.smell_clear
    asked = steps_out(shop, 30)
    hands = [shop.engine.catalogue[x]["touches"] for x in asked]
    assert True in hands and "SMELL_HEAT" in asked[: hands.index(True)]


def test_an_old_no_about_smoke_does_not_count():
    shop = broken_socket()
    steps_out(shop, 1)
    assert shop.case.smell_clear
    shop.case.step, shop.case.wake = None, True
    shop.case.smell_at -= engine_module.SMELL_S
    assert steps_out(shop, 1)[0] == "SMELL_HEAT"


def test_after_two_repairs_that_did_not_last_he_is_left_in_peace():
    """Found by the published evaluation: he was asked for the same repair up to 55 times while the technician drove."""
    shop = flickers(2)
    shop.dead.add(("T1", 2))
    assert steps_out(shop, 40) == [] and shop.case.state == "waiting_technician"
    shop.dead.clear()
    shop.run(5)
    assert shop.case.state == "watching"  # the current still closes it


def test_the_technicians_word_does_not_close_it_either(monkeypatch):
    script(monkeypatch, "DISPATCH:charger", "VERIFY")
    shop = broken_socket()
    shop.engine.technician(shop.case.id, "arrived")
    shop.engine.technician(shop.case.id, "done")
    shop.run(5)
    assert shop.case.state == "waiting_technician" and shop.case.technician["state"] == "arrived"
    shop.dead.clear()
    shop.engine.technician(shop.case.id, "done")
    shop.run(4)
    assert shop.case.state == "watching"


def test_nobody_is_sent_again_before_the_current_could_show_the_first_visit(monkeypatch):
    script(monkeypatch, "DISPATCH:charger", "VERIFY", "DISPATCH:charger", "VERIFY")
    shop = broken_socket()
    shop.extra["B-0002"] = {"station": None}  # no battery stands in the broken socket any more
    shop.run(1)
    shop.engine.technician(shop.case.id, "done")
    shop.run(19)
    assert shop.case.technician["state"] == "done"
    shop.run(2)
    assert shop.case.technician["state"] == "sent"


def test_reports_from_before_he_did_it_do_not_say_that_it_failed(monkeypatch):
    """Seen on a busy machine: his "done" came first, then two minutes of old reports in one batch."""
    script(monkeypatch, "SMELL_HEAT", "WHERE:B-0002", "REPLUG:2", "VERIFY")
    shop = broken_socket()
    shop.say(NO)
    shop.say(Claim("where", socket=2))
    shop.say(DONE)

    def batch():
        late = []
        for _ in range(4):
            shop.t += 30
            late += shop.reports()
        shop.engine.take(late)
        shop.engine.tick()

    batch()
    shop.dead.clear()
    batch()
    assert not shop.case.history.failed and shop.case.state == "watching"


# The brain is called as its author wrote ------------------------------------------------------------------------------


def spy(monkeypatch, name):
    """The arguments of every call of this function of the brain."""
    calls, real = [], getattr(engine_module, name)
    monkeypatch.setattr(engine_module, name, lambda *args: calls.append(args) or real(*args))
    return calls


def test_one_wrong_report_does_not_change_the_station_line():
    shop = broken_socket()
    assert (shop.site.line.wanting, shop.site.line.drawing) == (4, 3)
    shop.extra["B-0002"] = {"current_a": 10.0}
    shop.run(1)
    assert shop.site.line.drawing == 3
    shop.run(1)
    assert shop.site.line.drawing == 4  # two of the last three


@pytest.mark.parametrize("ends", ["a step", "ten minutes"])
def test_the_best_line_of_ten_minutes_counts_until_the_next_step(monkeypatch, ends):
    """In a large station some socket is always free for a moment."""
    script(monkeypatch, "SMELL_HEAT", "REPLUG:2")
    shop, seen = broken_socket(), spy(monkeypatch, "proven")
    shop.say(NO)
    shop.extra["B-0002"] = {"station": None}  # the broken socket is empty, nobody waits, and nothing has shown it whole
    shop.run(1)
    assert shop.site.line.shortfall == 0
    shop.extra["B-0001"] = {"current_a": 0.0}
    shop.run(10)
    assert shop.site.line.shortfall == 1 and seen[-1][1].shortfall == 0
    if ends == "a step":
        shop.say(DONE)
        shop.run(5)
    else:
        shop.run(12)
    assert seen[-1][1].shortfall == 1


def test_a_battery_set_aside_does_not_wait_for_a_socket(monkeypatch):
    script(monkeypatch, "SMELL_HEAT", "SET_ASIDE:B-0002", "VERIFY")
    shop = broken_socket()
    shop.say(NO)
    shop.run(1)
    shop.say(DONE)
    shop.run(2)
    assert shop.site.aside == {"B-0002"} and shop.site.line.wanting == 3


def test_a_battery_that_may_be_the_fault_keeps_the_case_open_when_its_socket_is_proven(monkeypatch):
    script(monkeypatch, "SMELL_HEAT", "WHERE:B-0002", "MOVE:B-0099:2", "VERIFY")
    shop = broken_socket()
    shop.shelf["B-0099"], shop.soc["B-0099"] = "T1", 0.4
    shop.run(3)
    shop.say(NO)
    shop.say(Claim("where", socket=2))
    shop.say(DONE)
    del shop.shelf["B-0099"]
    shop.place["T1", 2], shop.shelf["B-0002"] = "B-0099", "T1"
    shop.dead.clear()
    shop.run(5)
    assert shop.site.line.shortfall == 0 and all(p.ok for p in shop.case.proof)
    assert shop.case.state == "verifying"


def test_when_only_a_free_socket_is_left_nobody_is_asked_to_repair_again_what_works():
    """Seen on the stage: current was back at socket 1, a driver took a battery from socket 4, and he had to replug 1."""
    shop = broken_socket()
    until_he_may_touch(shop)
    shop.extra["B-0004"] = {"station": None}
    shop.shelf["B-0099"], shop.soc["B-0099"] = "T1", 0.4
    shop.dead.clear()
    shop.say(DONE)
    shop.run(6)
    assert shop.site.line.shortfall == 1 and all(p.ok for p in shop.case.proof)
    assert shop.step is None and shop.case.state == "verifying"
    shop.run(20)  # after ten minutes a free socket is a fault of its own
    assert shop.step is not None
    del shop.extra["B-0004"], shop.shelf["B-0099"]
    shop.run(25)
    assert shop.case.state == "watching"


def test_the_station_where_something_happened_is_looked_at_first_and_shown_at_once(monkeypatch):
    shop = Shop("city").run(3)
    last = [*shop.engine.sites][-1]
    shop.dead.add((last, 2))
    shop.run(2)
    shop.t += 30
    shop.engine.take(shop.reports())
    seen, v = [], shop.engine.v
    monkeypatch.setattr(shop.engine, "look", lambda s, look=shop.engine.look: (seen.append(s.station.id), look(s)))
    next(shop.engine.work())
    assert seen == [last] and shop.engine.cases and shop.engine.v == v + 1


def test_quiet_stations_take_turns_and_none_is_forgotten(monkeypatch):
    monkeypatch.setattr(engine_module, "QUIET", 5)
    shop = Shop("city").run(4)
    seen = []
    monkeypatch.setattr(shop.engine, "look", lambda s, look=shop.engine.look: (seen.append(s.station.id), look(s)))
    shop.t += 30
    shop.engine.take(shop.reports())
    shop.engine.tick()
    assert len(seen) == 5
    for _ in range(len(shop.engine.sites) // 5):
        shop.engine.changed = True
        shop.engine.tick()
    assert sorted(seen) == sorted(shop.engine.sites)


def test_a_full_battery_says_nothing_about_a_socket_when_the_case_opens():
    shop = Shop()
    shop.soc["B-0003"] = 1.0
    shop.run(3)
    shop.dead.add(("T1", 2))
    shop.run(3)
    assert shop.engine.batteries["B-0003"].reading.status is Status.FULL
    assert shop.case.fresh["B-0002"] and not shop.case.fresh.get("B-0003")


def test_an_answer_is_heard_with_its_question(monkeypatch):
    shop, heard = broken_socket(), spy(monkeypatch, "hear")
    for _ in range(6):
        question = shop.step.step
        shop.say(honest(question))
        assert heard[-1][3] == question
        shop.run(1)
        if shop.engine.catalogue[shop.step.step.action]["touches"]:
            break
    assert len(heard) > 1


def until_he_may_touch(shop):
    asked = []
    while not shop.engine.catalogue[shop.step.step.action]["touches"]:
        asked.append(shop.step.step.action)
        shop.say(honest(shop.step.step))
        shop.run(1)
    return asked


def test_a_case_that_opens_again_remembers_its_causes_and_asks_about_smoke_again(monkeypatch):
    steps = spy(monkeypatch, "transition")
    shop = broken_socket()
    until_he_may_touch(shop)
    assert shop.case.smell_clear
    shop.dead.clear()
    shop.say(DONE)
    shop.run(5)
    assert shop.case.state == "watching" and steps[-1][1] == Step("CLOSE")
    shop.dead.add(("T1", 2))
    shop.run(3)
    assert Step("REOPEN") in [step for _, step in steps] and shop.case.belief.again
    assert not shop.case.belief.smell_clear and not shop.case.smell_clear  # the brain and the gate, each for itself
    assert "SMELL_HEAT" in until_he_may_touch(shop)


def test_a_retired_socket_makes_a_smaller_station_and_the_case_stays():
    shop = broken_socket()
    shop.engine.control(shop.case.id, "retire_socket", 2)
    shop.run(5)
    assert shop.site.line.sockets == 3
    assert shop.case.state not in ("watching", "closed")
    assert shop.case.technician["state"] == "sent"


def test_a_retired_socket_does_not_hide_the_next_fault(monkeypatch):
    script(monkeypatch, "SMELL_HEAT", "WHERE:B-0002", "REPLUG:2", "VERIFY")
    shop = Shop()
    shop.dead = {("T1", 3)}  # never charged, so nothing stopped there
    shop.run(4)
    shop.dead.add(("T1", 2))
    shop.run(3)
    shop.say(NO)
    shop.say(Claim("where", socket=2))
    shop.dead.remove(("T1", 2))
    shop.say(DONE)
    shop.run(3)
    shop.engine.control(shop.case.id, "retire_socket", 2)
    shop.run(5)
    assert [(p.socket, p.ok) for p in shop.case.proof] == [(2, True)]
    assert shop.site.line.shortfall == 0  # three sockets in service and three draw
    assert shop.case.state != "watching"  # but a fourth battery wants current and gets none


def test_nobody_is_sent_to_a_socket_that_is_out_of_service(monkeypatch):
    script(monkeypatch, "SMELL_HEAT", "REPLUG:2")
    shop = broken_socket()
    shop.engine.control(shop.case.id, "retire_socket", 2)
    shop.say(NO)
    assert shop.step is None and "REPLUG:2 (no such place)" in str(shop.case.trace)


def test_a_silent_battery_elsewhere_does_not_keep_a_proven_case_open(monkeypatch):
    """Silence is unknown, not a fault: socket 4 may well work. The affected socket still has to be proven."""
    script(monkeypatch, "SMELL_HEAT", "WHERE:B-0002", "REPLUG:2", "VERIFY")
    shop = broken_socket()
    shop.say(NO)
    shop.say(Claim("where", socket=2))
    shop.shelf["B-0099"], shop.soc["B-0099"] = "T1", 0.4  # waits for a free socket
    del shop.place["T1", 4]
    shop.run(8)
    shop.dead.clear()
    shop.say(DONE)
    shop.run(4)
    assert (shop.site.line.silent, shop.site.line.wanting, shop.site.line.drawing) == (1, 4, 3)
    assert shop.case.state == "watching"


# Real devices ---------------------------------------------------------------------------------------------------------


def test_a_real_laptop_is_read_by_mains():
    """Read from a real laptop: plugged in, not charging, -176 mA."""
    shop = Shop()
    shop.place.clear()
    laptop = {"soc": 0.8, "current_a": -0.176, "voltage_v": 12.3, "source": "laptop"}

    def second(n, mains):
        for _ in range(n):
            second.t += 1
            shop.engine.take([Report("LAP-1", "T1", second.t, mains=mains, **laptop)])
            shop.engine.tick()

    second.t = 1_700_000_000.0  # its clock may be wrong: only its order counts
    second(5, True)
    reading = shop.engine.batteries["LAP-1"].reading
    assert (reading.status, reading.basis) == ("charging", "mains")
    assert shop.case is None
    second(3, False)
    assert shop.case is not None
    second(3, True)
    assert shop.case.state == "watching"
    assert shop.case.proof[0].basis == "mains"


def test_a_laptop_does_not_move_the_clock_of_a_simulated_room():
    shop = Shop().run(4)
    shop.engine.take([Report("LAP-1", "T1", shop.t + 900, 0.5, source="laptop", mains=True)])
    assert shop.engine.clock == shop.t


# Found by reading the code again ---------------------------------------------------------------------------------------


def test_a_battery_that_fell_silent_proves_nothing():
    shop = Shop().run(4)
    shop.dead = {("T1", 2), ("T1", 3)}
    shop.run(3)
    shop.dead = {("T1", 3)}
    shop.run(3)  # socket 2 has its three reports, socket 3 not
    gone = shop.place.pop(("T1", 2))
    shop.run(5)
    assert shop.engine.now(gone).status == "silent"
    shop.dead = set()
    shop.run(5)
    assert shop.case.state != "watching"
    shop.place["T1", 2] = gone
    shop.run(3)
    assert shop.case.state == "watching"


def test_a_technician_does_not_take_a_case_out_of_the_hands_of_the_control_room(monkeypatch):
    script(monkeypatch, "DISPATCH:charger", "VERIFY")
    shop = broken_socket()
    shop.engine.control(shop.case.id, "take_over")
    shop.engine.technician(shop.case.id, "done")
    shop.run(5)
    assert shop.case.state == "human"


def test_after_a_reaction_he_gets_the_full_time_again_but_the_step_is_repeated_only_once():
    """An answer that fits no step went round for eight hours: repeated, answered, repeated."""
    shop = broken_socket()
    shop.run(9)
    assert shop.say(Claim("unknown")) == "repeat"
    shop.run(9)
    assert not shop.step.again
    shop.run(1)
    assert shop.step.again
    shop.say(Claim("unknown"))
    shop.run(9)
    assert shop.case.state == "working"
    shop.run(1)
    assert shop.case.state == "human"


def test_a_battery_set_aside_counts_again_when_it_charges():
    shop = Shop().run(2)
    shop.site.aside.add("B-0002")
    shop.run(2)
    assert "B-0002" not in shop.site.aside


CLOSED = []


@pytest.mark.parametrize("seed", [*range(38), 165, 267])  # the last two once closed a dead socket
def test_random_people_never_talk_a_dead_socket_closed(seed):
    """Everybody presses and says anything, reports get lost, batteries leave and come. Only current closes a case."""
    r = random.Random(seed)
    shop = Shop("city" if seed % 4 == 0 else "table").run(4)
    name = shop.site.station.id
    for _ in range(400):
        if r.random() < 0.05:
            shop.dead ^= {(name, r.choice([1, 2, 3]))}
        if r.random() < 0.05:
            b = f"B-{r.choice([1, 2, 4]):04}"
            shop.extra[b] = {} if shop.extra.get(b) else r.choice([{"station": None}, {"soc": 0.97, "current_a": 0.0}, {"temp_c": 70.0}])
        case = shop.case
        try:
            if case and r.random() < 0.7:
                battery = f"B-{r.randint(1, 4):04}"
                words = [Claim(k) for k in ("done", "fixed", "cannot", "unknown")] + [YES, NO] + [
                    Claim("where", socket=r.choice([None, 1, 2, 3, 4]), battery=battery)]
                if r.random() < 0.1:
                    words = [SMOKE]
                shop.say(*r.choices(words, k=r.randint(1, 2)), step=r.choice(["open", "open", None, "old"]),
                         heard=r.choice([None, "words"]))
            if case and r.random() < 0.2:
                shop.engine.technician(case.id, r.choice(["arrived", "done", "cannot"]))
            if case and r.random() < 0.3:
                event = r.choice(["take_over", "hand_back", "lift_hazard", "lift_hazard", "retire_socket"])
                shop.engine.control(case.id, event, r.randint(1, 4))
            if r.random() < 0.05:
                shop.engine.report(name)
        except Refused:
            pass
        shop.t += 30
        shop.engine.take([x for x in shop.reports() if r.random() > 0.1])
        was = case.state if case else None
        shop.engine.tick()
        if case and case.state == "watching" and was != "watching":
            CLOSED.append(seed)
            here = shop.site.batteries  # one that reports from the road is in no socket
            known = {b: shop.engine.batteries[b] for at, b in shop.place.items() if at in shop.dead and b in here}
            # One or two bad reports are no stop yet: at the third the case opens again.
            known = [f"{name}: {b.bad} bad, {b.was=}" for name, b in known.items() if b.bad >= 3]
            assert not known, f"closed while {known} reported no current"
        if case and case.state in ("human", "hazard", "watching"):
            assert case.step is None
        if case and case.alarm:
            assert not case.smell_clear and case.state != "hazard"
    assert "failed" not in str([t["text_en"] for c in shop.engine.cases for t in c.trace])


def test_the_random_people_did_close_cases():
    assert len(CLOSED) > 40 or not CLOSED  # none only if the test above did not run
