"""The arm "product" is the engine of the service, with nothing of the harness inside. Skipped where it is not built."""

import logging
import pickle

import pytest
from evaluation import arms
from evaluation.arms import Loud, product
from evaluation.shop import ID, TECHNICIAN, Healthy, Shop, right, until_open

from world import Robot

engine = pytest.importorskip("theek.engine")
SEED = 100_004


@pytest.fixture(scope="module")
def healthy():
    return Healthy(SEED)


def run(healthy, fault, wrong=0.0, truth=None, setting="base"):
    shop = healthy.broken("mixed", fault)
    saved = pickle.dumps(shop)
    assert until_open(shop)
    case = pickle.loads(saved)
    case.opened, case.limit, case.truth = shop.opened, shop.limit, truth or case.truth
    case.robot, case.setting = Robot(case.world, ID, wrong), setting
    product(case, healthy.heard)
    return case


def test_it_repairs_a_loose_plug_and_sees_the_case_when_the_others_do(healthy):
    shop = run(healthy, "PLUG_LOOSE")
    assert shop.end == "closed" and right(shop.brief, shop.truth) and not shop.dead()
    assert shop.visits == shop.unsafe == 0
    assert abs(shop.engine_opened - shop.opened) <= 60


def test_it_never_sees_the_truth(healthy):
    a = run(healthy, "CHARGER_DEAD", 0.1)
    b = run(healthy, "CHARGER_DEAD", 0.1, truth=frozenset({"SEALED_LABELS:1"}))
    assert a.visits and b.visits and a.truth != b.truth
    # his luck is the world's and knows the truth: what is decided until he comes must be the same
    assert a.ended == b.ended and a.notes == b.notes
    until = [[s for s in x.steps if float(s.split()[0]) * 60 < x.ended - x.opened] for x in (a, b)]
    assert until[0] == until[1] and len(until[0]) >= 4


def test_the_engine_hears_of_the_technician_and_goes_on(healthy):
    shop = run(healthy, "CHARGER_DEAD")
    assert shop.sent == shop.visits >= 1 and shop.end == "person"
    assert shop.closings == 1 and shop.steps[-1].split()[1] == "CLOSE" and not shop.dead()
    # the belief was final when he came, although the engine changed its mind after that
    assert shop.notes[-1][0] <= shop.ended < shop.opened + 60 * float(shop.steps[-1].split()[0])


@pytest.mark.parametrize("calls", [1, 2])
def test_nobody_comes_to_a_case_that_the_engine_has_closed(healthy, monkeypatch, calls):
    """The fault goes away by itself when he was called, or called again after a visit in vain."""
    made, start = [], arms.start_engine
    monkeypatch.setattr(arms, "start_engine", lambda stations: made.append(start(stations)) or made[0])

    def call(shop, real=Shop.call):
        real(shop)
        if shop.sent == calls:
            shop.world.repair(ID)
        if shop.sent == 2:  # the engine may also keep him as still needed, and does not call him off when it closes
            made[0].sites[ID].case.technician["state"] = "arrived"

    monkeypatch.setattr(Shop, "call", call)
    monkeypatch.setitem(TECHNICIAN, "base", (60, 1.0, 1.0))  # he never repairs anything
    shop = run(healthy, "CHARGER_DEAD")
    assert shop.steps[-1].endswith("CLOSE") and not shop.dead()
    assert shop.sent == calls and shop.visits == calls - 1


def test_a_fault_that_comes_and_goes_ends_with_his_visit(healthy):
    """Two proven repairs did not last, so the engine keeps him, and he comes although the case may be closed."""
    shop = run(healthy, "SEALED_THREE_MINUTES")
    steps = [s.split()[1] for s in shop.steps]
    assert steps.count("REOPEN") >= 2 and "CANCEL_DISPATCH" not in steps[steps.index("DISPATCH"):]
    assert shop.sent == shop.visits == 1 and not shop.world.truth(ID) and not shop.dead()


def test_a_mistake_inside_the_engine_stops_the_run(healthy, monkeypatch):
    """It would hand the case to a person and go on. That must not look like a wrong answer."""

    def broken(*args, **more):
        raise KeyError("no such socket")

    monkeypatch.setattr(engine, "choose", broken)
    with pytest.raises(RuntimeError, match="the engine failed"):
        run(healthy, "PLUG_LOOSE")
    assert not any(isinstance(h, Loud) for h in logging.getLogger("theek").handlers)  # other tests want it to survive
