"""A small scripted brain and ear, used only until theek.brain and theek.words exist. It follows the contracts,
but its choice is a fixed list, not a diagnosis."""

from dataclasses import dataclass, field, replace
from importlib.resources import files

import yaml

from theek.types import Choice, Claim, Line, Option, Proof, Reading, Status, Step


def read(report, now, rate):
    every = 30 if report.source == "sim" else 1
    if now - report.ts > 3 * every:
        return Reading(report.battery, Status.SILENT, report.ts, report.soc)
    if report.source != "sim":
        basis = "current" if report.mains and (report.current_a or 0) > 0 else "mains"
        return Reading(report.battery, Status.CHARGING if report.mains else Status.NONE, report.ts, report.soc, None, basis)
    if report.soc >= 0.95:
        return Reading(report.battery, Status.FULL, report.ts, report.soc)
    due = rate * (1 if report.soc <= 0.8 else 1 - 0.9 * (report.soc - 0.8) / 0.15)
    ratio = max(0.0, report.current_a or 0) / due
    status = Status.CHARGING if ratio >= 0.6 else Status.WEAK if ratio >= 0.1 else Status.NONE
    return Reading(report.battery, status, report.ts, report.soc, ratio)


def line(station, readings):
    n = {s: sum(r.status is s for r in readings) for s in Status}
    wanting = n[Status.CHARGING] + n[Status.WEAK] + n[Status.NONE]
    drawing = n[Status.CHARGING]
    working = station.sockets - max(0, min(station.sockets, wanting) - drawing)
    return Line(station.sockets, working, wanting, drawing, n[Status.FULL], n[Status.SILENT])


@dataclass(frozen=True)
class Belief:
    stopped: frozenset = frozenset()
    flowing: bool = False
    near_dark: bool = False
    where: dict = field(default_factory=dict)


def start(station, prior):
    return Belief()


def see(belief, readings, stopped, siblings):
    if siblings is not None:
        dark = [x.wanting > 0 and x.drawing == 0 for x in siblings]
        return replace(belief, near_dark=bool(dark) and all(dark))
    flowing = any(r.status is Status.CHARGING for r in readings) if readings else belief.flowing
    return replace(belief, stopped=frozenset(stopped), flowing=flowing)


def hear(belief, claim, reliability):
    if claim.kind == "where" and claim.socket:
        return replace(belief, where={**belief.where, claim.battery: claim.socket})
    return belief


def transition(belief, step):
    return belief


def choose(belief, line, history, catalogue, costs):
    done = {str(s) for s in [*history.steps, *history.refused]}
    plan = [Step("NEIGHBOURS")]
    if belief.near_dark:
        plan.append(Step("WAIT_POWER"))
    elif belief.stopped:
        plan.append(Step("SMELL_HEAT"))
        if not belief.flowing:
            plan.append(Step("RESET", ("main",)))
        for b in sorted(belief.stopped):
            plan.append(Step("WHERE", (b,)))
            if b in belief.where:
                socket = str(belief.where[b])
                plan += [Step("REPLUG", (socket,)), Step("POWER_CYCLE", (socket,))]
        plan.append(Step("DISPATCH", ("charger",)))
    else:
        plan.append(Step("VERIFY"))
    left = [s for s in plan if str(s) not in done] or [plan[-1]]
    options = tuple(Option(s, float(i + 1)) for i, s in enumerate(left))
    return Choice(left[0], options, f"Next: {left[0]}", f"अगला: {left[0]}")


def proof(affected, readings_since, socket_map):
    rows = []
    for place in affected:
        battery = next((b for b, p in socket_map.items() if p == place), None)
        seen = readings_since.get(battery, [])
        n = 0
        for r in reversed(seen):
            if r.status is not Status.CHARGING:
                break
            n += 1
        rows.append(Proof(place, battery, n, 3, n >= 3, seen[-1].basis if seen else "current"))
    return rows


def proven(rows):
    return bool(rows) and all(p.ok for p in rows)


def learn(prior, verified_cause):
    return [*(prior or []), verified_cause]


def learn_partner(reliability, was_right):
    return (reliability or 0) + (1 if was_right else -1)


def top(belief, n):
    if belief.near_dark:
        return [("GRID_CUT", 0.9), ("UNKNOWN", 0.1)][:n]
    if belief.stopped:
        return [("PLUG_LOOSE", 0.6), ("UNKNOWN", 0.4)][:n]
    return [("NONE", 0.9), ("UNKNOWN", 0.1)][:n]


@dataclass(frozen=True)
class Said:
    hi: str
    en: str
    clips: tuple


def catalogue():
    rows = yaml.safe_load(files("theek").joinpath("catalogue.yaml").read_text("utf-8"))["steps"]
    return {name: {"tap": [], **row} for name, row in rows.items()}


def say(step):
    return Said(f"कीजिए {step}", f"Please {step}", (step.action.lower(),))


def phrase(key, **values):
    return Said(f"वाक्य {key}", f"Phrase {key} {values}", (key,))


def from_tap(tap, open_step=None):
    if tap == "hazard" or (tap == "yes" and str(open_step) == "SMELL_HEAT"):
        return Claim("hazard", tap)
    if tap in ("yes", "no"):
        return Claim("answer", tap)
    if tap in ("done", "cannot", "fixed"):
        return Claim(tap)
    return Claim("where", None, int(tap)) if tap.isdigit() else Claim("unknown", tap)


def understand(text, lang="hi", open_step=None):
    words = text.lower()
    if any(w in words for w in ("smoke", "dhua", "धुआँ")):
        return [Claim("hazard", text)]
    if "theek" in words or "ठीक" in words:
        return [Claim("fixed")]
    if words in ("yes", "no"):
        return [Claim("answer", words)]
    return [Claim("unknown", text, confidence=0.0)]
