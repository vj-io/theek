"""Numbers with a known answer, and the shapes the results page reads."""

import json
import random
import re

import pytest
from evaluation import score

BASE = {
    "opened": True, "sealed": False, "truth": "PLUG_LOOSE:1", "cause": "PLUG_LOOSE:1", "known": 0.9, "lost": 10.0,
    "right_since_min": 5.0, "closed_dead": 0, "visits": 1, "unsafe": 0,
}  # fmt: skip


def made(seeds, share, mixes=score.MIXES, errors=(0.0, 0.1), arms=(*score.ARMS, "word_told")):
    """Rows as the runner makes them. share: arm -> how often it is right. The luck of a seed is the same in all arms."""
    rows = []
    for mix in mixes:
        for seed in seeds:
            luck = random.Random(f"{mix}/{seed}").random()
            for arm in arms:
                for error in errors if arm in score.PRIMARY else (0.1,):
                    right = None if arm == "technician" else luck < share.get(arm, 0.5)
                    more = {"known": None, "cause": None} if arm == "technician" else {}
                    rows.append(BASE | {"mix": mix, "seed": seed, "error": error, "arm": arm, "right": right} | more)
    return rows


def test_the_interval_of_a_share_is_the_known_one():
    n = 2000
    column = [1.0] * 600 + [0.0] * 1400
    [x] = score.intervals([column])
    half = 1.96 * (0.3 * 0.7 / n) ** 0.5
    assert x["share"] == 0.3
    assert x["lo"] == pytest.approx(0.3 - half, abs=0.002) and x["hi"] == pytest.approx(0.3 + half, abs=0.002)
    assert score.intervals([column]) == [x]  # a fixed seed


def test_pairs_are_drawn_together():
    """The second arm is right in 40 more of 2000 cases. By pairs that is clear; drawn apart it would drown."""
    a = [float(i % 2) for i in range(2000)]
    b = [1.0 if i < 80 else x for i, x in enumerate(a)]
    diff = score.intervals([a, b, [y - x for x, y in zip(a, b, strict=True)]])[2]
    half = 1.96 * (0.02 * 0.98 / 2000) ** 0.5
    assert diff["share"] == 0.02
    assert diff["lo"] == pytest.approx(0.02 - half, abs=0.001) and diff["hi"] == pytest.approx(0.02 + half, abs=0.001)


def test_an_interval_with_zero_is_no_difference():
    assert score.says({"lo": -0.01, "hi": 0.2}) == score.says({"lo": 0, "hi": 0.2}) == "no difference shown"
    assert score.says({"lo": 0.01, "hi": 0.2}) == "current is better"
    assert score.says({"lo": -0.2, "hi": -0.01}) == "word is better"


def test_a_gain_is_claimed_only_where_it_is_shown():
    same = score.comparison(made(range(100), {"word": 0.5, "current": 0.5}), 100, (0.0, 0.1))
    assert {p["says"] for m in same["mixes"] for p in m["points"]} == {"no difference shown"}
    assert not same["headline_holds"]
    better = made(range(100), {"word": 0.3, "current": 0.7})
    assert score.comparison(better, 100, (0.0, 0.1))["headline_holds"]
    for r in better:  # only one mix is left where current wins
        if r["mix"] != "power" and r["arm"] == "word":
            r["right"] = True
    assert not score.comparison(better, 100, (0.0, 0.1))["headline_holds"]


def test_cases_closed_with_a_dead_socket_get_a_paired_interval_and_decide_nothing():
    rows = made(range(100), {"word": 0.5, "current": 0.5, "word_told": 0.5})
    before = score.comparison(rows, 100, (0.1,))
    assert before["mixes"][0]["points"][0]["closed_dead"]["says"] == "no difference shown"
    for r in rows:
        r["closed_dead"] = 2 if r["arm"] == "word" and r["seed"] % 5 == 0 else 0  # two dead sockets are one case
    after = score.comparison(rows, 100, (0.1,))
    found = after["mixes"][0]["points"][0]["closed_dead"]
    assert found["word"]["share"] == found["diff"]["share"] == 0.2 and found["current"]["share"] == 0
    assert found["diff"]["lo"] > 0 and found["says"] == "current is better"
    assert not after["headline_holds"]


def test_the_arm_that_was_told_stands_beside_and_decides_nothing():
    """Its own paired interval against "current". The headline stays with "word", as the rule says."""
    rows = made(range(100), {"word": 0.3, "current": 0.7, "word_told": 0.7})
    found = score.comparison(rows, 100, (0.0, 0.1))
    assert found["headline_holds"]
    for p in (p for m in found["mixes"] for p in m["points"]):
        assert p["says"] == "current is better" and p["says_told"] == "no difference shown"
        assert p["told"] == p["current"] and p["diff_told"] == {"share": 0, "lo": 0, "hi": 0}
    better = made(range(100), {"word": 0.7, "current": 0.7, "word_told": 0.3})
    found = score.comparison(better, 100, (0.0, 0.1))
    assert not found["headline_holds"]
    p = found["mixes"][0]["points"][0]
    assert p["says_told"] == "current is better" and p["diff_told"]["lo"] > 0 == p["diff"]["share"]
    without = [r for r in rows if r["arm"] != "word_told"]
    assert "told" not in score.point(without, "mixed", 0.1, ("word", "current"))  # the larger station
    with pytest.raises(ValueError, match="same cases"):
        score.comparison(without, 100, (0.0, 0.1))
    assert "word_told" not in json.dumps(score.side(rows))


def test_cases_that_did_not_open_are_counted_and_left_out():
    rows = made(range(10), {"word": 0, "current": 1}, mixes=("mixed",))
    for r in rows:
        if r["seed"] < 4:
            r["opened"], r["right"] = False, False
    x = score.point(rows, "mixed", 0.1)
    assert (x["opened"], x["word"]["share"], x["current"]["share"]) == (6, 0, 1)
    one = next(c for c in score.counts(rows) if c["arm"] == "product")
    assert (one["drawn"], one["opened"], one["not_opened"]) == (10, 6, 4)
    next(r for r in rows if r["seed"] == 0 and r["arm"] == "word" and r["error"] == 0.1)["opened"] = True
    with pytest.raises(ValueError, match="same cases"):
        score.point(rows, "mixed", 0.1)
    with pytest.raises(ValueError, match="same cases"):
        score.table(rows, "mixed", score.ARMS)


def test_the_page_finds_what_it_reads():
    """The same lookups as in web/src/ResultsPage.tsx, on the shapes of web/src/contract.ts."""
    rows = made(range(30), {"word": 0.2, "current": 0.9})
    for r in rows:
        if r["arm"] == "product" and r["mix"] == "power":
            r["lost"] = 11.0
    main = json.loads(json.dumps(score.comparison(rows, 30, (0.0, 0.1))))
    side = json.loads(json.dumps(score.side(rows)))
    assert main["cases"] == 30
    for mix in main["mixes"]:
        assert mix["mix"] in ("mixed", "power", "hardware")
        for p in mix["points"]:
            for arm in ("word", "current", "diff"):
                assert -1 <= p[arm]["lo"] <= p[arm]["share"] <= p[arm]["hi"] <= 1
        assert next(p for p in mix["points"] if abs(p["error"] - 0.1) < 0.001)["diff"]["lo"] > 0
    lost = []
    for t in side["tables"]:
        row = next(r for r in t["rows"] if re.search("socket.minutes", r["measure"], re.I))
        assert all(r["better"] in ("low", "high") and len(r["values"]) == len(t["arms"]) for r in t["rows"])
        if row["values"][t["arms"].index("product")] > row["values"][t["arms"].index("checklist")]:
            lost.append(t["mix"])
    assert lost == side["product_loses_more_socket_minutes_than_checklist_in"] == ["power"]


def test_sealed_faults_one_by_one():
    rows = made(range(10), {}, mixes=("mixed",))
    for r in rows:
        if r["seed"] < 3:
            r |= {"sealed": True, "truth": "SEALED_LABELS:1"}
            if r["arm"] == "current":
                r |= {"cause": "UNKNOWN", "known": 0.1}
    found = next(x for x in score.side(rows)["sealed"] if x["fault"] == "SEALED_LABELS")
    assert found["cases"] == 3
    assert dict(zip(found["arms"], found["named_unknown"], strict=True)) == {
        "word": 0, "current": 3, "product": 0, "checklist": 0, "technician": None
    }  # fmt: skip
    assert dict(zip(found["arms"], found["known_above_0.8"], strict=True))["current"] == 0
    assert dict(zip(found["arms"], found["known_above_0.8"], strict=True))["word"] == 3


def test_other_technicians_move_the_table():
    rows = made(range(10), {}, mixes=("mixed",))
    for r in rows:
        if r["arm"] == "technician":
            r |= {"lost_half": 5.0, "lost_double": 20.0}
    base, half, double = score.sensitivity(rows, "mixed", score.ARMS)
    assert [x["socket_minutes_lost"][-1] for x in (base, half, double)] == [10.0, 5.0, 20.0]
    assert half["socket_minutes_lost"][0] == 10.0  # nobody was sent: nothing changes
    assert base["opened"] == half["opened"] == 3  # seeds 0, 4 and 8, also in the line with the plain numbers
