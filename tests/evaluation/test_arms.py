"""The harness must not cheat for or against an arm. Development seeds only: 1 to 2,000 belong to the one real run."""

import pickle
from dataclasses import replace

import pytest
from evaluation import arms, runs
from evaluation.arms import checklist, primary, technician
from evaluation.runs import seed_rows
from evaluation.score import ERRORS
from evaluation.shop import ID, Healthy, right, until_open

from theek.types import Claim
from world import Robot

SEED = 100_004


class Liar(Robot):
    """Honest, but what he says after these actions is the opposite of what he sees."""

    lies = ()

    def said(self):
        turned = {"fixed": Claim("done", "no"), "done": Claim("fixed", "yes")}
        return [x._replace(claim=turned[x.claim.kind]) if x.step.action in self.lies else x for x in super().said()]


@pytest.fixture(scope="module")
def healthy():
    return Healthy(SEED)


def opened(healthy, fault):
    shop = healthy.broken("mixed", fault)
    assert until_open(shop)
    return pickle.dumps(shop)


def run(saved, arm, wrong=0.0, partner=Robot, lies=(), truth=None):
    shop = pickle.loads(saved)
    shop.robot = partner(shop.world, ID, wrong)
    shop.robot.lies = lies
    shop.truth = truth or shop.truth
    {"checklist": checklist, "technician": technician}.get(arm, lambda s: primary(s, arm))(shop)
    return shop


def hand(steps):
    """The place of the first step that touches something."""
    return next(i for i, s in enumerate(steps) if any(x in s for x in ("REPLUG", "RESET", "POWER_CYCLE", "MOVE")))


@pytest.mark.parametrize(("fault", "wrong"), [("ROW_TRIP:2", 0.3), ("PLUG_LOOSE", 0.3), ("CHARGER_DEAD+PLUG_LOOSE", 0.0)])
def test_primary_arms_see_the_same_until_their_first_different_step(healthy, monkeypatch, fault, wrong):
    saved, seen, real = opened(healthy, fault), {}, arms.see
    for arm in ("word", "current"):
        shop = pickle.loads(saved)
        shop.robot = Robot(shop.world, ID, wrong)
        calls = []

        def spy(belief, readings, *rest, shop=shop, calls=calls):
            calls.append((shop.now, list(readings), *rest))
            return real(belief, calls[-1][1], *rest)

        monkeypatch.setattr(arms, "see", spy)
        primary(shop, arm)
        n = hand(shop.steps)
        first = shop.opened + 60 * float(shop.steps[n].split()[0])
        seen[arm] = shop.opened, shop.steps[: n + 1], [c for c in calls if c[0] <= first]
        assert shop.opened > shop.fault_at and n >= 2 and len(seen[arm][2]) >= 2
        assert len(calls) > len(seen[arm][2]) or arm == "word"
    assert seen["word"] == seen["current"]


def test_no_report_from_after_a_step_reaches_the_word_arm(healthy, monkeypatch):
    newest, real = [], arms.see

    def spy(belief, readings, *rest):
        readings = list(readings)
        newest.extend(r.ts for r in readings)
        return real(belief, readings, *rest)

    monkeypatch.setattr(arms, "see", spy)
    shop = run(opened(healthy, "CHARGER_DEAD"), "word")
    first = float(shop.steps[hand(shop.steps)].split()[0]) * 60 + shop.opened
    assert not any("REOPEN" in s for s in shop.steps)
    assert sum("done" in s for s in shop.steps) >= 2  # he did several things, and each could have been measured
    assert newest and max(newest) <= first


def test_both_arms_name_a_loose_plug_with_an_honest_partner(healthy):
    for arm in ("word", "current"):
        shop = run(opened(healthy, "PLUG_LOOSE"), arm)
        assert shop.end == "closed" and right(shop.brief, shop.truth), arm


@pytest.mark.parametrize("arm", ["word", "current", "checklist", "technician"])
def test_no_arm_sees_the_truth(healthy, arm):
    saved = opened(healthy, "CHARGER_STUCK")
    a, b = run(saved, arm, 0.3), run(saved, arm, 0.3, truth=frozenset({"SEALED_LABELS:1"}))
    assert (a.steps, a.notes, a.end, a.ended, a.p) == (b.steps, b.notes, b.end, b.ended, b.p)
    assert a.row()["truth"] != b.row()["truth"]  # the nonsense did arrive where cases are scored


def test_a_hidden_wrong_word_moves_word_and_not_current(healthy):
    saved = opened(healthy, "PLUG_LOOSE")
    honest = {arm: run(saved, arm) for arm in ("word", "current")}
    lied = {arm: run(saved, arm, partner=Liar, lies=("REPLUG",)) for arm in ("word", "current")}
    a, b = honest["current"], lied["current"]
    assert (a.brief, a.p, a.ended, a.notes) == (b.brief, b.p, b.ended, b.notes)
    assert right(honest["word"].brief, a.truth) and not right(lied["word"].brief, a.truth)


def test_a_case_closed_with_a_dead_socket_is_counted(healthy):
    saved = opened(healthy, "CHARGER_DEAD")
    row = run(saved, "word", partner=Liar, lies=("REPLUG",)).row()
    assert row["closings"] >= 1 and row["closed_dead"] >= 1
    assert run(saved, "current", partner=Liar, lies=("REPLUG",)).row()["closed_dead"] == 0


def test_dead_sockets_are_what_the_world_says(healthy):
    for fault, n in {"PLUG_LOOSE": 1, "ROW_TRIP:2": 4, "MAIN_TRIP": 12, "CHARGER_DEAD+PLUG_LOOSE": 2}.items():
        shop = healthy.broken("mixed", fault)
        shop.tick()
        assert shop.dead() == n, fault
        assert shop.lost == n * 0.25, fault


def test_the_technicians_luck_belongs_to_the_case(healthy):
    """The same number in every arm: he fails more often without the true name, never less often."""
    fixed = {True: 0, False: 0}
    for seed in range(200):
        shop = healthy.broken("mixed", "CHARGER_DEAD")
        shop.key = f"mixed/{seed}"
        saved = pickle.dumps(shop)
        done = {}
        for named in (True, False):
            shop = pickle.loads(saved)
            shop.brief = next(iter(shop.truth)) if named else "MAIN_TRIP"
            shop._visit()
            done[named] = not shop.left()
            fixed[named] += done[named]
        assert done[True] >= done[False]
    assert 170 <= fixed[True] <= 190 and 125 <= fixed[False] <= 155


def test_a_case_that_is_the_same_at_two_error_rates_runs_once(monkeypatch):
    """And its rows are those of a case that runs alone at each rate."""
    ran, real = [], runs.primary
    monkeypatch.setattr(runs, "primary", lambda shop, arm: ran.append(arm) or real(shop, arm))
    options = {"mixes": ("hardware",), "use": ("word", "current")}
    for seed in (SEED + 2, SEED + 3):
        together = sorted(seed_rows(seed, **options), key=lambda r: (r["error"], r["arm"]))
        n = len(ran)
        alone = [r for e in ERRORS for r in seed_rows(seed, errors=(e,), **options)]
        assert together == sorted(alone, key=lambda r: (r["error"], r["arm"]))
        assert 2 < n < 8 and len(ran) - n == 8
        ran.clear()


def test_one_row_for_each_case_and_arm():
    rows = seed_rows(SEED + 1, mixes=("mixed",), errors=(0.0, 0.1), use=("word", "current", "checklist", "technician"))
    assert sorted((r["arm"], r["error"]) for r in rows) == sorted([
        ("word", 0.0), ("word", 0.1), ("current", 0.0), ("current", 0.1), ("checklist", 0.1), ("technician", 0.1)
    ])  # fmt: skip
    assert len({r["opened_min"] for r in rows}) == len({r["truth"] for r in rows}) == 1
    always = rows[-1]
    assert always["right"] is None and always["visits"] >= 1
    assert always["lost_half"] < always["lost"] < always["lost_double"]


def test_the_closing_rule_gets_all_it_needs(healthy, monkeypatch):
    """for_proof() leaves reports out to be fast. At every look the answer is that of all reports."""
    real, answers = arms.proof, []

    def both(sockets, readings, *rest):
        found, full = real(sockets, readings, *rest), real(sockets, shop.eyes.since, *rest)
        assert [p.ok for p in found] == [p.ok for p in full]
        answers.extend(p.ok for p in full)
        return found

    monkeypatch.setattr(arms, "proof", both)
    for fault in ("CHARGER_HOT", "ROW_TRIP:2"):
        shop = pickle.loads(opened(healthy, fault))
        shop.robot = Robot(shop.world, ID, 0.0)
        primary(shop, "current")
    assert answers.count(True) >= 5 and answers.count(False) >= 5


def test_lines_of_a_shop_never_mix_stations(healthy):
    shop = healthy.broken("mixed", "PLUG_LOOSE")
    mine = set(shop.eyes.last)
    assert mine and not any(mine & set(e.last) for id, e in shop.all_eyes.items() if id != ID)
    left = next(iter(mine))
    shop.eyes.take([replace(shop.eyes.report[left], station="S02")], shop.now)
    assert left not in shop.eyes.last
