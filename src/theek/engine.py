"""The agent of one room: observe, believe, choose, ask permission, act, observe again.

It is the only writer of cases. Everything here runs on one thread and without `await`, so one call or one look at
a station is never interrupted by another. All case timers run on station time, which comes from the reports alone:
when a room is paused or its feed stops, its cases stand still.
"""

import asyncio
import logging
import statistics
import time
from collections import Counter, deque
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field, replace
from typing import Any

from theek import drivers as dispatcher
from theek.brain import choose, hear, learn, learn_partner, line, proof, proven, read, see, start, top, transition
from theek.permit import HOT_C, Facts, refusal
from theek.store import Store
from theek.texts import PART_HI, Refused, trace
from theek.types import Claim, History, Line, Proof, Reading, Report, Station, Status, Step
from theek.words import catalogue, say

log = logging.getLogger("theek")

IN_A_ROW = 3
IDLE_S, IDLE_LARGE_S, LARGE = 600, 900, 24  # way (b) of opening a case; the longer time above 24 sockets
ALARM_S = 120  # a danger that was heard and not answered by a tap is one
LOOK_S = 15  # a quiet station is looked at this often
BLIND_S = 180  # after a gap in the reports as long as this, idle time is counted from the start again
ASK_S = 300  # no reaction: ask once more, then a person
AGAIN_S = 600  # a waiting case is thought about again this often
COOL_S = 600
SILENT_S = 120  # after a step: do not wait longer than this for batteries that say nothing
WATCH_S = 48 * 3600
JUMP_S = 3600
STALE_S = 600
JUMPS = 10  # this many reports in a row from another time are not a mistake any more
RATE_A = 10.0  # until the batteries of this room have shown their full rate
VISIT_MIN = 90  # assumption, docs/EVALUATION.md
PER_SOCKET = 10  # known batteries per socket, a limit on memory
MAX_DRIVERS = 2000
KEEP_CLOSED = 20

CURES = {"REPLUG": "PLUG_LOOSE", "POWER_CYCLE": "CHARGER_STUCK", "COOL": "CHARGER_HOT", "SET_ASIDE": "BATTERY_LOCKED"}
BAD = (Status.NONE, Status.WEAK)
OPEN = ("working", "waiting_power", "waiting_technician", "verifying", "human")


@dataclass(slots=True)
class Battery:
    report: Report  # its ts is station time
    reading: Reading
    own_ts: float  # its own clock, to find late reports
    wall: float  # arrival, only to tell how old a real device's report is
    good: int = 0  # charging reports in a row
    bad: int = 0  # none or weak reports in a row
    was: bool = False  # it charged here before
    top_a: float = 0.0


@dataclass(slots=True)
class Open:
    """A step that is with the partner."""

    id: str  # new each time it is asked
    step: Step
    asked: float
    waits_for: str
    quiet: float  # since when nobody has reacted
    done: float | None = None
    again: bool = False
    fixed: bool = False  # he said "it is fine", not only "done"
    before: frozenset[str] = frozenset()  # batteries that charged when he was asked
    heard: str = ""  # the words that sounded like danger, if this question is about them


@dataclass(slots=True)
class Case:
    id: str
    station: str
    opened: float
    opened_by: str
    belief: Any
    state: str = "working"
    since: float = 0.0  # last step that may have changed the shop
    # A place is a socket (above 0) or a socket nobody has named yet (below 0). The case closes when each is proven.
    places: set[int] = field(default_factory=set)
    where: dict[str, int] = field(default_factory=dict)  # battery: place
    started: set[str] = field(default_factory=set)  # their current was seen to start, so they can prove a place
    target: int = 1  # this many must draw at once before a place without a name counts as proven
    fresh: dict[str, deque[Reading]] = field(default_factory=dict)  # last three readings since the last step
    told: dict[str, float] = field(default_factory=dict)  # newest report the belief has already used
    history: History = field(default_factory=History)
    asked: Counter[str] = field(default_factory=Counter)
    reset: set[str] = field(default_factory=set)
    smell_clear: bool = False
    stop_id: str = ""  # of the stop script, new for each danger
    stop_at: float | None = None
    smell_asked: set[str] = field(default_factory=set)  # ids of the steps that asked for smoke and smell
    step: Open | None = None
    alarm: Open | None = None  # a danger was heard: this question stands before everything else until he taps
    options: tuple = ()
    decision: str = ""
    refusals: str = ""
    wake: bool = True
    think_at: float = 0.0
    compared: tuple | None = None  # which stations were dark when the neighbours were last compared
    thought: tuple = ()  # the same at the last decision
    causes: list[str] = field(default_factory=list)  # what a step cured
    answers: list[tuple[Step, str]] = field(default_factory=list)
    fixed_at: float | None = None
    technician: dict[str, Any] | None = None
    proof: list[Proof] = field(default_factory=list)
    trace: list[dict[str, Any]] = field(default_factory=list)
    watch_from: float = 0.0

    @property
    def shown(self) -> Open | None:
        return self.alarm or self.step


@dataclass(slots=True)
class Site:
    station: Station
    line: Line
    batteries: set[str] = field(default_factory=set)
    looked: float = float("-inf")
    short_since: list[float] = field(default_factory=list)  # since when one socket is idle, two are, and so on
    event: bool = True
    case: Case | None = None  # the one that is not closed
    retired: set[int] = field(default_factory=set)
    aside: set[str] = field(default_factory=set)
    hot: str | None = None  # a battery that has just become hot
    held: int = 0
    reliability: Any = None
    right: int = 0
    judged: int = 0

    @property
    def dark(self) -> bool:
        return self.line.wanting > 0 and self.line.drawing == 0


def _short(batteries: Any) -> str:
    """People say the last two digits."""
    names = sorted(b[-2:] if b.startswith("B-") else b for b in batteries)
    return ", ".join(names[:6]) + (" ..." if len(names) > 6 else "")


def _both(step: Step) -> tuple[str, str]:
    said = say(step)
    return said.en, said.hi


class Engine:
    def __init__(self, room: str, stations: list[Station], store: Store):
        self.room, self.store = room, store
        self.clock: float | None = None
        self.sim = False  # swap batteries report here, so the clock is theirs and not a laptop's
        self.batteries: dict[str, Battery] = {}
        self.sites = {s.id: Site(s, Line(s.sockets, 0, 0, 0, 0, 0)) for s in stations}
        self.max_batteries = PER_SOCKET * sum(s.sockets for s in stations)
        self.feeders: dict[str, list[Site]] = {}
        for site in self.sites.values():
            if site.station.feeder:
                self.feeders.setdefault(site.station.feeder, []).append(site)
        self.cases: list[Case] = []
        self.by_id: dict[str, Case] = {}
        self.cases_made = self.steps_made = self.odd = 0
        self.dropped: Counter[str] = Counter()
        self.rate, self.rate_at = RATE_A, float("-inf")
        self.prior: Any = None
        self.mix: Counter[str] = Counter()
        self.drivers = dispatcher.Drivers()
        self.catalogue = catalogue()
        self.changed = False
        self.v = 0

    # Reports come in -------------------------------------------------------------------------------------------

    def take(self, reports: list[Report], wall: float | None = None) -> int:
        """Keep what is new and possible, count the rest. Returns how many were accepted."""
        wall = time.monotonic() if wall is None else wall
        if self.rate_at == float("-inf"):
            self._learn_rate([r.current_a or 0.0 for r in reports if r.source == "sim" and r.soc <= 0.8])
        accepted = 0
        for r in reports:
            b = self.batteries.get(r.battery)
            own_ts = r.ts
            if b is not None and own_ts <= b.own_ts:
                self.dropped["late"] += 1
                continue
            if r.station is not None and r.station not in self.sites:
                self.dropped["foreign"] += 1
                continue
            real = r.source != "sim"
            clock = b.own_ts if real and b else self.clock if self.sim and not real else None
            if clock is not None and own_ts - clock > JUMP_S and self.odd < JUMPS:
                self.odd += 1
                self.dropped["jump"] += 1
                continue
            if clock is not None and not real and clock - own_ts > STALE_S:
                self.dropped["late"] += 1
                continue
            if b is None and len(self.batteries) >= self.max_batteries:
                self.dropped["too_many"] += 1
                continue
            self.odd = 0
            if real:  # a real device runs on real time, the room perhaps not: it is measured now
                r = replace(r, ts=self.clock if self.sim and self.clock is not None else time.time())
                self.clock = r.ts
            else:
                self.clock = r.ts if not self.sim or self.clock is None else max(self.clock, r.ts)
                self.sim = True
            accepted += 1
            self._reading(r, b, own_ts, wall)
        self.changed = self.changed or accepted > 0
        return accepted

    def _reading(self, r: Report, b: Battery | None, own_ts: float, wall: float) -> None:
        reading = read(r, r.ts, self.rate)
        if b is None:
            b = self.batteries[r.battery] = Battery(r, reading, own_ts, wall)
            old, before, was_hot = None, None, False
        else:
            old, before, was_hot = b.report.station, b.reading.status, (b.report.temp_c or 0) >= HOT_C
            if before is reading.status is Status.CHARGING and r.source == "sim" and r.soc <= 0.8:
                self.drivers.learn_speed((r.soc - b.report.soc) / (r.ts - b.report.ts) * 3600)
            b.report, b.reading, b.own_ts, b.wall = r, reading, own_ts, wall
        site = self.sites[r.station] if r.station is not None else None
        if old != r.station:
            b.good = b.bad = 0
            b.was = was_hot = False
            before = None
            if old is not None:
                self._left(self.sites[old], r.battery)
            if site:
                site.batteries.add(r.battery)
        status = reading.status
        if status is Status.CHARGING:
            b.good, b.bad, b.was = b.good + 1, 0, True
            if r.source == "sim" and r.soc <= 0.8 and r.current_a and r.current_a > b.top_a:
                b.top_a = r.current_a
        elif status in BAD:
            b.good, b.bad = 0, b.bad + 1
        else:
            b.good, b.bad, b.was = 0, 0, False
        if site is None:
            return
        if (r.temp_c or 0) >= HOT_C and not was_hot:
            site.hot, site.event = r.battery, True
        if status is not before or b.bad == IN_A_ROW:
            site.event = True
        if status is Status.CHARGING:
            site.aside.discard(r.battery)  # it charges after all
        case = site.case
        if case is None:
            return
        if status is Status.CHARGING and before in BAD:
            case.started.add(r.battery)
        if r.ts > case.since or r.source != "sim":
            case.fresh.setdefault(r.battery, deque(maxlen=IN_A_ROW)).append(reading)

    def _left(self, site: Site, battery: str) -> None:
        site.batteries.discard(battery)
        site.aside.discard(battery)
        site.event = True
        if site.case:
            for known in (site.case.where, site.case.fresh, site.case.told):
                known.pop(battery, None)
            site.case.started.discard(battery)

    def _learn_rate(self, amps: list[float]) -> None:
        """The full rate is not in the asset register: take the middle of what batteries below 0.8 have shown."""
        shown = [a for a in amps if a > 1.0]
        if len(shown) >= IN_A_ROW:
            self.rate = statistics.median(shown)

    # The loop --------------------------------------------------------------------------------------------------

    async def run(self) -> None:
        """About four times a second. Lets calls in between two stations, never in the middle of one."""
        while True:
            begun = turn = time.perf_counter()
            try:
                for _ in self.work():
                    if time.perf_counter() - turn > 0.02:
                        await asyncio.sleep(0)
                        turn = time.perf_counter()
            except Exception:  # a full disk or a failed plan must not end the room
                log.exception("loop of a room failed once")
            await asyncio.sleep(max(0.01, 0.25 - (time.perf_counter() - begun)))

    def tick(self) -> None:
        for _ in self.work():
            pass

    def work(self) -> Iterator[None]:
        real = self.real_devices()
        if not self.changed and not real:
            return
        self.changed = False
        if self.clock is None:
            self.v += 1
            return
        if self.clock - self.rate_at >= AGAIN_S:
            self.rate_at = self.clock
            self._learn_rate([b.top_a for b in self.batteries.values()])
            yield
        for site in self.sites.values():
            case = site.case
            busy = case and (case.alarm or case.state != "watching")
            if site.event or real or self.clock - site.looked >= LOOK_S or busy:
                self.look(site)
                yield
        if self.drivers.due(self.clock):
            self.drivers.decide(self.clock, self.sites, self.now)
        self.store.commit()
        self.v += 1  # last: a state is only shown when the whole look is done

    def real_devices(self) -> bool:
        """Real devices fall silent by the wall clock, so such a room is looked at without new reports."""
        return len(self.sites) == 1 and any(b.report.source != "sim" for b in self.batteries.values())

    def look(self, site: Site) -> None:
        unseen = self.clock - site.looked
        site.event, site.looked = False, self.clock
        case = site.case
        try:
            self._look(site, unseen)
        except Exception:  # one broken case must not stop the others, and must not go on alone
            log.exception("case logic failed at station %s", site.station.id)
            if case and site.case is case and case.state not in ("hazard", "human"):
                self._human(case, "failed")

    def now(self, name: str) -> Reading:
        """The reading of a battery as of now: it may have become silent since its last report."""
        b = self.batteries[name]
        age = self.clock - b.report.ts if b.report.source == "sim" else time.monotonic() - b.wall
        return b.reading if age <= 0 else read(b.report, b.report.ts + age, self.rate)

    def _look(self, site: Site, unseen: float) -> None:
        readings = {b: self.now(b) for b in site.batteries if b not in site.aside}
        in_service = replace(site.station, sockets=site.station.sockets - len(site.retired))
        site.line = replace(line(in_service, list(readings.values())), held=site.held)
        gap = site.line.shortfall
        known = site.short_since[:gap] if unseen <= BLIND_S else []
        site.short_since = known + [self.clock] * (gap - len(known))
        patience = IDLE_LARGE_S if site.station.sockets > LARGE else IDLE_S
        idle = sum(self.clock - since >= patience for since in site.short_since)
        stopped = {
            b for b, r in readings.items()
            if r.status in BAD and self.batteries[b].was and self.batteries[b].bad >= IN_A_ROW
        }
        if site.hot:
            hot, site.hot = _short([site.hot]), None
            self._hazard(site, "measured", "hot", battery=hot)
        case = site.case
        if case is None:
            if not stopped and not idle:
                return
            case = self.open(site, "batteries")
        self._work(site, case, readings, stopped, idle)

    def _work(self, site: Site, case: Case, readings: dict[str, Reading], stopped: set[str], idle: int) -> None:
        if case.state == "watching" and (stopped or idle):
            self._reopen(site, case, "reopened")
        if case.state == "hazard" or case.alarm:  # only a person goes on from here, but what stops is not forgotten
            self._new_places(site, case, readings, stopped, 0)
            site.short_since.clear()  # he was told to touch nothing, so no socket is idle by a fault
            if case.alarm and self.clock - case.alarm.asked >= ALARM_S:
                self._hazard(site, "decided", "no_answer")
            return
        if case.state == "watching":
            if self.clock - case.watch_from >= WATCH_S:
                self._close(site, case)
            return
        out = case.step
        if out and out.done is None and out.waits_for == "current" and self._came(site, case, out):
            self._done(site, case, out, False)  # current is back before he told us
        if out and out.done is not None:
            if not self._settled(site, case, out, readings):
                return
            self._outcome(site, case, out)
        self._new_places(site, case, readings, stopped, idle)
        self._judge_fixed(site, case, readings)
        if self._proven(site, case, readings, stopped):
            self._watch(site, case)
            return
        if case.state == "human" or (case.technician and case.technician["state"] == "arrived"):
            return
        if case.technician and case.technician["state"] == "done" and not self._after_technician(case, readings):
            return
        if case.step:
            self._waiting(site, case)
            return
        if case.places and not self._unmet(case, readings):
            case.state = "verifying"  # it looks good: only the count is missing
            return
        darkness = (site.dark, *(s.dark for s in self._near(site)))
        if case.wake or self.clock >= case.think_at or case.thought != darkness:
            self._decide(site, case, readings, stopped, darkness)

    # Opening, proving, closing ---------------------------------------------------------------------------------

    def open(self, site: Site, by: str) -> Case:
        self.cases_made += 1
        case = Case(
            f"{self.room}-{self.cases_made}", site.station.id, self.clock or time.time(), by,
            start(site.station, self.prior), since=float("-inf"),
        )
        case.target = max(1, site.line.drawing)
        for b in site.batteries:  # what was measured before the case opened still counts as a start or a proof
            known = self.batteries[b]
            if known.good:
                case.fresh[b] = deque([known.reading] * min(known.good, IN_A_ROW), maxlen=IN_A_ROW)
        site.case = self.by_id[case.id] = case
        self.cases.append(case)
        closed = [c for c in self.cases if c.state == "closed"]
        if len(closed) > KEEP_CLOSED:  # the database keeps them all
            self.cases.remove(closed[0])
            del self.by_id[closed[0].id]
        if by == "partner":
            case.fresh.clear()  # he saw something: only current from now on can say otherwise
            self._trace(case, "heard", "opened_partner")
        return case

    def _unmet(self, case: Case, readings: dict[str, Reading]) -> int:
        """Places where no battery with a measured start is drawing right now."""
        drawing = {
            place for b, place in case.where.items()
            if b in case.started and b in readings and readings[b].status is Status.CHARGING
        }
        return len(case.places - drawing)

    def _new_places(
        self, site: Site, case: Case, readings: dict[str, Reading], stopped: set[str], idle: int
    ) -> None:
        sockets, drawing = site.station.sockets, site.line.drawing
        again = stopped & case.started  # current had come back and is gone once more
        new = stopped - case.where.keys()
        if new or again:
            case.started -= again
            case.target = max(case.target, min(sockets, drawing + len(stopped)))
            for b in sorted(new):
                self._place_unnamed(case, b)
            key = "more_stopped" if case.trace else "opened_stopped"
            self._trace(case, "saw", key, n=len(new), batteries=_short(new | again))
            case.wake = True
        more = idle - self._unmet(case, readings)
        if more > 0:  # idle sockets that no battery points to
            case.target = max(case.target, min(sockets, drawing + idle))
            for _ in range(more):
                self._place_unnamed(case, None)
            self._trace(case, "saw", "opened_idle", n=idle)
            case.wake = True

    def _place_unnamed(self, case: Case, battery: str | None) -> None:
        place = min([0, *case.places]) - 1
        case.places.add(place)
        if battery:
            case.where[battery] = place

    def _proven(self, site: Site, case: Case, readings: dict[str, Reading], stopped: set[str]) -> bool:
        """The closing rule. Its only inputs are readings; no word reaches it."""
        testers = {b: place for b, place in case.where.items() if b in case.started}
        speaks = {b for b, r in readings.items() if r.status is not Status.SILENT}
        fresh = {b: list(rows) for b, rows in case.fresh.items() if b in speaks}
        # Counting needs no map: when every socket draws at once, every socket works.
        drew = sum(len(r) == IN_A_ROW and all(x.status is Status.CHARGING for x in r) for r in fresh.values())
        rows = proof(sorted(case.places, reverse=True), fresh, testers) if case.places else []
        case.proof = [
            replace(p, ok=p.ok or drew >= (site.station.sockets if p.socket > 0 else case.target)) for p in rows
        ]
        named = proven(case.proof) if case.places else drew >= site.line.drawing
        # A socket out of service makes the station smaller, but it does not make this rule easier.
        whole = replace(site.line, sockets=site.station.sockets)
        return bool(named) and drew > 0 and not stopped and whole.shortfall == 0

    def _watch(self, site: Site, case: Case) -> None:
        """The only way into `watching`. Called from one line, behind `_proven`."""
        case.state, case.watch_from, case.step, case.fixed_at = "watching", self.clock, None, None
        site.retired.clear()  # each of them has just been proven
        cause = "+".join(sorted(set(case.causes))) or next(
            (c for c, _ in top(case.belief, 3) if c not in ("NONE", "UNKNOWN")), "UNKNOWN")
        self.prior = learn(self.prior, cause)
        for part in cause.split("+"):
            self.mix[part.partition(":")[0]] += 1
        for step, value in case.answers:
            if step.action == "LOOK_BREAKER" and step.args[0] in case.reset:
                name = "MAIN_TRIP" if step.args[0] == "main" else f"ROW_TRIP:{step.args[0]}"
                self._judge(site, (value == "yes") == (name in case.causes))
        case.answers.clear()
        if case.technician and case.technician["state"] == "sent":
            case.technician["state"] = "cancelled"
            self._trace(case, "sent", "cancelled")
        self._trace(case, "closed", "proven")

    def _close(self, site: Site, case: Case) -> None:
        """The only way into `closed`: 48 hours of watching without a fault."""
        case.state = "closed"
        site.case = None
        self._trace(case, "closed", "closed")

    def _reopen(self, site: Site, case: Case, key: str) -> None:
        case.state, case.belief, case.since = "working", start(site.station, self.prior), self.clock
        for known in (case.places, case.where, case.started, case.fresh, case.told, case.causes, case.asked):
            known.clear()
        # A breaker is reset once per case, however often the case opens again. The rest starts afresh.
        case.history = History(steps=[s for s in case.history.steps if s.action == "RESET"])
        case.smell_clear, case.technician, case.target = False, None, max(1, site.line.drawing)
        case.compared, case.decision, case.wake = None, "", True
        self._trace(case, "reopened", key)

    # One step --------------------------------------------------------------------------------------------------

    def _watched(self, site: Site, case: Case, step: Step) -> set[str]:
        """The batteries whose current shows the result of this step."""
        if step.action == "MOVE":
            return {step.args[0]}
        known = case.where.items()
        if step.action in ("REPLUG", "POWER_CYCLE", "COOL"):
            there = {b for b, place in known if place == int(step.args[0])}
            if there:
                return there
        return {b for b, _ in known} or {b for b in site.batteries if self.batteries[b].reading.status in BAD}

    def _touched(self, site: Site, case: Case, step: Step) -> set[str]:
        """The batteries whose proof starts again with this step."""
        if step.action != "RESET":
            return self._watched(site, case, step)
        rows = site.station.rows if step.args[0] == "main" else [site.station.rows[int(step.args[0]) - 1]]
        behind = {socket for row in rows for socket in row}
        return {b for b in case.fresh if case.where.get(b, 0) <= 0 or case.where[b] in behind}  # or we cannot tell

    def _came(self, site: Site, case: Case, out: Open) -> set[str]:
        """Batteries of this step that draw now and did not when he was asked."""
        watched = self._watched(site, case, out.step) & self.batteries.keys()
        return {b for b in watched if self.batteries[b].good and b in site.batteries} - out.before

    def _settled(self, site: Site, case: Case, out: Open, readings: dict[str, Reading]) -> bool:
        """Three reports without current are a failure; the first one with current is a result."""
        if out.step.action == "SET_ASIDE":
            return True
        cooling = out.step.action == "COOL" and self.clock < out.done + COOL_S
        waiting = False
        for b in self._watched(site, case, out.step):
            if b not in readings or readings[b].status is Status.SILENT:
                continue
            rows = case.fresh.get(b, ())
            if not rows or rows[-1].status is not Status.CHARGING and (cooling or len(rows) < IN_A_ROW):
                waiting = True
        limit = COOL_S + SILENT_S if out.step.action == "COOL" else SILENT_S
        return not waiting or self.clock >= out.done + limit

    def _outcome(self, site: Site, case: Case, out: Open) -> None:
        step, case.step = out.step, None
        case.wake = True
        case.history.steps.append(step)
        case.belief = transition(case.belief, step)
        if step.action == "SET_ASIDE":
            site.aside.add(step.args[0])
            case.where.pop(step.args[0], None)
            case.causes.append(f"BATTERY_LOCKED:{step.args[0]}")
            self._trace(case, "measured", "aside", battery=_short(step.args))
            return
        came = self._came(site, case, out)
        if came:
            if step.action == "RESET":
                case.causes.append("MAIN_TRIP" if step.args[0] == "main" else f"ROW_TRIP:{step.args[0]}")
            elif step.action in CURES:
                case.causes.append(f"{CURES[step.action]}:{step.args[0]}")
            self._trace(case, "measured", "moved", step=str(step), batteries=_short(came))
        else:
            case.history.failed.append(step)
            self._trace(case, "measured", "no_change", step=str(step))
        if out.fixed:
            self._judge(site, bool(came))

    def _waiting(self, site: Site, case: Case) -> None:
        out = case.step
        why = refusal(out.step, self.catalogue, self._facts(site, case), again=True)
        if why:  # the area went dark while the question was open
            case.step, case.wake = None, True
            self._trace(case, "refused", "withdrawn", steps=f"{out.step} ({why})")
        elif self.clock - out.quiet >= ASK_S:
            if out.again:
                self._human(case, "no_reaction")
            else:
                out.again = True
                self._ask_again(case, out)
                self._trace(case, "asked", "asked_again", say=_both(out.step))

    def _decide(self, site: Site, case: Case, readings: dict[str, Reading], stopped: set[str], darkness: tuple) -> None:
        case.wake, case.think_at, case.thought = False, self.clock + AGAIN_S, darkness
        self._believe(case, readings, stopped, None)
        for _ in range(4):  # a comparison and a dispatch may come before the next question
            choice = choose(case.belief, site.line, case.history, self.catalogue, None)
            step = self._allowed(site, case, choice, darkness)
            action = step.action if step else "HUMAN"
            if str(step) != case.decision:
                case.decision = str(step)
                case.options = tuple(replace(o, chosen=o.step == step) for o in choice.options)
                self._row(case, "decided", (choice.why_en, choice.why_hi), options=case.options)
                if action not in ("DISPATCH", "HUMAN") and self.catalogue[action]["who"] == "agent":
                    case.asked[action] += 1
            if action == "NEIGHBOURS":
                case.compared = darkness
                near = self._near(site)
                self._trace(case, "saw", "neighbours", dark=sum(s.dark for s in near), n=len(near))
                case.history.steps.append(step)
                self._believe(case, {}, set(), [s.line for s in near])
            elif action == "DISPATCH":
                if self._called(case):
                    case.state = "waiting_technician"
                    return
                self._dispatch(case, step)
            elif action == "WAIT_POWER":
                case.state = "waiting_power"
                return
            elif action == "VERIFY":
                case.state = "verifying"
                return
            elif action == "CANCEL_DISPATCH":
                case.technician["state"] = "cancelled"
                self._trace(case, "sent", "cancelled")
                return
            elif action == "HUMAN":
                break
            else:
                self._ask(site, case, step)
                return
        self._human(case, "human")

    def _believe(self, case: Case, readings: dict[str, Reading], stopped: set[str], near: list[Line] | None) -> None:
        """Every reading and every comparison is given to the belief once, never twice."""
        sent = {b: self.batteries[b].own_ts for b, r in readings.items() if r.status is not Status.SILENT}
        new = [readings[b] for b, ts in sent.items() if ts > case.told.get(b, float("-inf"))]
        case.told.update(sent)
        case.belief = see(case.belief, new, stopped, near)

    def _facts(self, site: Site, case: Case) -> Facts:
        near = self._near(site)
        return Facts(
            station=site.station, hazard=case.state == "hazard", smell_clear=case.smell_clear,
            hot_battery=any((self.batteries[b].report.temp_c or 0) >= HOT_C for b in site.batteries),
            area_dark=any(s.dark for s in near) and all(s.dark or not s.line.wanting for s in near),
            batteries=frozenset(site.batteries - site.aside), where=case.where, asked=case.asked,
            reset=frozenset(case.reset),
        )

    def _allowed(self, site: Site, case: Case, choice: Any, darkness: tuple) -> Step | None:
        """The brain's step if the gate lets it through, else the cheapest other option that passes."""
        others = sorted(choice.options, key=lambda o: o.cost_min)
        refused = []
        facts = self._facts(site, case)
        for step in dict.fromkeys([choice.step, *(o.step for o in others)]):
            waits = step.action == "DISPATCH" and self._called(case)  # he is already on the way
            why = None if waits else refusal(step, self.catalogue, facts)
            if step.action == "NEIGHBOURS" and case.compared == darkness:
                why = "nothing new there"
            if step.action == "CANCEL_DISPATCH" and not (case.technician and case.technician["state"] == "sent"):
                why = "nobody is on the way"
            if why is None:
                break
            refused.append(f"{step} ({why})")
        else:
            step = None
        said = ", ".join(refused)
        if refused and said != case.refusals:
            self._trace(case, "refused", "refused", steps=said)
        case.refusals = said
        return step

    def _ask(self, site: Site, case: Case, step: Step) -> None:
        if self.catalogue[step.action]["who"] != "partner":
            raise ValueError(f"{step} is not a step for the partner")
        waits = "current" if self.catalogue[step.action]["evidence"] == "current" else "word"
        case.asked[str(step)] += 1
        charging = frozenset(b for b in site.batteries if self.batteries[b].good)
        case.step = Open("", step, self.clock, waits, self.clock, before=charging)
        self._ask_again(case, case.step)
        case.state = "working"
        self._trace(case, "asked", "asked", say=_both(step))

    def _ask_again(self, case: Case, out: Open) -> None:
        self.steps_made += 1
        out.id, out.asked, out.quiet = f"{case.id}-{self.steps_made}", self.clock, self.clock
        if out.step.action == "SMELL_HEAT":
            case.smell_asked.add(out.id)

    def _called(self, case: Case) -> bool:
        return case.technician is not None and case.technician["state"] in ("sent", "arrived")

    def _dispatch(self, case: Case, step: Step) -> None:
        case.asked["DISPATCH"] += 1
        case.history.dispatched = True
        case.history.steps.append(step)
        part = step.args[0] if step.args else "unknown"
        case.technician = {"state": "sent", "part": part, "sent": self.clock}
        self._trace(case, "sent", "sent", part=(part, PART_HI.get(part, part)))

    def _human(self, case: Case, key: str) -> None:
        case.state, case.step = "human", None
        self._trace(case, "sent", key)

    def _near(self, site: Site) -> list[Site]:
        return [s for s in self.feeders.get(site.station.feeder or "", ()) if s is not site]

    def _after_technician(self, case: Case, readings: dict[str, Reading]) -> bool:
        """He says done. Without current after three reports he is still needed."""
        waiting = [
            b for b in case.where if b in readings and readings[b].status in BAD
            and len(case.fresh.get(b, ())) < IN_A_ROW
        ]
        if waiting:
            return False
        dead = [b for b in case.where if b in readings and readings[b].status in BAD]
        if dead:
            case.technician["state"], case.state = "arrived", "waiting_technician"
            case.causes = [c for c in case.causes if not c.startswith("CHARGER_DEAD")]
            self._trace(case, "measured", "no_change", step="DISPATCH")
            return False
        return True

    def _judge(self, site: Site, right: bool) -> None:
        """A measurement showed whether the partner was right."""
        site.reliability = learn_partner(site.reliability, right)
        site.judged += 1
        site.right += right

    def _judge_fixed(self, site: Site, case: Case, readings: dict[str, Reading]) -> None:
        if case.fixed_at is None:
            return
        placed = [readings[b] for b in case.where if b in readings and readings[b].status != Status.SILENT]
        if placed and all(r.ts >= case.fixed_at + 60 for r in placed):
            right = all(r.status is Status.CHARGING for r in placed)
            self._judge(site, right)
            self._trace(case, "measured", "word_right" if right else "word_wrong")
            case.fixed_at = None

    # What people say and press ---------------------------------------------------------------------------------

    def site(self, station: str) -> Site:
        if station not in self.sites:
            raise Refused(404, "not_found")
        return self.sites[station]

    def claims(
        self, station: str, claims: list[Claim], step_id: str | None = None, heard: str | None = None
    ) -> str:
        """Take in what the partner answered to this step (None: no step was open). Returns the key of the reply.

        `heard` are his words if he spoke. Speech is misheard, so a danger that was only heard is asked back once.
        """
        site = self.site(station)
        case = site.case
        # Danger counts always: also late, also after somebody else said that all is well, also without a step.
        smell = case is not None and step_id in case.smell_asked
        if any(c.kind == "hazard" or (smell and c.kind == "answer" and c.value == "yes") for c in claims):
            if heard is None or self.clock is None or case and case.state == "hazard":
                self._hazard(site)
                return "danger"
            if not (case and case.alarm):  # heard twice is still only heard: the first question and its time stand
                self._alarm(site, heard)
            return "alarm"
        out = case.shown if case and step_id is not None else None
        over = step_id is not None and (out is None or out.id != step_id)
        if (over or out and out.done is not None) and any(c.kind not in ("fixed", "cannot", "done") for c in claims):
            raise Refused(409, "answered")
        out = None if over else out  # those three count at any time, but they do not answer another step
        alarm = case is not None and case.alarm
        if alarm and out and heard is None and Claim("answer", "no") in claims:
            self._no_danger(case)
            return "noted"
        reply = "repeat"
        if alarm or heard is not None and out and out.step.action == "SMELL_HEAT":
            # Speech may raise a danger, it never clears one: this question is answered by tap only.
            claims = [c if c.kind == "fixed" else Claim("unknown") for c in claims]
            reply = "repeat" if heard is None else "tap"
        for claim in claims:
            # Each claim is about the step that was open when he spoke, not about one that this loop has just opened.
            reply = self._claim(site, case, out, claim) or reply
        self.changed = True
        self.store.commit()
        return reply

    def _claim(self, site: Site, case: Case | None, out: Open | None, claim: Claim) -> str | None:
        kind = claim.kind
        fine = site.line.drawing > 0 and site.line.shortfall == 0
        if case is None or case.state in ("watching", "hazard", "human"):
            if kind == "unknown":
                return None
            if case:
                self._heard(case, claim)
            if case and case.state != "watching":
                return "danger" if case.state == "hazard" else "human"
            return ("all_well" if fine else "no_current") if kind == "fixed" else "noted"
        live = out is not None and case.step is out and out.done is None
        if live:
            out.quiet, out.again = self.clock, False  # he reacts: the five minutes start again
        if kind == "answer" and live and out.waits_for == "current" and claim.value == "yes":
            kind = "done"
        if kind == "unknown" or (kind in ("answer", "where") and not live):
            return None
        self._heard(case, claim)
        if kind == "fixed" and not (live and out.waits_for == "current"):
            case.fixed_at = self.clock
            return "checking" if fine else "no_current"
        if not live:
            return "checking" if case.step is out and out and out.done is not None else "noted"
        if kind in ("done", "fixed"):
            if out.waits_for != "current":
                return None
            self._done(site, case, out, kind == "fixed")
            return "checking" if kind == "done" or fine else "no_current"
        if kind == "cannot":
            case.history.refused.append(out.step)
            self._finish(case)
            return "noted"
        if kind == "where" and out.step.action == "WHERE":
            battery = out.step.args[0]
            if claim.battery and [b for b in site.batteries if b.endswith(claim.battery)] != [battery]:
                return None  # he spoke of another battery, or two of them end in this number
            if claim.socket is not None and not 1 <= claim.socket <= site.station.sockets:
                return None
            self._place(case, battery, claim.socket)
            claim = replace(claim, battery=battery)
        elif kind != "answer" or claim.value not in ("yes", "no") or out.waits_for != "word":
            return None
        case.history.steps.append(out.step)
        if out.step.action == "SMELL_HEAT":
            case.smell_clear = True
        else:
            case.answers.append((out.step, claim.value or ""))
            case.belief = hear(case.belief, claim, site.reliability)
        self._finish(case)
        return "noted"

    def _heard(self, case: Case, claim: Claim) -> None:
        about = claim.value or (f"socket {claim.socket}" if claim.socket else "")
        what = claim.kind if claim.kind != "answer" else about
        if claim.kind == "where":
            what = about or "shelf"
        self._trace(case, "heard", "heard", replace(claim, value=about if claim.kind == "answer" else None), what=what)

    def _finish(self, case: Case) -> None:
        case.step, case.wake = None, True

    def _place(self, case: Case, battery: str, socket: int | None) -> None:
        """He tapped where this battery is: its place now has a name, or it only stands on the shelf."""
        old = case.where.pop(battery, None)
        if socket is None:
            self.batteries[battery].was = False  # it only waits; its old socket still has to be proven
            return
        for other in [b for b, p in case.where.items() if p == socket]:
            del case.where[other]
        if old is not None and old < 0:
            case.places.discard(old)
        case.places.add(socket)
        case.where[battery] = socket

    def _done(self, site: Site, case: Case, out: Open, fixed: bool) -> None:
        """He says he did it. Now three reports decide."""
        step = out.step
        out.done, out.fixed = self.clock, fixed
        case.since = self.clock
        for b in self._touched(site, case, step):
            case.fresh.pop(b, None)
        if step.action == "RESET":
            case.reset.add(step.args[0])
        if step.action == "MOVE":
            battery, socket = step.args[0], int(step.args[1])
            for other in [b for b, p in case.where.items() if p == socket]:
                del case.where[other]
                self.batteries[other].was = False  # taken out on our own request: not a fault
            case.where[battery] = socket
            # A battery that charged all along proves nothing about its new place: perhaps he never moved it.
            if battery in out.before:
                case.started.discard(battery)

    def _hazard(self, site: Site, kind: str = "heard", key: str = "hazard", **values: str) -> None:
        case = site.case or self.open(site, "batteries" if kind == "measured" else "partner")
        if case.state != "hazard":
            case.state, case.step, case.alarm, case.smell_clear = "hazard", None, None, False
            self.steps_made += 1
            case.stop_id, case.stop_at = f"{case.id}-{self.steps_made}", self.clock
            self._trace(case, kind, key, Claim("hazard") if kind == "heard" else None, **values)
        self.changed = True
        self.store.commit()

    def _alarm(self, site: Site, heard: str) -> None:
        """Everything waits behind this one question. The step that was open stays as it is, for a tapped "no"."""
        case = site.case or self.open(site, "partner")
        case.alarm = Open("", Step("SMELL_HEAT"), self.clock, "word", self.clock, heard=heard)
        self._ask_again(case, case.alarm)
        case.smell_clear = False
        self._trace(case, "heard", "alarm", Claim("hazard"))
        self.changed = True
        self.store.commit()

    def _no_danger(self, case: Case) -> None:
        case.alarm, case.smell_clear, case.wake = None, True, True
        case.history.steps.append(Step("SMELL_HEAT"))
        if case.step and case.step.step.action == "SMELL_HEAT":
            case.step = None
        elif case.step:
            self._ask_again(case, case.step)
        self._trace(case, "heard", "heard", Claim("answer", "no"), what="no")
        self.changed = True
        self.store.commit()

    def report(self, station: str) -> None:
        site = self.site(station)
        if site.case is None:
            self.open(site, "partner")
        elif site.case.state == "watching":
            self._reopen(site, site.case, "reopened_partner")
        else:
            self._trace(site.case, "heard", "opened_partner")
        site.event = self.changed = True
        self.store.commit()

    def _case(self, case_id: str) -> tuple[Site, Case]:
        case = self.by_id.get(case_id)
        if case is None:
            raise Refused(404, "not_found")
        if self.sites[case.station].case is not case:
            raise Refused(409, "not_now")
        return self.sites[case.station], case

    def technician(self, case_id: str, event: str) -> None:
        site, case = self._case(case_id)
        now = case.technician["state"] if case.technician else None
        may = ("sent",) if event == "arrived" else ("sent", "arrived")
        if now not in may or case.state in ("hazard", "watching"):
            raise Refused(409, "not_now")
        case.technician["state"] = event
        case.step = None  # while he works, nobody else gets instructions
        self._trace(case, "heard", f"tech_{event}")
        if event == "cannot":
            self._human(case, "human")
        elif case.state != "human":  # what a person took over stays with that person
            case.state = "waiting_technician" if event == "arrived" else "verifying"
        if event == "done":
            case.since, case.wake = self.clock, True
            case.fresh.clear()
            case.history.dispatched = False
            site.retired -= case.places  # back in service, and to be proven like the others
            if case.technician["part"] == "charger":
                case.causes += [f"CHARGER_DEAD:{p}" for p in case.places if p > 0]
        self.changed = True
        self.store.commit()

    def control(self, case_id: str, event: str, socket: int | None = None) -> None:
        site, case = self._case(case_id)
        if event == "lift_hazard" and case.state == "hazard":
            case.state, case.wake = "working", True
            case.asked["SMELL_HEAT"] = 0  # ask again before anybody touches anything
            case.history.steps = [s for s in case.history.steps if s.action != "SMELL_HEAT"]
            self._trace(case, "decided", "lifted")
        elif event == "take_over" and case.state in OPEN and case.state != "human":
            case.state, case.step = "human", None
            self._trace(case, "decided", "take_over")
        elif event == "hand_back" and case.state == "human":
            case.state, case.wake = "working", True
            self._trace(case, "decided", "hand_back")
        elif event == "retire_socket" and case.state in OPEN and socket and socket <= site.station.sockets:
            if socket in site.retired:
                raise Refused(409, "not_now")
            site.retired.add(socket)
            case.places.add(socket)  # it stays in the case until current is measured there
            self._trace(case, "decided", "retired", socket=socket)
            if not self._called(case):
                self._dispatch(case, Step("DISPATCH", ("charger",)))
            if case.state != "human":
                case.wake = True
        else:
            raise Refused(409, "not_now")
        site.event = self.changed = True
        self.store.commit()

    # Records -----------------------------------------------------------------------------------------

    def _trace(self, case: Case, kind: str, key: str, claim: Claim | None = None, **values: Any) -> None:
        self._row(case, kind, trace(key, **values), claim=claim)

    def _row(
        self, case: Case, kind: str, text: tuple[str, str], options: tuple = (), claim: Claim | None = None
    ) -> None:
        row = {
            "n": len(case.trace) + 1, "ts": self.clock or time.time(), "kind": kind, "text_en": text[0],
            "text_hi": text[1], "belief": [{"cause": c, "p": round(float(p), 4)} for c, p in top(case.belief, 5)],
            "options": [{"action": str(o.step), "cost_min": round(o.cost_min, 1), "chosen": o.chosen} for o in options],
            **({"claim": asdict(claim)} if claim else {}),
        }
        case.trace.append(row)
        self.store.trace(case.id, row)
        self.store.case(self.room, {
            "id": case.id, "station": case.station, "opened": case.opened, "opened_by": case.opened_by,
            "state": case.state, "places": sorted(case.places), "causes": case.causes, "technician": case.technician,
        })
