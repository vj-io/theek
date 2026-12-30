"""The agent of one room: observe, believe, choose, ask permission, act, observe again.

It is the only writer of cases. Everything here runs on one thread and without `await`, so one call or one look at
a station is never interrupted by another. All case timers run on station time, which comes from the reports alone:
when a room is paused or its feed stops, its cases stand still.
"""

import asyncio
import logging
import re
import statistics
import time
from collections import Counter, deque
from collections.abc import Iterable, Iterator
from dataclasses import asdict, dataclass, field, replace
from heapq import nlargest
from operator import itemgetter
from typing import Any

from theek import drivers as dispatcher
from theek.brain import (
    AREA,
    Belief,
    Place,
    Prior,
    Reliability,
    affected,
    choose,
    first_prior,
    hear,
    learn,
    learn_partner,
    line,
    part_for,
    proof,
    proven,
    read,
    see,
    start,
    suspects,
    top,
    transition,
)
from theek.permit import HOT_C, Facts, refusal
from theek.store import Store
from theek.texts import PART_HI, Refused, cure_words, his_word, trace
from theek.types import Choice, Claim, History, Line, Proof, Reading, Report, Station, Status, Step
from theek.words import catalogue, say

log = logging.getLogger("theek")

IN_A_ROW = 3
KEEP_REPORTS = 60  # per battery since the last step, for the proof
IDLE_S, IDLE_LARGE_S, LARGE = 600, 900, 24  # way (b) of opening a case; the longer time above 24 sockets
ALARM_S = 120  # a danger that was heard and not answered by a tap is one
LOOK_S = 15  # a quiet station is looked at this often
QUIET = 500  # of them in one turn of the loop, so that news never waits long: 30,000 stations at real speed, 500 at 60×
BLIND_S = 180  # after a gap in the reports as long as this, idle time is counted from the start again
ASK_S = 300  # no reaction: ask once more, then a person. A breaker is asked for once only
AGAIN_S = 600  # a waiting case is thought about again this often
CALM_S = 60  # stations on one power line go dark and come back a little apart: wait this long after the last change
COOL_S = 600
LAPSES = 2  # so many proven repairs that did not last: somebody with tools must look, and he is not called off
SMELL_S = 1800  # an answer about smoke and smell is good for this long
SILENT_S = 120  # after a step: do not wait longer than this for batteries that say nothing
WATCH_S = 48 * 3600
AHEAD_S = 60  # the clock of the room is at most this far ahead of the second newest battery, and no report further
JUMP_S = 3600  # in a room with one battery nobody can say that its clock is wrong, so such a jump must repeat itself
JUMPS = 10
STALE_S = 600
RATE_A = 10.0  # until the batteries of this room have shown their full rate
RATE_MIN_A = 7.0  # assumption, to be calibrated: where all draw less, all are weak, and that is not the full rate
VISIT_MIN = 90  # assumption, docs/EVALUATION.md
PER_SOCKET = 10  # known batteries per socket in the whole room, a limit on memory
AT_SOCKET = 2.5  # the same at one station, a limit on time: the worst mixture there costs a look of one second
MAX_DRIVERS = 200  # one plan for so many takes half a second
KEEP_CLOSED = 20

BAD = (Status.NONE, Status.WEAK)
SPEAKS = (Status.CHARGING, *BAD)  # full and silent say nothing about a socket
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
    last: tuple[Reading, ...] = ()  # the last three at this station


@dataclass(slots=True)
class Open:
    """A step that is with the partner."""

    id: str  # new each time it is asked
    step: Step
    asked: float
    waits_for: str
    quiet: float  # since when nobody has reacted
    done: float | None = None
    heard_at: int = 0  # number of the last batch of reports when he said it
    again: bool = False
    fixed: bool = False  # he said "it is fine", not only "done"
    before: frozenset[str] = frozenset()  # batteries that charged when he was asked
    heard: str = ""  # the words that sounded like danger, if this question is about them

    @property
    def slow(self) -> float:
        """A charger needs ten minutes to cool down. In that time a silent partner is no missing reaction."""
        return COOL_S if self.step.action == "COOL" else 0


@dataclass(slots=True)
class Case:
    id: str
    station: str
    opened: float
    opened_by: str
    belief: Belief
    state: str = "working"
    since: float = float("-inf")  # last step that may have changed the shop
    fault: bool = False  # batteries showed it: one stopped, or a socket stayed idle
    stopped: set[str] = field(default_factory=set)  # batteries whose stop is in the trace
    idle: int = 0  # the same for idle sockets
    out: set[int] = field(default_factory=set)  # taken out of service in this case, so to be proven too
    fresh: dict[str, deque[Reading]] = field(default_factory=dict)  # what each battery showed since the last step
    told: dict[str, tuple[float, Status]] = field(default_factory=dict)  # newest reading the belief has used
    lines: deque[tuple[float, Line]] = field(default_factory=deque)  # since the last step, see _best
    history: History = field(default_factory=History)
    asked: Counter[str] = field(default_factory=Counter)
    reset: set[str] = field(default_factory=set)  # breakers he was asked to lift: once per case, never again
    lapses: int = 0  # how often a proven repair did not last
    smell_clear: bool = False
    smell_at: float = 0.0  # when he said so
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
    compared: int | None = None  # dark neighbours in the last comparison; None: not compared yet
    thought: tuple = ()  # which stations were dark at the last decision
    darkness: tuple = ()  # and which are now: this one first, then its neighbours
    turned: float = float("-inf")  # when that changed while a neighbour was dark
    cause: str = ""  # the likeliest one when the case was proven
    answers: list[tuple[Step, str]] = field(default_factory=list)
    fixed_at: float | None = None
    technician: dict[str, Any] | None = None
    proof: list[Proof] = field(default_factory=list)
    cured: bool = False  # every affected socket is proven and no battery is in doubt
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
    reliability: Reliability = Reliability()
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
        self.newest: dict[str, float] = {}  # own time of the two newest swap batteries: they make the clock
        self.batteries: dict[str, Battery] = {}
        self.sites = {s.id: Site(s, Line(s.sockets, 0, 0, 0, 0, 0)) for s in stations}
        self.max_batteries = PER_SOCKET * sum(s.sockets for s in stations)
        self.feeders: dict[str, list[Site]] = {}
        for site in self.sites.values():
            if site.station.feeder:
                self.feeders.setdefault(site.station.feeder, []).append(site)
        self.cases: list[Case] = []
        self.by_id: dict[str, Case] = {}
        self.batches = 0
        self.cases_made = self.steps_made = self.odd = 0
        self.dropped: Counter[str] = Counter()
        self.rate, self.rate_at = RATE_A, float("-inf")
        self.prior: Prior = first_prior()
        self.mix: Counter[str] = Counter()
        self.drivers = dispatcher.Drivers()
        self.catalogue = catalogue()
        self.changed = False
        self.v = 0

    # Reports come in -------------------------------------------------------------------------------------------

    def take(self, reports: list[Report], wall: float | None = None) -> int:
        """Keep what is new and possible, count the rest. Returns how many were accepted."""
        wall = time.monotonic() if wall is None else wall
        before = self.clock if len(self.newest) > 1 else None  # of a long batch in order nothing is late
        self._tell_time(reports)
        shared = min(self.newest.values(), default=0.0)  # so late it is for two batteries, or for the only one
        if self.rate_at == float("-inf"):
            self._learn_rate([r.current_a or 0.0 for r in reports if r.source == "sim" and r.soc <= 0.8])
        accepted = 0
        self.batches += 1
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
            if not real and own_ts - self.clock > AHEAD_S:
                self.dropped["jump"] += 1
                continue
            if not real and before is not None and before - own_ts > STALE_S:
                self.dropped["late"] += 1
                continue
            site = self.sites.get(r.station)
            full = site and len(site.batteries) >= AT_SOCKET * site.station.sockets and r.battery not in site.batteries
            if full or b is None and len(self.batteries) >= self.max_batteries:
                self.dropped["too_many"] += 1
                continue
            if real:  # a real device runs on real time, the room perhaps not: it is measured now
                if not self.newest:
                    self.clock = time.time()
                r = replace(r, ts=self.clock)
            elif own_ts > shared:  # beside a report from a minute ahead, the others at its station would look silent
                r = replace(r, ts=shared)
            accepted += 1
            self._reading(r, b, own_ts, wall)
        self.changed = self.changed or accepted > 0
        return accepted

    def _tell_time(self, reports: list[Report]) -> None:
        """The newest swap battery tells the time, but never more than a minute ahead of the second newest.

        So one wrong clock moves nothing. After a gap in the feed all of them jump together, and that is the time.
        """
        told: dict[str, float] = {}
        for r in reports:
            if r.source == "sim":
                told[r.battery] = max(r.ts, told.get(r.battery, r.ts))
        if not told:
            return
        known = len(self.newest)
        self.newest = dict(nlargest(2, (self.newest | told).items(), key=itemgetter(1)))
        first, *second = self.newest.values()
        if second:
            first = min(first, second[0] + AHEAD_S)
        elif known and first - self.clock > JUMP_S and self.odd < JUMPS:
            self.odd += 1
            return
        self.odd = 0
        # The time before the first two batteries was that of a laptop or of one battery: it does not count.
        self.clock = max(self.clock, first) if known == len(self.newest) else first

    def _reading(self, r: Report, b: Battery | None, own_ts: float, wall: float) -> None:
        reading = read(r, r.ts, self.rate)
        if b is None:
            b = self.batteries[r.battery] = Battery(r, reading, own_ts, wall)
            old, before, was_hot = None, None, False
        else:
            old, before, was_hot = b.report.station, b.reading.status, (b.report.temp_c or 0) >= HOT_C
            if before is reading.status is Status.CHARGING and r.source == "sim" and r.soc <= 0.8:
                self.drivers.learn_speed((r.soc - b.report.soc) / (own_ts - b.own_ts) * 3600)
            b.report, b.reading, b.own_ts, b.wall = r, reading, own_ts, wall
        site = self.sites[r.station] if r.station is not None else None
        if old != r.station:
            b.good = b.bad = 0
            b.was = was_hot = False
            before, b.last = None, ()
            if old is not None:
                self._left(self.sites[old], r.battery)
            if site:
                site.batteries.add(r.battery)
        status = reading.status
        b.last = (*b.last[1 - IN_A_ROW:], reading)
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
        if status is Status.CHARGING and r.battery in site.aside:
            self._not_aside(site, r.battery)  # it charges after all
        if site.case and status in SPEAKS and (r.ts > site.case.since or r.source != "sim"):
            site.case.fresh.setdefault(r.battery, deque(maxlen=KEEP_REPORTS)).append(reading)

    def _left(self, site: Site, battery: str) -> None:
        site.batteries.discard(battery)
        self._not_aside(site, battery)
        site.event = True

    def _not_aside(self, site: Site, battery: str) -> None:
        site.aside.discard(battery)
        if site.case:
            site.case.belief = replace(site.case.belief, aside=site.case.belief.aside - {battery})

    def _learn_rate(self, amps: list[float]) -> None:
        """The full rate is not in the asset register: take the middle of what batteries below 0.8 have shown."""
        shown = [a for a in amps if a > 1.0]
        if len(shown) >= IN_A_ROW:
            self.rate = max(RATE_MIN_A, statistics.median(shown))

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
        quiet = 0
        for site in sorted(self.sites.values(), key=lambda s: not s.event):  # where something happened comes first
            case = site.case
            busy = case and (case.alarm or case.state != "watching")
            wake = case and case.wake or busy and self.clock - site.looked >= 1  # one look of the brain is 4 ms
            old = quiet < QUIET and self.clock - site.looked >= LOOK_S
            if site.event or real or wake or old:
                quiet += old
                self.look(site)
                if site.case is not case:
                    self.v += 1  # a new case is shown at once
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
        readings = {b: self.now(b) for b in site.batteries}
        used = [(b, r) for b, r in readings.items() if b not in site.aside]
        whole = line(site.station, [
            x for b, r in used for x in ((r,) if r.status is Status.SILENT else self.batteries[b].last)])
        site.line = self._in_service(site, whole)
        gap = site.line.shortfall
        known = site.short_since[:gap] if unseen <= BLIND_S else []
        site.short_since = known + [self.clock] * (gap - len(known))
        patience = IDLE_LARGE_S if site.station.sockets > LARGE else IDLE_S
        idle = sum(self.clock - since >= patience for since in site.short_since)
        stopped = {
            b for b, r in used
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
        best = self._best(case, whole, patience)
        self._work(site, case, readings, stopped, idle, best)

    def _in_service(self, site: Site, whole: Line) -> Line:
        smaller = replace(whole, sockets=whole.sockets - len(site.retired), held=site.held)
        return replace(smaller, working=smaller.sockets - smaller.shortfall)

    def _best(self, case: Case, now: Line, patience: float) -> Line:
        """The line with the smallest shortfall since the last step, not older than way (b) waits.

        Drivers always leave some socket free for a moment, and that is no fault. Only lines that can still be the
        best are kept: a new one replaces every older one that is not better.
        """
        while case.lines and case.lines[-1][1].shortfall >= now.shortfall:
            case.lines.pop()
        case.lines.append((self.clock, now))
        while case.lines[0][0] < self.clock - patience:
            case.lines.popleft()
        return case.lines[0][1]

    def _work(
        self, site: Site, case: Case, readings: dict[str, Reading], stopped: set[str], idle: int, best: Line
    ) -> None:
        if case.state == "watching" and (stopped or idle):
            self._reopen(case)
            case.lapses += 1
            self._trace(case, "reopened", "reopened")
        darkness = (site.dark, *(s.dark for s in self._near(site)))
        if case.darkness and darkness != case.darkness and any((*darkness[1:], *case.darkness[1:])):
            case.turned = self.clock
        case.darkness, calm = darkness, self.clock - case.turned >= CALM_S
        stands = case.state == "hazard" or case.alarm  # only a person goes on from here, but nothing is forgotten
        out = case.step
        if not stands and out and out.done is None and out.waits_for == "current" and self._came(site, case, out):
            self._done(site, case, out, False)  # current is back before he told us
        if case.state != "watching":
            self._believe(site, case, readings, stopped, calm)
            self._saw(case, stopped, 0 if stands else idle)
        if stands:
            site.short_since.clear()  # he was told to touch nothing, so no socket is idle by a fault
            if case.alarm and self.clock - case.alarm.asked >= ALARM_S:
                self._hazard(site, "decided", "no_answer")
            return
        if case.state == "watching":
            if self.clock - case.watch_from >= WATCH_S:
                self._close(site, case)
            return
        if out and out.done is not None:
            if not self._settled(site, case, out, readings):
                return
            self._outcome(site, case, out)
        self._judge_fixed(site, case, readings)
        if self._proven(site, case, stopped, best):
            self._watch(site, case)
            return
        visit = case.technician and case.technician["state"]
        if case.state == "human" or visit == "arrived" and case.history.dispatched:
            return  # while a person works on it, nobody else gets instructions
        if visit == "done" and not self._after_technician(case, readings):
            return
        if case.step:
            self._waiting(site, case)
            return
        if case.cured and not idle:  # only a socket is free just now. After ten minutes that is a fault of its own
            if case.state == "working":
                case.state = "verifying"
            return
        if calm and (case.wake or self.clock >= case.think_at or case.thought != darkness):
            self._decide(site, case, best, darkness)

    # Opening, proving, closing ---------------------------------------------------------------------------------

    def open(self, site: Site, by: str) -> Case:
        self.cases_made += 1
        docks = self._docks(site)
        belief = replace(start(site.station, self.prior), aside=frozenset(site.aside), places=docks, old_places=docks)
        case = Case(f"{self.room}-{self.cases_made}", site.station.id, self.clock or time.time(), by, belief)
        if by != "partner":  # if he saw something, only current from now on can say otherwise
            for b in site.batteries:
                case.fresh[b] = deque((x for x in self.batteries[b].last if x.status in SPEAKS), maxlen=KEEP_REPORTS)
            if self._near(site):
                case.turned = self.clock  # the next station's reports of the same moment may still be on their way
        site.case = self.by_id[case.id] = case
        self.cases.append(case)
        closed = [c for c in self.cases if c.state == "closed"]
        if len(closed) > KEEP_CLOSED:  # the database keeps them all
            self.cases.remove(closed[0])
            del self.by_id[closed[0].id]
        if by == "partner":
            self._trace(case, "heard", "opened_partner")
        return case

    def _docks(self, site: Site) -> dict[str, Place]:
        """A laptop or phone is a socket itself: its number is the socket, and nobody can carry it to another one."""
        ends = {b: re.search(r"\d+$", b) for b in site.batteries if self.batteries[b].report.source != "sim"}
        numbers = {b: int(m[0]) for b, m in ends.items() if m}
        return {b: Place(n, "measured") for b, n in numbers.items() if 1 <= n <= site.station.sockets}

    def _believe(self, site: Site, case: Case, readings: dict[str, Reading], stopped: set[str], calm: bool) -> None:
        """Every reading is given to the belief once. Silence is news too, and it is as of now."""
        new = []
        for b, r in readings.items():
            before, key = case.told.get(b, (float("-inf"), None)), (r.ts, r.status)
            if key != before:
                case.told[b] = key
                new += [replace(r, ts=self.clock)] if r.status is Status.SILENT else [
                    x for x in self.batteries[b].last if x.ts > before[0]]
        near = self._near(site) if calm and case.compared is not None else []
        dark = sum(s.dark for s in near) if near else case.compared
        if new or dark != case.compared:
            case.belief = see(case.belief, new, stopped, [s.line for s in near])
        if dark != case.compared:
            case.compared = dark
            self._trace(case, "saw", "neighbours", dark=dark, n=len(near))

    def _saw(self, case: Case, stopped: set[str], idle: int) -> None:
        """What the batteries showed goes into the trace, and the agent thinks again."""
        new = stopped - case.stopped
        if new:
            key = "more_stopped" if case.trace else "opened_stopped"
            self._trace(case, "saw", key, n=len(new), batteries=_short(new))
        if idle > case.idle:
            self._trace(case, "saw", "opened_idle", n=idle)
        if new or idle > case.idle:
            case.fault = case.wake = True
        case.stopped, case.idle = set(stopped), idle

    def _proven(self, site: Site, case: Case, stopped: set[str], best: Line) -> bool:
        """The closing rule. Its only inputs are readings; no word reaches it."""
        case.cured = False
        if case.fault or case.out:  # a socket out of service makes the station smaller, but not this rule easier
            readings = [r for rows in case.fresh.values() for r in rows]
            sockets, docks = {*affected(case.belief), *case.out}, self._docks(site)
            if docks.keys() == site.batteries:  # a table of real devices has no other sockets
                sockets &= {p.socket for p in docks.values()}
            case.proof = proof(sockets, readings, case.belief.places, site.station.sockets)
            # Whatever the sockets have shown: one that stopped and still stands in a socket keeps the case open.
            doubt = {*suspects(case.belief), *stopped & case.belief.places.keys()}
            case.cured = bool(case.proof) and all(p.ok for p in case.proof) and not doubt
            return proven(case.proof, best, doubt)
        # Somebody called, but no battery ever stopped: every one that draws must show it from now on.
        drew = sum(len(r) >= IN_A_ROW and all(x.status is Status.CHARGING for x in [*r][-IN_A_ROW:])
                   for r in case.fresh.values())
        return site.line.shortfall == 0 and drew >= site.line.drawing > 0

    def _watch(self, site: Site, case: Case) -> None:
        """The only way into `watching`. Called from one line, behind `_proven`."""
        case.state, case.watch_from, case.step, case.fixed_at = "watching", self.clock, None, None
        site.retired.clear()  # each of them has just been proven
        for b in site.batteries:
            if self.batteries[b].bad >= IN_A_ROW:
                self.batteries[b].was = False  # every socket works, so this one only waits
        case.cause = top(case.belief, 1)[0][0]
        if case.fault:
            self.prior = learn(self.prior, case.cause)
            for part in case.cause.split("+"):
                self.mix[part.partition(":")[0]] += 1
        for step, value in case.answers:
            if step.action == "LOOK_BREAKER" and Step("RESET", step.args) in case.history.steps:
                name = "MAIN_TRIP" if step.args[0] == "main" else f"ROW_TRIP:{step.args[0]}"
                self._judge(site, (value == "yes") == (name in case.cause.split("+")))
        case.answers.clear()
        if case.technician and case.technician["state"] == "sent" and case.lapses < LAPSES:
            self._cancel(case)
        case.belief = transition(case.belief, Step("CLOSE"))
        rest = {p.basis for p in case.proof} or {self.batteries[b].reading.basis for b in case.fresh}
        self._trace(case, "closed", "proven_mains" if "mains" in rest else "proven")

    def _close(self, site: Site, case: Case) -> None:
        """The only way into `closed`: 48 hours of watching without a fault."""
        case.state = "closed"
        site.case = None
        self._trace(case, "closed", "closed")

    def _reopen(self, case: Case) -> None:
        """The same case: the belief keeps its causes, and the cure that did not last counts against the simple one."""
        case.state, case.belief, case.since = "working", transition(case.belief, Step("REOPEN")), self.clock
        for known in (case.stopped, case.out, case.fresh, case.told, case.lines, case.asked):
            known.clear()
        # A breaker is reset once per case, however often the case opens again. Everything else may be asked again.
        comes = case.history.dispatched  # he was not called off, so he still comes
        case.history = History(steps=[s for s in case.history.steps if s.action == "RESET"], dispatched=comes)
        case.fault, case.idle, case.smell_clear = False, 0, False
        case.technician = case.technician if comes else None
        case.compared, case.decision, case.wake = None, "", True

    # One step --------------------------------------------------------------------------------------------------

    def _watched(self, site: Site, case: Case, step: Step) -> set[str]:
        """The batteries whose current shows the result of this step."""
        if step.action == "SET_ASIDE":
            return set()
        if step.action == "MOVE":
            return {step.args[0]}
        places = case.belief.places
        there = step.action != "RESET" and {b for b, p in places.items() if p.socket == int(step.args[0])}
        return there or set(places) or {b for b in site.batteries if self.batteries[b].reading.status in BAD}

    def _touched(self, site: Site, case: Case, step: Step) -> set[str]:
        """The batteries whose proof starts again with this step."""
        where = {b: p.socket for b, p in case.belief.places.items()}
        if step.action == "MOVE":
            return {step.args[0], *(b for b, socket in where.items() if socket == int(step.args[1]))}
        if step.action != "RESET":
            return self._watched(site, case, step)
        rows = site.station.rows if step.args[0] == "main" else [site.station.rows[int(step.args[0]) - 1]]
        behind = {None, *(socket for row in rows for socket in row)}  # None: we cannot tell
        return {b for b in case.fresh if where.get(b) in behind}

    def _came(self, site: Site, case: Case, out: Open) -> set[str]:
        """Batteries of this step that draw now and did not when he was asked."""
        watched = self._watched(site, case, out.step) & site.batteries
        return {b for b in watched if self.batteries[b].good > 1} - out.before  # one report may be wrong

    def _settled(self, site: Site, case: Case, out: Open, readings: dict[str, Reading]) -> bool:
        """Three reports from every battery that can show it are a result, whatever they say.

        His word is faster than the reports. On a busy machine the next batch is all from before he did it.
        """
        watched, cooling = self._watched(site, case, out.step), self.clock < out.done + out.slow
        if watched and self.batches < out.heard_at + 2:
            return False
        waiting = False
        for b in watched:
            if b in readings and readings[b].status in SPEAKS:
                rows = case.fresh.get(b, ())
                waiting |= len(rows) < IN_A_ROW or cooling and self.batteries[b].good < IN_A_ROW
        return not waiting or self.clock >= out.done + out.slow + SILENT_S

    def _outcome(self, site: Site, case: Case, out: Open) -> None:
        step, case.step = out.step, None
        case.wake = True
        case.history.steps.append(step)
        if step.action == "SET_ASIDE":
            self._trace(case, "measured", "aside", battery=_short(step.args))
            return
        if step.action == "MOVE" and step.args[0] in out.before and self.batteries[step.args[0]].good:
            self._trace(case, "measured", "as_before", battery=_short(step.args[:1]))
            return  # neither a failed step nor a wrong word: this battery cannot show where it stands
        came = self._came(site, case, out)
        if came:
            key = "moved_mains" if self._by_mains(came) else "moved"
            self._trace(case, "measured", key, step=cure_words(step), batteries=_short(came))
        else:
            case.history.failed.append(step)
            self._trace(case, "measured", "no_change", step=cure_words(step))
        if out.fixed:
            self._judge(site, bool(came))

    def _waiting(self, site: Site, case: Case) -> None:
        out = case.step
        why = refusal(out.step, self.catalogue, self._facts(site, case), again=True)
        if why:  # the area went dark while the question was open
            case.step, case.wake = None, True
            self._trace(case, "refused", "withdrawn", steps=f"{out.step} ({why})")
        elif self.clock - out.quiet >= ASK_S + out.slow:
            if out.again or out.step.action == "RESET":  # who hears it twice lifts the lever twice
                self._human(case, "no_reaction" if out.again else "no_reaction_reset")
            else:
                out.again = True
                self._ask_again(case, out)
                self._trace(case, "asked", "asked_again", say=_both(out.step))

    def _decide(self, site: Site, case: Case, best: Line, darkness: tuple) -> None:
        case.wake, case.think_at, case.thought = False, self.clock + AGAIN_S, darkness
        if case.smell_clear and self.clock - case.smell_at >= SMELL_S:
            self._smoke_again(case)
        look = Step("DISPATCH", (part_for(case.belief),))
        if case.lapses >= LAPSES and not case.history.dispatched and not refusal(
                look, self.catalogue, self._facts(site, case)):
            self._trace(case, "decided", "lapses", n=case.lapses)
            case.asked["DISPATCH"] += 1
            self._dispatch(case, look)
        if case.lapses >= LAPSES and case.technician and case.technician["state"] == "sent":
            case.state = "waiting_technician"  # the partner has repaired it often enough
            return
        for _ in range(6):  # a comparison and a dispatch may come before the next question
            choice = self._choose(site, case, self._in_service(site, best))
            step = choice.step
            if str(step) != case.decision:
                case.decision, case.options = str(step), choice.options
                self._row(case, "decided", (choice.why_en, choice.why_hi), options=case.options)
                if self.catalogue[step.action]["who"] == "agent":
                    case.asked[step.action] += 1
            if step.action == "HUMAN":
                break
            if self.catalogue[step.action]["who"] == "partner":
                self._ask(site, case, step)
                return
            case.history.steps.append(step)
            if step.action == "NEIGHBOURS":
                near = self._near(site)
                case.compared = sum(s.dark for s in near)
                self._trace(case, "saw", "neighbours", dark=case.compared, n=len(near))
                case.belief = see(case.belief, (), (), [s.line for s in near])
            elif step.action == "DISPATCH":
                self._dispatch(case, step)
            elif step.action == "CANCEL_DISPATCH":
                self._cancel(case)
            else:
                case.belief = transition(case.belief, step)
                comes = case.technician and case.technician["state"] in ("sent", "arrived")
                waits = "waiting_technician" if comes else "verifying"
                cut = step.action == "WAIT_POWER" and case.belief.chance(*AREA) > 0.5  # else nobody can say it is dark
                case.state = "waiting_power" if cut else waits
                return
        self._human(case, "human")

    def _facts(self, site: Site, case: Case) -> Facts:
        near = self._near(site)
        return Facts(
            station=site.station, hazard=case.state == "hazard", smell_clear=case.smell_clear,
            hot_battery=any((self.batteries[b].report.temp_c or 0) >= HOT_C for b in site.batteries),
            area_dark=any(s.dark for s in near) and all(s.dark or not s.line.wanting for s in near),
            batteries=frozenset(site.batteries - site.aside), asked=case.asked, reset=frozenset(case.reset),
            where={b: p.socket for b, p in case.belief.places.items() if p.socket}, retired=frozenset(site.retired),
        )

    def _choose(self, site: Site, case: Case, now: Line) -> Choice:
        """What the brain wants, if the gate lets it through. If not, the brain hears so and chooses again."""
        refused: dict[Step, str] = {}
        facts = self._facts(site, case)
        for _ in range(4):
            stays = [Step("CANCEL_DISPATCH")] if case.lapses >= LAPSES else []
            history = replace(case.history, refused=[*case.history.refused, *refused, *stays])
            choice = choose(case.belief, now, history, self.catalogue)
            why = refusal(choice.step, self.catalogue, facts)
            if why is None:
                break
            refused[choice.step] = why
        else:
            choice = replace(choice, step=Step("HUMAN"))
        said = ", ".join(f"{step} ({why})" for step, why in refused.items())
        if refused and said != case.refusals:
            self._trace(case, "refused", "refused", steps=said)
        case.refusals = said
        return choice

    def _ask(self, site: Site, case: Case, step: Step) -> None:
        if self.catalogue[step.action]["who"] != "partner":
            raise ValueError(f"{step} is not a step for the partner")
        waits = "current" if self.catalogue[step.action]["evidence"] == "current" else "word"
        case.asked[str(step)] += 1
        if step.action == "RESET":  # it counts from here on: he may lift the lever and never say so
            case.reset.add(step.args[0])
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

    def _dispatch(self, case: Case, step: Step) -> None:
        case.history.dispatched, case.belief = True, transition(case.belief, step)
        part = step.args[0]
        case.technician = {"state": "sent", "part": part, "sent": self.clock}
        self._trace(case, "sent", "sent", part=(part, PART_HI.get(part, part)))

    def _cancel(self, case: Case) -> None:
        case.history.dispatched, case.belief = False, transition(case.belief, Step("CANCEL_DISPATCH"))
        case.technician["state"] = "cancelled"
        self._trace(case, "sent", "cancelled")

    def _human(self, case: Case, key: str) -> None:
        case.state, case.step = "human", None
        self._trace(case, "sent", key)

    def _near(self, site: Site) -> list[Site]:
        return [s for s in self.feeders.get(site.station.feeder or "", ()) if s is not site]

    def _after_technician(self, case: Case, readings: dict[str, Reading]) -> bool:
        """He says done. Without current after three reports he is still needed, and the agent goes on as well.

        If no battery stands at a known place without current, only time can tell: the agent waits ten minutes.
        """
        low = [b for b in case.belief.places if b in readings and readings[b].status in BAD]
        if any(len(case.fresh.get(b, ())) < IN_A_ROW for b in low) or not low and self.clock < case.since + AGAIN_S:
            return False
        if low:
            case.technician["state"] = "arrived"
            self._trace(case, "measured", "no_change", step=cure_words(Step("DISPATCH")))
        return True

    def _by_mains(self, batteries: Iterable[str]) -> bool:
        """A real device among them shows that mains is there. That is power, but nobody measured a current."""
        return any(self.batteries[b].reading.basis == "mains" for b in batteries)

    def _judge(self, site: Site, right: bool) -> None:
        """A measurement showed whether the partner was right."""
        site.reliability = learn_partner(site.reliability, right)
        site.judged += 1
        site.right += right

    def _judge_fixed(self, site: Site, case: Case, readings: dict[str, Reading]) -> None:
        if case.fixed_at is None:
            return
        placed = [readings[b] for b in case.belief.places if b in readings and readings[b].status in SPEAKS]
        if placed and all(r.ts >= case.fixed_at + 60 for r in placed):
            right = all(r.status is Status.CHARGING for r in placed)
            self._judge(site, right)
            agrees = "word_right_mains" if self._by_mains(r.battery for r in placed) else "word_right"
            self._trace(case, "measured", agrees if right else "word_wrong")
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
            if kind != "fixed":
                return "noted"
            return "no_current" if not fine else "all_well_mains" if self._by_mains(site.batteries) else "all_well"
        live = out is not None and case.step is out and out.done is None
        if live:
            out.quiet = self.clock  # he reacts: the five minutes start again, but a step is repeated only once
        if kind == "answer" and live and out.waits_for == "current" and claim.value == "yes":
            kind = "done"
        if kind == "unknown" or (kind in ("answer", "where") and not live):
            return None
        self._heard(case, claim)
        if kind == "fixed" and not (live and out.waits_for == "current"):
            case.fixed_at = self.clock
            case.belief = hear(case.belief, claim, site.reliability)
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
            claim = replace(claim, battery=battery)
        elif kind != "answer" or claim.value not in ("yes", "no") or out.waits_for != "word":
            return None
        case.history.steps.append(out.step)
        if out.step.action == "SMELL_HEAT":
            case.smell_clear, case.smell_at = True, self.clock
        elif kind == "answer":
            case.answers.append((out.step, claim.value))
        case.belief = hear(case.belief, claim, site.reliability, out.step)
        self._finish(case)
        return "noted"

    def _heard(self, case: Case, claim: Claim) -> None:
        about = claim.value or (f"socket {claim.socket}" if claim.socket else "")
        what = claim.kind if claim.kind != "answer" else about
        if claim.kind == "where":
            what = about or "shelf"
        claim = replace(claim, value=about if claim.kind == "answer" else None)
        self._trace(case, "heard", "heard", claim, what=his_word(what))

    def _finish(self, case: Case) -> None:
        case.step, case.wake = None, True

    def _done(self, site: Site, case: Case, out: Open, fixed: bool) -> None:
        """He says he did it. The belief keeps both stories, done and not done; now three reports decide."""
        step = out.step
        out.done, out.heard_at, out.fixed = self.clock, self.batches, fixed
        case.since = self.clock
        case.lines.clear()
        for b in self._touched(site, case, step):
            case.fresh.pop(b, None)
        case.belief = transition(case.belief, step)
        if step.action == "SET_ASIDE":
            site.aside.add(step.args[0])

    def _hazard(self, site: Site, kind: str = "heard", key: str = "hazard", **values: str) -> None:
        case = site.case or self.open(site, "batteries" if kind == "measured" else "partner")
        if case.state != "hazard":
            if case.state == "watching":  # what was proven before the danger proves nothing after it
                self._reopen(case)
            case.state, case.step, case.alarm, case.smell_clear = "hazard", None, None, False
            case.belief = replace(case.belief, hazard=True, smell_clear=False)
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
        case.smell_clear, case.belief = False, replace(case.belief, smell_clear=False)
        self._trace(case, "heard", "alarm", Claim("hazard"))
        self.changed = True
        self.store.commit()

    def _smoke_again(self, case: Case) -> None:
        """His "no" was about another time. Before the next touch he is asked again."""
        case.smell_clear, case.belief = False, replace(case.belief, smell_clear=False)
        case.asked["SMELL_HEAT"] = 0
        case.history.steps = [s for s in case.history.steps if s.action != "SMELL_HEAT"]

    def _no_danger(self, case: Case) -> None:
        question, no = case.alarm.step, Claim("answer", "no")
        case.alarm, case.smell_clear, case.smell_at, case.wake = None, True, self.clock, True
        case.history.steps.append(question)
        case.belief = hear(case.belief, no, self.sites[case.station].reliability, question)
        if case.step and case.step.step.action == "SMELL_HEAT":
            case.step = None
        elif case.step:
            self._ask_again(case, case.step)
        self._trace(case, "heard", "heard", no, what=his_word("no"))
        self.changed = True
        self.store.commit()

    def report(self, station: str) -> None:
        site = self.site(station)
        if site.case is None:
            self.open(site, "partner")
        elif site.case.state == "watching":
            self._reopen(site.case)
            self._trace(site.case, "reopened", "reopened_partner")
        else:
            self._trace(site.case, "heard", "opened_partner")
        site.event = self.changed = True
        self.store.commit()

    def _case(self, case_id: str) -> tuple[Site, Case]:
        case = self.by_id.get(case_id)
        if case is None:
            raise Refused(404, "not_found")
        if self.sites[case.station].case is not case or self.clock is None:  # before the first report there is no time
            raise Refused(409, "not_now")
        return self.sites[case.station], case

    def technician(self, case_id: str, event: str) -> None:
        site, case = self._case(case_id)
        now = case.technician["state"] if case.technician else None
        may = ("sent",) if event == "arrived" else ("sent", "arrived")
        if now not in may or case.state == "hazard":
            raise Refused(409, "not_now")
        case.technician["state"] = event
        case.step = None  # while he works, nobody else gets instructions
        case.belief = transition(case.belief, Step("VERIFY"))  # from now on his hands change things, not the partner's
        self._smoke_again(case)
        self._trace(case, "heard", f"tech_{event}")
        if event != "arrived":
            case.history.dispatched = False  # he was here
        if event == "cannot":
            self._human(case, "human")
        elif case.state != "human":  # what a person took over stays with that person
            case.state = "waiting_technician" if event == "arrived" else "verifying"
        if event == "done":
            case.since, case.wake = self.clock, True
            case.fresh.clear()
            case.lines.clear()
            site.retired.clear()  # back in service, and to be proven like the others
        self.changed = True
        self.store.commit()

    def control(self, case_id: str, event: str, socket: int | None = None) -> None:
        site, case = self._case(case_id)
        if event == "lift_hazard" and case.state == "hazard":
            case.state, case.wake = "working", True
            case.belief = replace(case.belief, hazard=False)
            self._smoke_again(case)
            self._trace(case, "decided", "lifted")
        elif event == "take_over" and case.state in OPEN and case.state != "human":
            case.state, case.step = "human", None
            self._trace(case, "decided", "take_over")
        elif event == "hand_back" and case.state == "human":
            case.state, case.wake = "working", True
            self._smoke_again(case)
            self._trace(case, "decided", "hand_back")
        elif event == "retire_socket" and case.state in OPEN and socket and socket <= site.station.sockets:
            if socket in site.retired:
                raise Refused(409, "not_now")
            site.retired.add(socket)
            case.out.add(socket)  # it stays in the case until current is measured there
            self._trace(case, "decided", "retired", socket=socket)
            if not case.history.dispatched:
                case.history.steps.append(Step("DISPATCH", ("charger",)))
                self._dispatch(case, case.history.steps[-1])
            if case.state != "human":
                case.wake = True
        else:
            raise Refused(409, "not_now")
        site.event = self.changed = True
        self.store.commit()

    # Records -----------------------------------------------------------------------------------------

    def _trace(self, case: Case, kind: str, key: str, claim: Claim | None = None, **values: Any) -> None:
        text = trace(key, **values)
        for row in reversed(case.trace if kind == "heard" else ()):
            danger = row.get("claim", {}).get("kind") == "hazard"  # a "no" after it answers a question of its own
            if row["kind"] != "heard" or danger or row["ts"] <= (self.clock or time.time()) - 60:
                break
            if row["text_en"] == text[0]:
                return  # the same word again, and nothing happened in between
        self._row(case, kind, text, claim=claim)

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
            "state": case.state, "cause": case.cause, "technician": case.technician,
        })
