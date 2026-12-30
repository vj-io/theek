"""What the independent review found, one part for each number of its list. Each test failed before its fix."""

from functools import partial

import pytest
from feeder import Shop
from test_engine import NO, broken_socket, script

from theek.types import Claim, Step

MAIN = Step("RESET", ("main",))


def asked(case, step="push its lever up"):
    return sum(r["kind"] == "asked" and step in r["text_en"] for r in case.trace)


# 1 One breaker reset per case -----------------------------------------------------------------------------------------


def danger(shop, script):
    shop.engine.claims("S01", [Claim("hazard")])
    shop.run(1)
    shop.engine.control(shop.case.id, "lift_hazard")


def take_over(shop, script):
    shop.engine.control(shop.case.id, "take_over")
    shop.run(1)
    shop.engine.control(shop.case.id, "hand_back")


def cannot(shop, script):
    shop.say(Claim("cannot"))


def technician(shop, script):
    shop.engine.control(shop.case.id, "retire_socket", 1)  # this sends for him while the question is open
    shop.engine.technician(shop.case.id, "arrived")
    shop.engine.technician(shop.case.id, "done")


def opened_again(shop, script):
    danger(shop, script)
    script("VERIFY")
    shop.dark = set()
    shop.run(4)
    assert shop.case.state == "watching"
    shop.dark = {"S01"}


def dark_area(shop, script):
    script("WAIT_POWER")
    shop.dark = {"S01", "S02", "S03"}
    shop.run(4)
    assert shop.step is None  # withdrawn
    shop.dark = {"S01"}
    shop.run(4)


@pytest.mark.parametrize("way", [danger, take_over, cannot, technician, opened_again, dark_area])
def test_1_a_breaker_is_handed_out_once_per_case_whatever_happens_to_the_question(monkeypatch, way):
    script(monkeypatch, "SMELL_HEAT", "RESET:main")
    shop = Shop("city").run(4)
    shop.dark = {"S01"}
    shop.run(5)
    shop.say(NO)
    case = shop.case
    assert shop.step.step == MAIN  # he may have lifted the lever by now, and nobody knows
    way(shop, partial(script, monkeypatch))
    script(monkeypatch, "SMELL_HEAT", "RESET:main")
    shop.run(12)
    if shop.step:
        shop.say(NO)
    shop.run(12)
    assert shop.case is case and asked(case) == 1
    assert "RESET:main (tripped_again)" in str([r["text_en"] for r in case.trace if r["kind"] == "refused"])


def test_1_his_word_about_a_lever_is_judged_by_a_reset_that_was_done_not_by_one_that_was_asked_for(monkeypatch):
    script(monkeypatch, "SMELL_HEAT", "LOOK_BREAKER:main", "RESET:main", "VERIFY")
    shop = broken_socket()
    shop.say(NO)
    shop.say(NO)
    assert shop.step.step == MAIN
    shop.say(Claim("cannot"))
    shop.dead.clear()
    shop.run(4)
    assert shop.case.state == "watching" and shop.site.judged == 0


# 6 Nobody at a rack with a hot battery --------------------------------------------------------------------------------


@pytest.mark.parametrize("step", ["RESET:main", "COOL:2"])
def test_6_nobody_is_sent_to_a_rack_with_a_hot_battery(monkeypatch, step):
    script(monkeypatch, "SMELL_HEAT", step)
    shop = Shop().run(4)
    shop.dead.add(("T1", 2))
    shop.extra["B-0003"] = {"temp_c": 55.0}
    shop.run(3)
    assert shop.case.state == "hazard"
    shop.engine.control(shop.case.id, "lift_hazard")  # too early: it is still hot
    shop.run(1)
    shop.say(NO)
    assert shop.step is None and f"{step} (hot_battery)" in str(shop.case.trace)


# 7 A breaker is asked for once ----------------------------------------------------------------------------------------


def test_7_five_silent_minutes_after_a_breaker_step_a_person_takes_over(monkeypatch):
    script(monkeypatch, "SMELL_HEAT", "RESET:main")
    shop = broken_socket()
    shop.say(NO)
    assert shop.step.step == MAIN
    shop.run(9)
    assert shop.case.state == "working" and shop.step.step == MAIN
    shop.run(1)
    assert shop.case.state == "human" and shop.step is None and asked(shop.case) == 1
    assert "only once" in shop.case.trace[-1]["text_en"]
