"""The full product once more on the seeds of the published run, after a fix. Why: docs/EVALUATION.md.

    uv run python tools/evaluate_again.py --seeds 1-500 --out results/

It writes product-after-fix.json: the published numbers of the product beside the new ones. Nothing else is touched.
"""

import argparse
import json
import shlex
import sys
import time
from pathlib import Path

import evaluate
from evaluation import runs, score

ARMS, SIDE = ("product",), (score.SIDE_ERROR,)
evaluate.JOBS |= {  # here, and not in main(): every process of the pool reads this file again
    "again": lambda seed: runs.seed_rows(seed, errors=SIDE, use=ARMS, moved_every=0),
    "again-large": lambda seed: runs.seed_rows(seed, ("mixed",), runs.LARGE, SIDE, ARMS, moved_every=0),
}


def beside(old: dict, new: dict) -> dict:
    """One mix: every measure of the product, published and after the fix."""
    i = old["arms"].index("product")
    if old["opened"] != new["opened"]:
        raise SystemExit(f"{old['mix']}: not the same cases, {old['opened']} and {new['opened']}")
    rows = [
        {k: a[k] for k in ("measure", "unit", "better")} | {"published": a["values"][i], "after_fix": b["values"][0]}
        for a, b in zip(old["rows"], new["rows"], strict=True)
    ]
    return {"mix": old["mix"], "opened": old["opened"], "rows": rows}


def main() -> None:
    args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    args.add_argument("--seeds", required=True)
    args.add_argument("--out", required=True, type=Path)
    a = args.parse_args()
    first, last = map(int, a.seeds.split("-"))
    out, source, began = a.out / "product-after-fix.json", evaluate.origin(), time.time()
    if out.exists() or source["tree"] != "clean":
        raise SystemExit("this result exists already, or the tree has changes that are not committed")
    large_last = min(last, first + evaluate.LARGE_CASES - 1)
    seeds = {"again": range(first, last + 1), "again-large": range(first, large_last + 1)}
    parts = a.out / "parts" / f"again-{source['commit'][:12]}"
    parts.mkdir(parents=True, exist_ok=True)
    tasks = [(part, seed, parts / f"{part}-{seed}.json") for part, some in seeds.items() for seed in some]
    evaluate.run_all(tasks, max(1, (evaluate.os.cpu_count() or 1) - 2))
    if evaluate.origin() != source:
        raise SystemExit("the code changed while the run went on: nothing is written")

    done = {part: [json.loads(f.read_text()) for p, _, f in tasks if p == part] for part in seeds}
    rows = {part: [r for x in found for r in x["rows"]] for part, found in done.items()}
    old = {name: json.loads((a.out / name).read_text()) for name in ("side.json", "large.json")}
    for name, x in old.items():
        same = [k for k in ("world", "beliefs", "evaluation") if x["run"]["sha256"][k] == source["sha256"][k]]
        if len(same) < 3 or x["run"]["seeds"] != f"{first}-{last if name == 'side.json' else large_last}":
            raise SystemExit(f"{name} was made from other seeds, another world, other beliefs or other scoring")
    evaluate.write_raw(a.out / "raw/product-after-fix.csv.gz", rows["again"] + rows["again-large"])
    result = {
        "tables": [beside(t, score.table(rows["again"], t["mix"], ARMS)) for t in old["side.json"]["tables"]],
        "large": beside(old["large.json"]["table"], score.table(rows["again-large"], "mixed", ARMS)),
        "run": {
            "simulated": True, **source, "command": shlex.join(["uv", "run", "python", *sys.argv]),
            "seeds": a.seeds, "seconds": round(time.time() - began), "failed": 0,
            "published_commit": old["side.json"]["run"]["commit"], "counts": score.counts(rows["again"]),
        },
    }  # fmt: skip
    out.write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"written to {out} after {result['run']['seconds']} seconds")


if __name__ == "__main__":
    main()
