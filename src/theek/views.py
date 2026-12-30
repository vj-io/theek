"""What each role may see. Every view is built up from named fields; nothing is ever copied and then stripped."""

from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from theek.brain import top
from theek.engine import ALARM_S, ASK_S, VISIT_MIN, Case, Engine, Open, Site
from theek.texts import PART_HI, Refused, cause_words, cure_words, join, reply
from theek.words import phrase, say

MEASURE_S = 90  # three reports
SHORT_TRACE = 20
LONG_TRACE = 200
TECHNICIAN_SEES = ("saw", "asked", "heard", "measured", "sent", "closed", "reopened")
PARTNER_SEES = ("saw", "heard", "measured", "sent", "closed", "reopened")
SHELF = {"id": "shelf", "hi": "रैक पर रखी है", "en": "On the shelf"}  # WHERE needs it: not every battery is plugged in


def iso(ts: float | None) -> str | None:
    return None if ts is None else datetime.fromtimestamp(ts, UTC).isoformat(timespec="milliseconds")


def status(site: Site) -> str:
    case, line = site.case, site.line
    if case and case.state == "hazard":
        return "hazard"
    if case and case.state == "waiting_power":
        return "dark"
    if site.dark:
        return "down"
    return "smaller" if line.shortfall or site.retired else "ok"


def line(site: Site) -> dict[str, int]:
    x = site.line
    return {"working": x.working, "sockets": x.sockets, "wanting": x.wanting, "drawing": x.drawing, "full": x.full,
            "held": x.held, "silent": x.silent}


def step(engine: Engine, case: Case | None) -> dict[str, Any] | None:
    """The step that is with the partner now. In danger it is the stop script and nothing else."""
    if case is None:
        return None
    if case.state == "hazard":
        stop = reply("danger")
        return {"id": case.stop_id, "action": "STOP", "args": [], "say_hi": stop.hi, "say_en": stop.en,
                "clips": stop.clips, "tap": [], "asked_at": iso(case.stop_at), "waits_for": "word",
                "seconds_left": None}
    out = case.shown
    if out is None:
        return None
    said = say(out.step)
    if out.heard:
        said = phrase("heard_danger", heard=out.heard)
    elif out.again:
        said = join(phrase("repeat_request"), said)
    return {
        "id": out.id, "action": out.step.action, "args": list(out.step.args), "say_hi": said.hi,
        "say_en": said.en, "clips": said.clips,
        "tap": [*engine.catalogue[out.step.action]["tap"], *([SHELF] if out.step.action == "WHERE" else [])],
        "asked_at": iso(out.asked), "waits_for": out.waits_for, "seconds_left": _seconds_left(engine, out),
        **({"heard": out.heard} if out.heard else {}),
    }


def _seconds_left(engine: Engine, out: Open) -> int:
    if out.done is None:
        end = out.quiet + (ALARM_S if out.heard else ASK_S + out.slow)
    else:
        end = out.done + MEASURE_S + out.slow
    return max(0, round(end - engine.clock))


def technician(engine: Engine, case: Case) -> dict[str, Any] | None:
    t = case.technician
    if t is None:
        return None
    en, hi = brief(case)
    eta = max(0, round(VISIT_MIN - (engine.clock - t["sent"]) / 60)) if t["state"] == "sent" else None
    return {"state": t["state"], "part": t["part"], "brief": en, "brief_hi": hi, "eta_min": eta}


def brief(case: Case) -> tuple[str, str]:
    likely = [(*cause_words(b["cause"]), f"{b['p']:.0%}") for b in (case.trace[-1]["belief"][:2] if case.trace else [])]
    failed = [cure_words(step) for step in case.history.failed[-5:]]
    down = case.belief.hit | case.out  # not every unproven socket is broken: some have only had no battery yet
    unproven = ", ".join(str(p.socket) for p in case.proof if not p.ok and p.socket in down)
    still = (f"No current yet at socket: {unproven}. ", f"इन सॉकेट में करंट नहीं: {unproven}। ") if unproven else ("", "")
    part = case.technician["part"]
    return (
        f"Likely: {'; '.join(f'{en} ({p})' for en, _, p in likely) or '-'}. "
        f"Tried without current: {'; '.join(en for en, _ in failed) or 'nothing'}. "
        f"{still[0]}Bring: {part}.",
        f"संभावित कारण: {'; '.join(f'{hi} ({p})' for _, hi, p in likely) or '-'}। "
        f"आज़माया, करंट नहीं आया: {'; '.join(hi for _, hi in failed) or 'कुछ नहीं'}। "
        f"{still[1]}साथ लाएँ: {PART_HI.get(part, part)}।",
    )


def case_view(engine: Engine, case: Case) -> dict[str, Any]:
    """What everybody may see who has to do with this case at all."""
    site = engine.sites[case.station]
    return {
        "id": case.id, "station": case.station, "opened": iso(case.opened), "state": case.state,
        "opened_by": case.opened_by, "affected": sorted(case.belief.hit | case.out), "belief": [],
        "unknown_p": None, "step": step(engine, case), "trace": [], "proof": [asdict(p) for p in case.proof],
        "retired": sorted(site.retired), "technician": technician(engine, case), "line": line(site),
        "reliability": None,
    }


def rows(case: Case, kinds: tuple[str, ...] | None, number: int) -> list[dict[str, Any]]:
    """The last rows of these kinds without what stood behind them, or of all kinds with it."""
    shown = [row for row in case.trace if kinds is None or row["kind"] in kinds]
    return [row | {"ts": iso(row["ts"])} | ({} if kinds is None else {"belief": [], "options": []})
            for row in shown[-number:]]


def ranked(case: Case) -> dict[str, Any]:
    return {"belief": [{"cause": c, "p": round(p, 4)} for c, p in top(case.belief, 5)],
            "unknown_p": round(case.belief.chance("UNKNOWN", active=False), 4)}


def reliability(site: Site) -> float:
    """Share of his judged statements that were right, starting from one right and one wrong."""
    return round((site.right + 1) / (site.judged + 2), 3)


def driver(d: Any) -> dict[str, Any]:
    return {"id": d.id, "lat": d.lat, "lon": d.lon, "heading": d.heading, "range_km": d.range_km, "eta_min": d.eta_min,
            "needs": d.needs, "decision": d.decision}


def station(s: Site) -> dict[str, Any]:
    return {"id": s.station.id, "name": s.station.name, "lat": s.station.lat, "lon": s.station.lon,
            "feeder": s.station.feeder, "line": line(s), "status": status(s), "case": s.case.id if s.case else None}


def control(engine: Engine) -> dict[str, Any]:
    return {
        "stations": [station(s) for s in engine.sites.values()],
        "cases": [
            case_view(engine, c) | ranked(c)
            | {"trace": rows(c, None, LONG_TRACE), "reliability": reliability(engine.sites[c.station])}
            for c in engine.cases
        ],
        "drivers": [driver(d) for d in engine.drivers.known.values()],
        "learned": {
            "mix": [{"cause": c, "n": n} for c, n in engine.mix.most_common()],
            "partners": [{"station": s.station.id, "right": s.right, "asked": s.judged}
                         for s in engine.sites.values() if s.judged],
        },
        "score": {k: engine.drivers.score[k] for k in ("arrived_ok", "wasted", "stranded")},
        "dropped": dict(engine.dropped),
    }


def partner(engine: Engine, site: Site) -> dict[str, Any]:
    """His station, its line, his step and the short trace. Not: beliefs, options, refusals, how far we trust him."""
    case = site.case
    if case is None:
        return {"stations": [station(site)]}
    seen = case_view(engine, case) | {"trace": rows(case, PARTNER_SEES, SHORT_TRACE)}
    if case.technician:  # who comes and when, not the brief
        seen["technician"] |= {"part": "", "brief": "", "brief_hi": ""}
    return {"stations": [station(site)], "cases": [seen]}


def briefs(engine: Engine) -> dict[str, Any]:
    """Cases with a visit: where, what is likely, what was tried and what is not proven."""
    cases = [c for c in engine.cases if c.technician]
    return {
        "stations": [station(engine.sites[name]) for name in dict.fromkeys(c.station for c in cases)],
        "cases": [case_view(engine, c) | ranked(c) | {"trace": rows(c, TECHNICIAN_SEES, LONG_TRACE)} for c in cases],
    }


def view(engine: Engine, code: str, speed: float, role: str, name: str | None) -> dict[str, Any]:
    """The whole state one role may see. `name` is the station of a partner or the code of a driver.

    Every role gets the same shape. What it may not see is empty.
    """
    state = {
        "v": engine.v, "room": code, "clock": iso(engine.clock), "speed": speed, "stations": [], "cases": [],
        "drivers": [], "learned": {"mix": [], "partners": []}, "score": {"arrived_ok": 0, "wasted": 0, "stranded": 0},
    }
    if role == "control":
        return state | control(engine)
    if role == "partner":
        return state | partner(engine, engine.site(name or next(iter(engine.sites))))
    if role == "dock" and len(engine.sites) == 1:  # a socket on the table: its page shows the partner's step
        return state | partner(engine, next(iter(engine.sites.values())))
    if role == "technician":
        return state | briefs(engine)
    if role == "driver":
        d = engine.drivers.known.get(name or "")
        if d is None:
            raise Refused(404, "not_found")
        return state | {"drivers": [driver(d)]}
    return state
