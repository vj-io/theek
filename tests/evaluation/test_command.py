"""What stops a published run. No test here runs a case: the jobs are made up, and seeds 1 to 2,000 are never used."""

import csv
import gzip
import json
import os
from types import SimpleNamespace

import evaluate
import pytest
from evaluation import drivers
from test_score import made

NOW = "5001-5003"


class Here:
    """A pool without processes and threads: one job after another, so nothing is left when a test ends."""

    def __init__(self, processes):
        self.close = self.join = lambda: None

    def __enter__(self):
        return self

    def __exit__(self, *error):
        pass

    def imap_unordered(self, work, todo):
        found = map(work, todo)
        return SimpleNamespace(next=lambda timeout: next(found))


@pytest.fixture
def ran(monkeypatch):
    """Made-up rows in this process, and a list of the seeds that ran."""
    seeds, clean = [], {"status": ""}
    real = evaluate.git

    def cases(seed):
        seeds.append(seed)
        rows = made([seed], {"current": 1, "word": 0}, errors=evaluate.score.ERRORS)
        return [r | {"steps": "0.0 SMELL_HEAT no"} for r in rows]

    def large(seed):
        rows = made([seed], {}, mixes=("mixed",), errors=(0.1,), arms=("word", "current", "product"))
        return [r | {"choice_ms": "3.0 5.0"} for r in rows]

    def outage(seed):
        row = {"stranded": 1, "wasted": 2, "extra_km": 3.0, "kept": 4, "late_plans": 0}
        row |= {"seed": seed, "scope": "feeder", "hours": 3}
        without = dict.fromkeys(("stranded_without_outage", "wasted_without_outage", "kept_without_outage"), 0)
        return [row | without | {"policy": p} for p in drivers.POLICIES]

    here = SimpleNamespace(
        get_context=lambda kind: SimpleNamespace(Pool=Here), active_children=list, TimeoutError=TimeoutError
    )
    monkeypatch.setattr(evaluate, "JOBS", {"cases": cases, "large": large, "drivers": outage})
    monkeypatch.setattr(evaluate, "multiprocessing", here)
    monkeypatch.setattr(evaluate, "git", lambda *a: clean["status"] if a[0] == "status" else real(*a))
    return seeds, clean


def start(out, seeds=NOW, *more):
    evaluate.main(["--seeds", seeds, "--out", str(out), *more])


def test_a_run_writes_every_file_with_its_origin(ran, tmp_path):
    start(tmp_path)
    assert sorted(ran[0]) == [5001, 5002, 5003]
    for name in evaluate.OUTPUTS:
        run = json.loads((tmp_path / name).read_text())["run"]
        assert run["seeds"] == NOW and run["failed"] == 0 and run["simulated"] and not run["development_only"]
        assert len(run["commit"]) == 40 and run["command"].endswith(f"--seeds {NOW} --out {tmp_path}")
        assert all(len(run["sha256"][x]) == 64 for x in ("rule", "beliefs", "world", "product", "fixed_order"))
        assert {"date", "machine", "seconds", "rule_committed"} <= run.keys()
    for name, arms in (("side.json", evaluate.score.ARMS), ("comparison.json", evaluate.score.PRIMARY)):
        counts = json.loads((tmp_path / name).read_text())["run"]["counts"]
        assert {c["arm"] for c in counts} == set(arms) and {c["drawn"] for c in counts} == {3}
    with gzip.open(tmp_path / "raw/cases.csv.gz", "rt") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 3 * 3 * (3 * 4 + 3) and "steps" not in rows[0]


def test_changes_that_are_not_committed_stop_it(ran, tmp_path):
    ran[1]["status"] = " M src/theek/brain/beliefs.yaml"
    with pytest.raises(SystemExit, match="not committed"):
        start(tmp_path)
    assert ran[0] == [] and not list(tmp_path.iterdir())


@pytest.mark.parametrize("name", [*evaluate.OUTPUTS, "raw/cases.csv.gz"])
def test_an_older_result_stops_it(ran, tmp_path, name):
    old = tmp_path / name
    old.parent.mkdir(exist_ok=True)
    old.write_text("old")
    with pytest.raises(SystemExit, match="not overwritten"):
        start(tmp_path)
    assert ran[0] == [] and old.read_text() == "old"


def test_a_failed_case_stops_it_and_the_next_start_goes_on(ran, tmp_path, monkeypatch):
    good = evaluate.JOBS["cases"]

    def bad(seed):
        if seed == 5002:
            raise ValueError("no such socket")
        return good(seed)

    monkeypatch.setitem(evaluate.JOBS, "cases", bad)
    with pytest.raises(RuntimeError, match="FAILED CASE: part cases, seed 5002"):
        start(tmp_path)
    assert not any((tmp_path / name).exists() for name in evaluate.OUTPUTS)
    assert not list(tmp_path.glob("parts/*/cases-5002*"))
    monkeypatch.setitem(evaluate.JOBS, "cases", good)
    for file in tmp_path.glob("parts/*/cases-5001.json"):
        file.write_text(json.dumps(json.loads(file.read_text()) | {"cpu_s": 1000}))  # it must be read, not made again
    before = len(ran[0])
    start(tmp_path)
    assert 5002 in ran[0][before:] and 5001 not in ran[0][before:]
    assert json.loads((tmp_path / "side.json").read_text())["run"]["cpu_seconds"] >= 1000


def killed(task):
    os._exit(9)


def test_a_process_that_is_killed_stops_it(monkeypatch, tmp_path):
    """In real processes. The pool alone would wait for ever."""
    monkeypatch.setattr(evaluate, "work", killed)
    with pytest.raises(RuntimeError, match="was killed"):
        evaluate.run_all([("cases", 5001, tmp_path / "x.json")], 1)


def test_code_that_changes_during_the_run_stops_it(ran, tmp_path, monkeypatch):
    good = evaluate.JOBS["cases"]

    def edits(seed):
        ran[1]["status"] = " M src/world/core.py"
        return good(seed)

    monkeypatch.setitem(evaluate.JOBS, "cases", edits)
    with pytest.raises(SystemExit, match="changed while the run"):
        start(tmp_path)
    assert not any((tmp_path / name).exists() for name in evaluate.OUTPUTS)


def test_development_seeds_and_published_ones_do_not_mix(ran, tmp_path):
    for seeds, more, why in (
        (NOW, ["--dev"], "--dev is for"), ("100001-100002", [], "are for development"),
        ("100000-100001", [], "are for development"), ("5-4", [], "needs a range"),
    ):  # fmt: skip
        with pytest.raises(SystemExit, match=why):
            start(tmp_path, seeds, *more)
    with pytest.raises(SystemExit, match="never writes to results"):
        start(evaluate.ROOT / "results/look", "100001-100002", "--dev")
    assert ran[0] == [] and not (evaluate.ROOT / "results/look").exists()
    ran[1]["status"] = " M tools/evaluate.py"
    start(tmp_path, "100001-100002", "--dev")
    run = json.loads((tmp_path / "side.json").read_text())["run"]
    assert run["development_only"] and run["tree"] == "dirty"
