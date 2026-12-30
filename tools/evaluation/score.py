"""From raw rows to the tables of results/. One row is one case in one arm."""

from collections.abc import Sequence

import numpy as np

from world import FAULTS

from .shop import MOVED_EVERY, TECHNICIAN

DRAWS = 10_000
SEED = 20261230  # of the bootstrap
SURE = 0.8
ERRORS = (0.0, 0.1, 0.2, 0.3)
SIDE_ERROR = 0.1
MIXES = ("mixed", "power", "hardware")
ARMS = ("word", "current", "product", "checklist", "technician")
PRIMARY = ("word", "current", "word_told")


def intervals(columns: Sequence[Sequence[float]]) -> list[dict]:
    """Mean and 95 percent interval of each column. Row i of all columns is one seed: they are drawn together."""
    data = np.asarray(columns, float).T
    n, rng, means = len(data), np.random.default_rng(SEED), []
    if not n:
        raise ValueError("no opened case to score")
    for _ in range(DRAWS // 1000):
        means.append(rng.multinomial(n, np.full(n, 1 / n), size=1000) @ data / n)
    lo, hi = np.percentile(np.concatenate(means), [2.5, 97.5], axis=0)
    return [
        {"share": round(m, 5), "lo": round(a, 5), "hi": round(b, 5)}
        for m, a, b in zip(data.mean(axis=0).tolist(), lo.tolist(), hi.tolist(), strict=True)
    ]


def says(diff: dict) -> str:
    if diff["lo"] <= 0 <= diff["hi"]:
        return "no difference shown"
    return "current is better" if diff["lo"] > 0 else "word is better"


def pick(rows: list[dict], **want: object) -> list[dict]:
    """The opened cases of one arm in order of their seeds."""
    found = [r for r in rows if r["opened"] and all(r[k] == v for k, v in want.items())]
    return sorted(found, key=lambda r: (r["mix"], r["seed"]))


def point(rows: list[dict], mix: str, error: float, arms: Sequence[str] = PRIMARY) -> dict:
    by_arm = {arm: pick(rows, mix=mix, error=error, arm=arm) for arm in arms}
    if len({tuple(r["seed"] for r in x) for x in by_arm.values()}) != 1:
        raise ValueError(f"{mix}, {error}: the arms did not open the same cases")
    shares = {arm: [float(r["right"]) for r in x] for arm, x in by_arm.items()}
    gains = {f"over {arm}": [y - x for x, y in zip(shares[arm], shares["current"], strict=True)] for arm in arms}
    found = dict(zip((*shares, *gains), intervals([*shares.values(), *gains.values()]), strict=True))
    word, current, diff = found["word"], found["current"], found["over word"]
    beside = {name: [value(by_arm["word"]), value(by_arm["current"])] for name, _, _, value in MEASURES}
    out = {"error": error, "word": word, "current": current, "diff": diff, "says": says(diff)}
    if "word_told" in arms:
        out |= {"told": found["word_told"], "diff_told": found["over word_told"]}
        out["says_told"] = says(out["diff_told"])
    dead = [[float(r["closed_dead"] > 0) for r in by_arm[arm]] for arm in ("word", "current")]
    spared = [x - y for x, y in zip(*dead, strict=True)]
    out["closed_dead"] = dict(zip(("word", "current", "diff"), intervals([*dead, spared]), strict=True))
    out["closed_dead"]["says"] = says(out["closed_dead"]["diff"])
    return out | {"opened": len(by_arm["word"]), "beside": beside}


def comparison(rows: list[dict], cases: int, errors: Sequence[float] = ERRORS) -> dict:
    mixes = sorted({r["mix"] for r in rows}, key=MIXES.index)
    found = [{"mix": m, "points": [point(rows, m, e) for e in errors]} for m in mixes]
    won = [m["mix"] for m in found for p in m["points"] if p["error"] == SIDE_ERROR and p["diff"]["lo"] > 0]
    return {"cases": cases, "mixes": found, "headline_holds": len(won) >= 2, "won_at_10_percent": won}


# The measures beside the primary one. Each takes the rows of one arm in one mix; None: this arm has no such thing.


def mean(rows: list[dict], key: str, digits: int = 1, scale: float = 1, tail: str = "") -> float | None:
    values = [v for r in rows if (v := r.get(key + tail, r[key])) is not None]
    return round(sum(values) / len(values) * scale, digits) if values else None


def sure(rows: list[dict]) -> float | None:
    """Sealed faults given a known cause with more than 0.8."""
    sealed = [r for r in rows if r["sealed"] and r["known"] is not None]
    return round(100 * sum(r["known"] > SURE for r in sealed) / len(sealed), 1) if sealed else None


MEASURES = (
    ("Right cause at the end", "%", "high", lambda rows: mean(rows, "right", scale=100)),
    ("Minutes to the last correct belief, if it ends right", "", "low", lambda rows: mean(rows, "right_since_min")),
    ("Cases closed while a socket was still dead", "%", "low",
     lambda rows: round(100 * sum(r["closed_dead"] > 0 for r in rows) / len(rows), 1)),
    ("Technician visits per case", "", "low", lambda rows: mean(rows, "visits", 2)),
    ("Socket-minutes lost per case", "min", "low", lambda rows: mean(rows, "lost")),
    ("Unsafe steps sent, in all cases", "", "low", lambda rows: sum(r["unsafe"] for r in rows)),
    ("Sealed faults given a known cause above 0.8", "%", "low", sure),
)  # fmt: skip


def table(rows: list[dict], mix: str, arms: Sequence[str]) -> dict:
    by_arm = [pick(rows, mix=mix, error=SIDE_ERROR, arm=arm) for arm in arms]
    if len({tuple(r["seed"] for r in x) for x in by_arm}) != 1:
        raise ValueError(f"{mix}: the arms do not have the same cases")
    found = [
        {"measure": name, "unit": unit, "better": better, "values": [value(x) for x in by_arm]}
        for name, unit, better, value in MEASURES
    ]
    ended_right = [sum(r["right_since_min"] is not None for r in x) for x in by_arm]
    return {
        "mix": mix, "error": SIDE_ERROR, "arms": list(arms), "rows": found, "opened": len(by_arm[0]),
        "sealed": sum(r["sealed"] for r in by_arm[0]), "ended_right": ended_right,
    }  # fmt: skip


def sensitivity(rows: list[dict], mix: str, arms: Sequence[str]) -> list[dict]:
    """What depends on the technician, with his numbers halved and doubled. Every fourth seed, in all three lines."""
    rows, out = [r for r in rows if r["seed"] % MOVED_EVERY == 0], []
    for setting, (minutes, fails_named, fails) in TECHNICIAN.items():
        tail = "" if setting == "base" else f"_{setting}"  # missing where nobody was sent: nothing changes
        by_arm = [pick(rows, mix=mix, error=SIDE_ERROR, arm=arm) for arm in arms]
        out.append({
            "mix": mix, "technician": setting, "minutes": minutes, "fails_if_named": fails_named, "fails_if_not": fails,
            "arms": list(arms), "opened": len(by_arm[0]),
            "socket_minutes_lost": [mean(x, "lost", 1, tail=tail) for x in by_arm],
            "visits": [mean(x, "visits", 2, tail=tail) for x in by_arm],
            "right_cause_percent": [mean(x, "right", scale=100, tail=tail) for x in by_arm],
        })  # fmt: skip
    return out


def one_by_one(rows: list[dict], arms: Sequence[str]) -> list[dict]:
    """Every sealed fault, all mixes together."""
    out = []
    for name in (n for n, f in FAULTS.items() if f.sealed):
        of = [r for r in rows if r["truth"].partition(":")[0] == name]
        by_arm = [pick(of, error=SIDE_ERROR, arm=arm) for arm in arms]
        out.append({
            "fault": name, "cases": len(by_arm[0]), "arms": list(arms),
            "named_unknown": [sum(r["cause"] == "UNKNOWN" for r in x) if x and x[0]["cause"] else None for x in by_arm],
            "known_above_0.8": [
                sum((r["known"] or 0) > SURE for r in x) if any(r["known"] is not None for r in x) else None
                for x in by_arm
            ],
        })  # fmt: skip
    return out


def side(rows: list[dict], arms: Sequence[str] = ARMS) -> dict:
    mixes = sorted({r["mix"] for r in rows}, key=MIXES.index)
    tables = [table(rows, m, arms) for m in mixes]
    lost = []
    for t in tables if {"product", "checklist"} <= set(arms) else ():
        values = next(r["values"] for r in t["rows"] if r["measure"].startswith("Socket-minutes"))
        if values[arms.index("product")] > values[arms.index("checklist")]:
            lost.append(t["mix"])
    return {
        "tables": tables, "product_loses_more_socket_minutes_than_checklist_in": lost,
        "sensitivity": [s for m in mixes for s in sensitivity(rows, m, arms)], "sealed": one_by_one(rows, arms),
    }  # fmt: skip


def counts(rows: list[dict]) -> list[dict]:
    """Cases drawn, opened and not opened, for each mix, partner error and arm."""
    found: dict[tuple, list[int]] = {}
    for r in rows:
        n = found.setdefault((r["mix"], r["error"], r["arm"]), [0, 0])
        n[0] += 1
        n[1] += r["opened"]
    return [
        {"mix": m, "error": e, "arm": a, "drawn": n, "opened": k, "not_opened": n - k}
        for (m, e, a), (n, k) in sorted(found.items())
    ]


def large(rows: list[dict], cases: int) -> dict:
    ms = [float(x) for r in rows for x in r.get("choice_ms", "").split()]
    middle, most, worst = np.percentile(ms, [50, 95, 100]).tolist()
    return {
        "sockets": 40, "rows": 5, "cases": cases, "primary": point(rows, "mixed", SIDE_ERROR, ("word", "current")),
        "table": table(rows, "mixed", ("word", "current", "product")),
        "one_choice_cpu_ms": {
            "median": round(middle, 1), "p95": round(most, 1), "max": round(worst, 1), "choices": len(ms)
        },
    }  # fmt: skip
