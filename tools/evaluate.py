"""Measures Theek against the hidden world. The rule: docs/EVALUATION.md. How it is read: tools/evaluation/__init__.py.

    uv run python tools/evaluate.py --seeds 1-1000 --out results/
    uv run python tools/evaluate.py --seeds 100001-100200 --out /tmp/look --dev

A run that stops can be started again with the same command: finished seeds of the same code are kept in <out>/parts.
"""

import argparse
import csv
import gzip
import hashlib
import json
import multiprocessing
import os
import platform
import shlex
import subprocess
import sys
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

from evaluation import drivers, runs, score

import theek

ROOT = Path(__file__).parents[1]
DEV_FROM = 100_001
RULE = "docs/EVALUATION.md"
OUTPUTS = ("comparison.json", "side.json", "drivers.json", "large.json")
RAW = ("cases", "drivers", "large")
LARGE_CASES = 300
JOBS = {
    "cases": runs.seed_rows,
    "large": runs.large_rows,
    "drivers": drivers.seed_rows,
}


def git(*args: str, root: Path = ROOT) -> str:
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout.strip()


def digest(*paths: Path) -> str:
    """One SHA-256 over the names and contents of these files and folders."""
    total = hashlib.sha256()
    for path in paths:
        files = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file())
        if not files:
            raise SystemExit(f"nothing to hash in {path}")
        for f in files:
            if "__pycache__" not in f.parts and "static" not in f.parts:
                total.update(f"{f.relative_to(path.parent)}\0".encode() + f.read_bytes() + b"\0")
    return total.hexdigest()


def origin() -> dict:
    """What this run is made of: read again after the run, it must not have changed."""
    product = Path(theek.__file__).parent
    return {
        "commit": git("rev-parse", "HEAD"),
        "tree": "dirty" if git("status", "--porcelain") else "clean",
        "rule_committed": git("log", "-1", "--format=%cI", "--", RULE),
        "sha256": {
            "rule": digest(ROOT / RULE),
            "beliefs": digest(product / "brain/beliefs.yaml"),
            "fixed_order": digest(ROOT / "docs/spec/fixed_order.yaml"),
            "product": digest(product),
            "world": digest(ROOT / "src/world"),
            "evaluation": digest(ROOT / "tools/evaluate.py", ROOT / "tools/evaluation"),
        },
    }


def check(first: int, last: int, out: Path, dev: bool, source: dict) -> None:
    """A published run is made once, from committed code, and never over an older one."""
    if last < first or first < 1:
        raise SystemExit("--seeds needs a range such as 1-1000")
    if dev and (first < DEV_FROM or out.resolve().is_relative_to(ROOT / "results")):
        raise SystemExit(f"--dev is for seeds from {DEV_FROM} on, and never writes to results/")
    if not dev:
        if last >= DEV_FROM:
            raise SystemExit(f"seeds from {DEV_FROM} on are for development: add --dev")
        if source["tree"] != "clean":
            raise SystemExit("the tree has changes that are not committed: a published run needs a commit")
        if not Path(theek.__file__).is_relative_to(ROOT):
            raise SystemExit(f"theek comes from {theek.__file__}, not from this repository")
        if datetime.fromisoformat(source["rule_committed"]) > datetime.now(UTC):
            raise SystemExit("the rule must be older than the run")
    old = [str(p) for p in (*(out / x for x in OUTPUTS), *(out / f"raw/{x}.csv.gz" for x in RAW)) if p.exists()]
    if old:
        raise SystemExit(f"these results exist and are not overwritten: {', '.join(old)}")


def work(task: tuple[str, int, Path]) -> tuple[str, int]:
    """One seed of one part. A case that fails stops the run: it is neither a wrong answer nor left out."""
    part, seed, file = task
    began = time.process_time()
    try:
        rows = JOBS[part](seed)
    except Exception as error:
        raise RuntimeError(f"FAILED CASE: part {part}, seed {seed}: {error!r}") from error
    half = file.with_suffix(".tmp")
    half.write_text(json.dumps({"cpu_s": time.process_time() - began, "rows": rows}))
    half.rename(file)
    return part, seed


def finished(pool, todo: list[tuple[str, int, Path]]) -> Iterator[tuple[str, int]]:
    """A pool waits for ever for a process that was killed, for example for want of memory. So we look at them."""
    workers, found = set(multiprocessing.active_children()), pool.imap_unordered(work, todo)
    for _ in todo:
        while True:
            try:
                yield found.next(timeout=2)
                break
            except multiprocessing.TimeoutError:
                if set(multiprocessing.active_children()) != workers:
                    raise RuntimeError("a process of the run was killed: start again with the same command") from None


def run_all(tasks: list[tuple[str, int, Path]], processes: int) -> None:
    began, todo = time.time(), [t for t in tasks if not t[2].exists()]
    print(f"{len(tasks)} seeds to run, {len(tasks) - len(todo)} of them are finished", flush=True)
    with multiprocessing.get_context("spawn").Pool(processes) as pool:
        for n, _ in enumerate(finished(pool, todo), 1):
            if n % 10 == 0 or n == len(todo):
                left = (time.time() - began) / n * (len(todo) - n) / 60
                print(f"{n}/{len(todo)} seeds, about {left:.0f} minutes left", flush=True)
        pool.close()
        pool.join()  # nothing of this run lives on after it


def write_raw(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    names = list(dict.fromkeys(k for r in rows for k in r))
    with path.open("wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0) as z:
        lines = csv.DictWriter(_Text(z), names, lineterminator="\n")
        lines.writeheader()
        lines.writerows(rows)


class _Text:
    def __init__(self, raw: gzip.GzipFile):
        self.raw = raw

    def write(self, text: str) -> None:
        self.raw.write(text.encode())


def main(argv: list[str] | None = None) -> None:
    args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    args.add_argument("--seeds", required=True, help="for example 1-1000")
    args.add_argument("--out", required=True, type=Path)
    args.add_argument("--dev", action="store_true", help=f"seeds from {DEV_FROM} on, any tree, not into results/")
    a = args.parse_args(argv)
    first, _, last = a.seeds.partition("-")
    first, last = int(first), int(last or first)
    source, began, start = origin(), time.time(), datetime.now(UTC)
    check(first, last, a.out, a.dev, source)

    seeds = {
        "cases": range(first, last + 1),
        "large": range(first, min(last, first + LARGE_CASES - 1) + 1),
        "drivers": range(first, min(last, first + drivers.SEEDS - 1) + 1),
    }
    code = hashlib.sha256(json.dumps(source, sort_keys=True).encode()).hexdigest()[:12]
    parts = a.out / "parts" / f"{source['commit'][:12]}-{code}"
    parts.mkdir(parents=True, exist_ok=True)
    (a.out / "parts/.gitignore").write_text("*\n")
    tasks = [(part, seed, parts / f"{part}-{seed}.json") for part, some in seeds.items() for seed in some]
    run_all(tasks, max(1, (os.cpu_count() or 1) - 2))

    if origin() != source:
        raise SystemExit("the code changed while the run went on: nothing is written")
    done = {part: [json.loads(f.read_text()) for p, _, f in tasks if p == part] for part in seeds}
    rows = {part: [r for x in found for r in x["rows"]] for part, found in done.items()}
    head = {
        "simulated": True, "development_only": a.dev, **source,
        "command": shlex.join(["uv", "run", "python", "tools/evaluate.py", *(argv or sys.argv[1:])]),
        "date": start.isoformat(timespec="seconds"),
        "machine": f"{platform.platform()}, {os.cpu_count()} threads, Python {platform.python_version()}",
        "seconds": round(time.time() - began),
        "bootstrap": {"draws": score.DRAWS, "seed": score.SEED, "over": "seeds, paired"},
    }  # fmt: skip

    def about(part: str, **more: object) -> dict:
        some = seeds[part]
        cpu = round(sum(x["cpu_s"] for x in done[part]))
        return {"run": {**head, "seeds": f"{some[0]}-{some[-1]}", "cpu_seconds": cpu, "failed": 0, **more}}

    main, side = ([r for r in rows["cases"] if r["arm"] in arms] for arms in (score.PRIMARY, score.ARMS))
    large = rows["large"]
    results = {
        "comparison.json": score.comparison(main, len(seeds["cases"])) | about("cases", counts=score.counts(main)),
        "side.json": score.side(side) | about("cases", counts=score.counts(side)),
        "large.json": score.large(large, len(seeds["large"])) | about("large", counts=score.counts(large)),
        "drivers.json": drivers.summary(rows["drivers"]) | about("drivers"),
    }
    for part in RAW:
        for r in () if a.dev else rows[part]:
            r.pop("steps", None)  # single cases are read in development
        write_raw(a.out / f"raw/{part}.csv.gz", rows[part])
    for name, content in results.items():
        (a.out / name).write_text(json.dumps(content, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"written to {a.out} after {head['seconds']} seconds")


if __name__ == "__main__":
    main()
