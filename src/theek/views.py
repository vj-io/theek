"""What each role may see. Every view is built up from named fields; nothing is ever copied and then stripped."""

from datetime import UTC, datetime
from typing import Any

from theek.brain import top
from theek.engine import ALARM_S, ASK_S, COOL_S, VISIT_MIN, Case, Engine, Open, Site
from theek.texts import PART_HI, Refused, join, reply
from theek.words import phrase, say

MEASURE_S = 90  # three reports
SHORT_TRACE = 6
LONG_TRACE = 200
ALWAYS = [
    {"id": "done", "hi": "हो गया", "en": "Done"},
    {"id": "cannot", "hi": "मुझसे नहीं होगा", "en": "I cannot"},
    {"id": "fixed", "hi": "ठीक हो गया", "en": "It is fixed"},
    {"id": "hazard", "hi": "खतरा है", "en": "Danger"},
]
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
        return {"id": f"{case.id}-stop", "action": "STOP", "args": [], "say_hi": stop.hi, "say_en": stop.en,
                "clips": stop.clips, "tap": [], "asked_at": iso(engine.clock), "waits_for": "word",
                "seconds_left": None}
    out = case.shown
    if out is None:
        return None
    said = say(out.step)
    if out.heard:
        said = phrase("heard_danger", heard=out.heard)
    elif out.again:
        said = join(phrase("repeat_request"), said)
    tap = [*engine.catalogue[out.step.action]["tap"], *([SHELF] if out.step.action == "WHERE" else [])]
    return {
        "id": out.id, "action": out.step.action, "args": list(out.step.args), "say_hi": said.hi,
        "say_en": said.en, "clips": said.clips,
        "tap": [*tap, *(a for a in ALWAYS if a["id"] not in {t["id"] for t in tap})],
        "asked_at": iso(out.asked), "waits_for": out.waits_for, "seconds_left": _seconds_left(engine, out),
        **({"heard": out.heard} if out.heard else {}),
    }


def _seconds_left(engine: Engine, out: Open) -> int:
    if out.done is None:
        end = out.asked + (ALARM_S if out.heard else ASK_S)
    else:
        end = out.done + MEASURE_S + (COOL_S if out.step.action == "COOL" else 0)
    return max(0, round(end - engine.clock))


def proof(case: Case) -> list[dict[str, Any]]:
    """A socket that nobody has named yet is null."""
    return [
        {"socket": p.socket if p.socket > 0 else None, "battery": p.battery, "reports": p.reports, "needed": p.needed,
         "ok": p.ok, "basis": p.basis}
        for p in case.proof
    ]


def technician(engine: Engine, case: Case) -> dict[str, Any] | None:
    t = case.technician
    if t is None:
        return None
    en, hi = brief(case)
    eta = max(0, round(VISIT_MIN - (engine.clock - t["sent"]) / 60)) if t["state"] == "sent" else 0
    return {"state": t["state"], "part": t["part"], "brief": en, "brief_hi": hi, "eta_min": eta}


def brief(case: Case) -> tuple[str, str]:
    likely = case.trace[-1]["belief"][:2] if case.trace else []
    causes = ", ".join(f"{b['cause']} {b['p']:.0%}" for b in likely)
    failed = ", ".join(map(str, case.history.failed))
    unproven = ", ".join(str(p.socket) if p.socket > 0 else "?" for p in case.proof if not p.ok)
    part = case.technician["part"]
    return (
        f"Likely: {causes}. Tried without current: {failed or 'nothing'}. No current yet at socket: {unproven or '-'}. "
        f"Bring: {part}.",
        f"संभावित कारण: {causes}। आज़माया, करंट नहीं आया: {failed or 'कुछ नहीं'}। इन सॉकेट में करंट नहीं: {unproven or '-'}। "
        f"साथ लाएँ: {PART_HI.get(part, part)}।",
    )


def case_full(engine: Engine, case: Case) -> dict[str, Any]:
    site = engine.sites[case.station]
    ranked = top(case.belief, 5000)
    return {
        "id": case.id, "station": case.station, "opened": iso(case.opened), "state": case.state,
        "opened_by": case.opened_by, "affected": sorted(p for p in case.places if p > 0),
        "belief": [{"cause": c, "p": round(float(p), 4)} for c, p in ranked[:5]],
        "unknown_p": next((round(float(p), 4) for c, p in ranked if c == "UNKNOWN"), 0.0), "step": step(engine, case),
        "trace": [{**row, "ts": iso(row["ts"])} for row in case.trace[-LONG_TRACE:]], "proof": proof(case),
        "technician": technician(engine, case), "line": line(site), "reliability": reliability(site),
    }


def reliability(site: Site) -> float:
    """Share of his judged statements that were right, starting from one right and one wrong."""
    return round((site.right + 1) / (site.judged + 2), 3)


def driver(d: Any) -> dict[str, Any]:
    return {"id": d.id, "lat": d.lat, "lon": d.lon, "heading": d.heading, "range_km": d.range_km, "eta_min": d.eta_min,
            "needs": d.needs, "decision": d.decision}


def control(engine: Engine, speed: float) -> dict[str, Any]:
    return {
        "speed": speed,
        "stations": [
            {"id": s.station.id, "name": s.station.name, "lat": s.station.lat, "lon": s.station.lon,
             "feeder": s.station.feeder, "line": line(s), "status": status(s), "case": s.case.id if s.case else None}
            for s in engine.sites.values()
        ],
        "cases": [case_full(engine, c) for c in engine.cases],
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
    shown = [r for r in case.trace if r["kind"] in ("saw", "measured", "sent", "closed", "reopened")] if case else []
    return {
        "station": {"id": site.station.id, "name": site.station.name, "sockets": site.station.sockets,
                    "rows": site.station.rows, "status": status(site)},
        "line": line(site),
        "case": {"id": case.id, "state": case.state, "proof": proof(case)} if case else None,
        "step": step(engine, case),
        "trace": [{"n": r["n"], "ts": iso(r["ts"]), "kind": r["kind"], "text_en": r["text_en"], "text_hi": r["text_hi"]}
                  for r in shown[-SHORT_TRACE:]],
    }


def briefs(engine: Engine) -> dict[str, Any]:
    return {"briefs": [
        {"case": c.id, "station": c.station, "name": engine.sites[c.station].station.name,
         "lat": engine.sites[c.station].station.lat, "lon": engine.sites[c.station].station.lon, "state": c.state,
         "belief": c.trace[-1]["belief"][:3], "tried": [str(s) for s in c.history.steps],
         "failed": [str(s) for s in c.history.failed], "proof": proof(c), "technician": technician(engine, c)}
        for c in engine.cases if c.technician
    ]}


def view(engine: Engine, code: str, speed: float, role: str, name: str | None) -> dict[str, Any]:
    """The whole state one role may see. `name` is the station of a partner or the code of a driver."""
    head = {"v": engine.v, "room": code, "clock": iso(engine.clock)}
    if role == "control":
        return head | control(engine, speed)
    if role == "partner":
        return head | partner(engine, engine.site(name or next(iter(engine.sites))))
    if role == "technician":
        return head | briefs(engine)
    if role == "driver":
        d = engine.drivers.known.get(name or "")
        if d is None:
            raise Refused(404, "not_found")
        return head | {"driver": driver(d)}
    return head  # dock and ingest: the clock, nothing else
