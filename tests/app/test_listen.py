"""The optional second pair of ears behind /say. Only the call to the model is replaced; its limits are the real ones."""

import json
import threading

import pytest
from server import Table, running, until

from theek import api, listener


@pytest.fixture(scope="module")
def service():
    with running() as (http, app):
        yield http, app


def listening(service):
    return [ear for room in service[1].state.rooms.rooms.values() for ears in room.ears.values() for ear in ears]


@pytest.fixture
def model(service, monkeypatch):
    """A model that answers when it is told to."""
    class Model:
        asked, says, go = [], {"kind": "unknown"}, threading.Event()

    def ask(prompt):
        said = Model.says
        Model.asked.append(json.loads(prompt))
        assert Model.go.wait(10)
        return listener.Heard(**{"value": None, "socket": None, "battery": None, **said})

    monkeypatch.setenv("THEEK_LLM_KEY", "test")
    monkeypatch.setattr(listener, "_ask_key", ask)
    yield Model
    Model.go.set()
    until(lambda: not listening(service))


UNCLEAR = "well what do i know"  # the rules cannot read it


def table_at_the_where_question(service):
    """A broken table; the smell question is answered by tap and the next question is out."""
    table = Table(*service).broken()
    table.person("partner", f"partner/{table.station}/answer", {"step": table.case.step.id, "tap": "no"})
    table.feed(1)
    until(lambda: table.case.step and table.case.step.step.action == "WHERE")
    return table


def say(table, text, lang="en"):
    return table.person("partner", f"partner/{table.station}/say", {"text": text, "lang": lang}).json()


def test_the_rules_answer_at_once_and_the_model_may_add_a_danger(service, model):
    table = table_at_the_where_question(service)
    before, model.says = table.case.step, {"kind": "hazard"}
    said = say(table, UNCLEAR)
    assert said["understood"][0]["kind"] == "unknown" and said["reply_en"]
    until(lambda: model.asked)
    assert table.case.shown is before  # the reply came, and the model is still listening
    model.go.set()
    until(lambda: table.case.alarm)
    assert table.case.alarm.heard == UNCLEAR and table.case.state == "working"


def test_the_model_answers_only_the_step_that_was_open_when_he_spoke(service, model):
    table = table_at_the_where_question(service)
    model.says = {"kind": "cannot"}
    say(table, UNCLEAR)
    until(lambda: model.asked)
    question = table.case.step
    table.person("partner", f"partner/{table.station}/answer", {"step": question.id, "tap": "2"})
    until(lambda: table.case.step and table.case.step is not question)
    after = table.case.step
    model.go.set()
    until(lambda: not listening(service))
    assert table.case.step is after and after.step not in table.case.history.refused
    say(table, UNCLEAR)  # now it is about this step
    until(lambda: after.step in table.case.history.refused)


def test_the_model_does_not_clear_the_safety_question(service, model):
    table = Table(*service).broken()
    question, model.says = table.case.step, {"kind": "answer", "value": "no"}
    model.go.set()
    say(table, UNCLEAR)
    until(lambda: model.asked and not listening(service))
    assert table.case.step is question and not table.case.smell_clear


def test_a_danger_counts_also_in_a_sentence_that_came_too_late(service, model):
    table = table_at_the_where_question(service)
    model.says = {"kind": "hazard"}
    model.go.set()
    late = table.person("partner", f"partner/{table.station}/say", {"text": UNCLEAR, "lang": "en", "step": "gone"})
    assert late.status_code == 409
    until(lambda: table.case.alarm)


def test_one_sentence_of_a_station_is_heard_at_a_time_and_only_a_few_wait(service, model):
    table, other = Table(*service).broken(), Table(*service).broken()
    for n in range(api.EARS + 3):
        assert say(table, f"{UNCLEAR} {n}")["understood"][0]["kind"] == "unknown"
    say(other, UNCLEAR)  # another shop does not wait for this one
    until(lambda: len(model.asked) == 2)
    assert len(listening(service)) == api.EARS + 1
    table.feed(1)
    assert len(model.asked) == 2
    model.go.set()
    until(lambda: not listening(service))
    heard = [a["sentence"] for a in model.asked if a["sentence"] != UNCLEAR]
    assert heard == [f"{UNCLEAR} {n}" for n in range(api.EARS)]
