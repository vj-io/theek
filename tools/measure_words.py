"""Score the speech rules on sentences written by people who never saw the rules (docs/EVALUATION.md).

    uv run python tools/measure_words.py tests/utterances.yaml results/words-practice.json [--show]

A sentence counts as danger if any claim says so; otherwise the first claim counts. Right: kind, value, socket and
battery agree. Unknown: the rules gave up, so the question is asked again with buttons. Wrong: anything else.
"""

import argparse
import hashlib
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

import yaml

from theek.types import Claim, Step
from theek.words import understand

ROOT = Path(__file__).parents[1]
LANG = {"deva": "hi", "latin": "hi", "en": "en", "mix": "hi"}


def step(name: str) -> Step | None:
    return None if name == "none" else Step(name.split(":")[0], tuple(name.split(":")[1:]))


def decisive(claims: list[Claim]) -> Claim:
    return next((c for c in claims if c.kind == "hazard"), claims[0] if claims else Claim("unknown"))


def verdict(want: dict, got: Claim) -> str:
    if got.kind == "unknown" and want["kind"] != "unknown":
        return "unknown"
    same = got.kind == want["kind"] and (want["kind"] != "answer" or got.value == want["value"])
    if want["kind"] == "where":
        same = same and got.socket == want["socket"]
        if "battery" in want and got.battery:
            same = same and int(re.sub(r"\D", "", str(got.battery))[-2:]) == int(want["battery"])
    return "right" if same else "wrong"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("sentences", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--show", action="store_true", help="print every sentence that was not understood right")
    a = p.parse_args()
    rows = []
    for u in yaml.safe_load(a.sentences.read_text()):
        got = decisive(understand(u["text"], LANG[u["form"]], step(u["asked"])))
        rows.append(u | {"got": got, "verdict": verdict(u["want"], got)})
    danger = [r for r in rows if r["want"]["kind"] == "hazard"]
    calm = [r for r in rows if r["want"]["kind"] != "hazard"]
    by = {f: dict(Counter(r["verdict"] for r in rows if r["form"] == f)) for f in LANG}
    out = {
        "what": "speech rules on text written blind; typed sentences, not recorded speech",
        "set_sha256": hashlib.sha256(a.sentences.read_bytes()).hexdigest(),
        "rules_commit": subprocess.run(
            ["git", "log", "-1", "--format=%h", "--", "src/theek/words.py"], cwd=ROOT, capture_output=True, text=True
        ).stdout.strip(),
        "sentences": len(rows),
        "by_form": by,
        "all": dict(Counter(r["verdict"] for r in rows)),
        "danger": {"sentences": len(danger), "missed": sum(r["got"].kind != "hazard" for r in danger)},
        "false_alarm": {"sentences": len(calm), "raised": sum(r["got"].kind == "hazard" for r in calm)},
    }
    print(json.dumps(out, indent=1, ensure_ascii=False))
    if a.show:
        for r in rows:
            if r["verdict"] != "right":
                g = r["got"]
                print(
                    r["verdict"],
                    r["id"],
                    r["asked"],
                    "|",
                    r["text"],
                    "| want",
                    r["want"],
                    "| got",
                    g.kind,
                    g.value,
                    g.socket,
                )
    a.out.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
