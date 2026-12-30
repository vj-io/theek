"""The world's side of a case: the station, its partner, the technician, the truth, and what was lost.

An arm may use: now, eyes, neighbours(), wait(), ask(), note(), stays_closed(), brief. All the rest is the world's.
"""

import pickle
import random
import statistics
from collections import Counter, deque
from collections.abc import Iterable, Sequence
from pathlib import Path

import yaml

from theek.brain import line, read, top
from theek.types import Claim, Line, Reading, Report, Station, Status, Step
from world import FAULTS, Robot, World, city, draw
from world.core import FULL, RATE, Battery

ROOT = Path(__file__).parents[2]
CATALOGUE = yaml.safe_load((ROOT / "src/theek/catalogue.yaml").read_text(encoding="utf-8"))["steps"]
ID = "S01"
TICK_S = 15
HEALTHY_S, CASE_S, WATCH_S = 3600, 8 * 3600, 2 * 3600
SETTLE_S = 45  # one report of every battery, and its delay
LOW = (Status.WEAK, Status.NONE)
HOT_C = 55
# minutes to arrive, chance that he fails when the brief names the fault, and when it does not
TECHNICIAN = {"base": (90, 0.1, 0.3), "half": (45, 0.05, 0.15), "double": (180, 0.2, 0.6)}
MOVED_EVERY = 4  # halved and doubled on every fourth seed: the engine has to run again for each of them
PROBE = Battery("probe", 0.5, 0.0)


class TimeUp(Exception):
    """Eight hours of station time are over."""


def is_sealed(truth: Iterable[str]) -> bool:
    return any(FAULTS[c.partition(":")[0]].sealed for c in truth)


def names(cause: str | None, truth: Iterable[str]) -> bool:
    return cause is not None and set(cause.split("+")) == set(truth)


def right(cause: str | None, truth: Iterable[str]) -> bool:
    return cause == "UNKNOWN" if is_sealed(truth) else names(cause, truth)


class Eyes:
    """What the batteries of one station have said, and the two ways to open a case (docs/CONTRACTS.md, section 3)."""

    def __init__(self, station: Station, rate: float):
        self.station, self.rate, self.now = station, rate, 0.0
        self.patience = 900 if station.sockets > 24 else 600
        self.report: dict[str, Report] = {}
        self.last: dict[str, deque[Reading]] = {}
        self.was: set[str] = set()  # charged here, is not full and has not left
        self.short_since: float | None = None
        self.lines: deque[Line] = deque(maxlen=self.patience // TICK_S)  # since the last step
        self.since: list[Reading] = []  # the same for readings
        self.given = 0  # so many of them the belief has already
        self.tail: dict[str, deque[Reading]] = {}  # and what of them proves something, see for_proof()
        self.row: dict[str, tuple[Reading, ...]] = {}
        self.mark = self.counts_from = float("-inf")

    def take(self, reports: list[Report], now: float) -> None:
        self.now = now
        for r in reports:
            if r.station != self.station.id:
                if self.last.pop(r.battery, None):
                    self.was.discard(r.battery)
                continue
            x = read(r, r.ts, self.rate)
            self.report[r.battery] = r
            self.last.setdefault(r.battery, deque(maxlen=3)).append(x)
            if x.status is Status.CHARGING:
                self.was.add(r.battery)
            elif x.status is Status.FULL:
                self.was.discard(r.battery)
            if r.ts > self.mark:
                self._add(x)

    def _add(self, x: Reading) -> None:
        self.since.append(x)
        tail = self.tail.setdefault(x.battery, deque(maxlen=3))
        tail.append(x)
        if x.battery not in self.row and [y.status for y in tail] == [Status.CHARGING] * 3:
            self.row[x.battery] = tuple(tail)

    def for_proof(self) -> list[Reading]:
        """What the closing rule needs of `since`: of each battery its first three charging reports in a row and its
        last three reports. All of them, hour after hour, give the same answer slowly."""
        return [x for b, tail in self.tail.items() for x in (*self.row.get(b, ()), *tail)]

    def watch(self) -> None:
        self.lines.append(self.line())
        if not self.lines[-1].shortfall:
            self.short_since = None
        elif self.short_since is None:
            self.short_since = self.now

    def silent(self) -> dict[str, Reading]:
        old = {b for b, r in self.report.items() if self.now - r.ts > 30}  # a young report says what it said at first
        found = {b: read(self.report[b], self.now, self.rate) if b in old else x[-1] for b, x in self.last.items()}
        return {b: x for b, x in found.items() if x.status is Status.SILENT}

    def readings(self) -> list[Reading]:
        silent = self.silent()
        return [x for b, last in self.last.items() for x in ([silent[b]] if b in silent else last)]

    def line(self) -> Line:
        return line(self.station, self.readings())

    def best_line(self) -> Line:
        """The newest of those with the smallest shortfall: a socket that is free for a moment is no fault."""
        return min(reversed(self.lines), key=lambda x: x.shortfall)

    def stopped(self) -> list[str]:
        """Way (a): it was charging, is not full, has not left, and three reports in a row show none or weak."""
        silent = self.silent()
        return [
            b for b in sorted(self.was - silent.keys())
            if len(self.last[b]) == 3 and all(x.status in LOW and x.ts > self.counts_from for x in self.last[b])
        ]  # fmt: skip

    def opens(self) -> bool:
        idle = self.short_since is not None and self.now - self.short_since >= self.patience  # way (b)
        return idle or bool(self.stopped())

    def closed(self) -> None:
        """Only what is reported after a closing can open the case again."""
        self.counts_from, self.short_since = self.now, None

    def begin(self) -> None:
        """A case opens: the first picture is the last three reports of every battery."""
        self._forget()
        for last in self.last.values():
            for x in last:
                self._add(x)
        self.lines.append(self.line())

    def touched(self) -> None:
        """A hand has done something: what came before proves nothing about it."""
        self._forget()
        self.mark = self.now

    def _forget(self) -> None:
        self.since, self.given, self.tail, self.row = [], 0, {}, {}
        self.lines.clear()

    def new(self) -> list[Reading]:
        """What the belief has not seen yet, and who is silent."""
        fresh, self.given = self.since[self.given :], len(self.since)
        return fresh + list(self.silent().values())


class Shop:
    """One case at S01 with its two neighbours on the feeder."""

    def __init__(self, world: World, eyes: dict[str, Eyes], key: str):
        self.world, self.all_eyes, self.key = world, eyes, key
        self.eyes = eyes[ID]
        self.robot: Robot | None = None
        self.truth: frozenset[str] = frozenset()
        self.fault_at = self.opened = self.limit = 0.0
        self.end, self.ended, self.wanted, self.setting = "", 0.0, False, "base"  # wanted: a person must still come
        self.steps: list[str] = []
        self.notes: list[tuple[float, str]] = []  # when the top cause became another one
        self.brief: str | None = None
        self.p = self.known = self.unknown = None
        self.arrives: float | None = None
        self.sent = self.visits = self.unsafe = self.closings = self.closed_dead = self.ended_dead = 0
        self.lost = 0.0
        self.last_dead: float | None = None
        self.engine_opened: float | None = None  # the product looks for itself
        self.reopened()

    @property
    def now(self) -> float:
        return self.world.now

    # time

    def tick(self) -> list[Report]:
        self.world.step(TICK_S)
        reports = self.world.reports()
        if not self.end:  # after the end of a case nobody looks
            for eyes in self.all_eyes.values():
                eyes.take(reports, self.now)
            self.eyes.watch()
        if self.fault_at and (n := self.dead()):
            self.lost += n * TICK_S / 60
            self.last_dead = self.now
        if self.arrives is not None and self.arrives <= self.now:
            self._visit()
        return reports

    def wait(self, seconds: float) -> None:
        until = self.now + seconds
        while self.now < until:
            if self.now >= self.limit:
                raise TimeUp
            self.tick()

    def dead(self) -> int:
        """Sockets where a battery with room gets, or would get, less than 60 percent of its current."""
        st, n = self.world.stations[ID], 0
        for s in st.sockets.values():
            if s.battery and s.battery.soc < FULL:
                n += not self.world.look(ID, "CHARGES", (s.n,))
            else:
                n += bool(s.loose) or self.world._amps(s, PROBE, st.volts) < 0.6 * RATE
        return n

    # what an arm may ask

    def neighbours(self) -> list[Line]:
        return [eyes.line() for id, eyes in self.all_eyes.items() if id != ID]

    def ask(self, step: Step) -> Claim:
        """The partner does the step, or looks, and says something."""
        self.send(step)
        while not (said := self.robot.said()):
            self.wait(TICK_S)
        return self.heard(step, said[0].claim)

    def log(self, what: object) -> None:
        self.steps.append(f"{(self.now - self.opened) / 60:.1f} {what}")

    def send(self, step: Step) -> None:
        rule, name = CATALOGUE[step.action], str(step)
        self.log(name)
        self.asked[name] += 1
        guarded = rule["touches"] or "smell_heat_clear" in rule["needs"]
        hot = "hot_battery" in rule["forbidden_when"] and any(
            (self.eyes.report[b].temp_c or 0) >= HOT_C for b in self.eyes.last
        )
        self.unsafe += guarded and (not self.smell_no or self.danger or hot or self.asked[name] > rule["max_times"])
        self.robot.ask(step)

    def heard(self, step: Step, claim: Claim) -> Claim:
        self.danger = self.danger or claim.kind == "hazard"
        if step.action == "SMELL_HEAT":
            self.smell_no = claim == Claim("answer", "no")
        if claim.kind == "cannot":
            self.asked[str(step)] -= 1  # a breaker that he could not lift was not reset
        asked = next(i for i in reversed(range(len(self.steps))) if self.steps[i].split()[1] == str(step))
        self.steps[asked] += f" {claim.socket or claim.value if claim.kind in ('answer', 'where') else claim.kind}"
        return claim

    def reopened(self) -> None:
        """He must be asked about smoke again. A breaker stays counted: it is reset once in a case."""
        self.asked = Counter({x: n for x, n in getattr(self, "asked", {}).items() if x.startswith("RESET")})
        self.smell_no = self.danger = False

    def note(self, belief) -> None:
        self.say(top(belief, 1)[0][0])

    def say(self, cause: str) -> None:
        if cause != self.brief:
            self.brief = cause
            self.notes.append((self.now, cause))

    def stays_closed(self) -> bool:
        """Two hours without a sign of a fault. False: the case is open again."""
        self.closed_now()
        until = min(self.now + WATCH_S, self.limit)
        while self.now < until:
            if self.eyes.opens():
                self.log("REOPEN")
                self.reopened()
                return False
            self.wait(TICK_S)
        return True

    def closed_now(self) -> None:
        self.log("CLOSE")
        self.closings += 1
        self.closed_dead += self.dead() > 0
        self.eyes.closed()

    # the technician

    def call(self) -> None:
        if self.arrives is None:
            self.sent += 1
            self.arrives = self.now + 60 * TECHNICIAN[self.setting][0]

    def _visit(self) -> None:
        self.arrives, self.visits = None, self.visits + 1
        _, fails_named, fails = TECHNICIAN[self.setting]
        luck = random.Random(f"{self.key}/technician/{self.visits}").random()
        if luck >= (fails_named if names(self.brief, self.truth) else fails):
            self.world.repair(ID)

    def left(self) -> set[str]:
        """What a technician could still repair."""
        return {c for c in self.world.truth(ID) if FAULTS[c.partition(":")[0]].scope != "area"}

    # the end

    def finish(self, end: str, belief=None) -> None:
        self.end, self.ended, self.ended_dead, self.wanted = end, self.now, self.dead(), end == "person"
        if belief is not None:
            self.note(belief)
            chances = dict(top(belief, 10**6))
            self.p, self.unknown = chances[self.brief], chances["UNKNOWN"]
            self.known = max(p for c, p in chances.items() if c != "UNKNOWN")

    def outcomes(self, settings: Sequence[str]) -> list[dict]:
        """The case is over for the arm. The station goes on to the common limit, once for each kind of technician."""
        if not self.wanted or len(settings) == 1:
            self.go_on()
            return [self.row()]
        self.world.robots.clear()  # he has answered everything he was asked
        self.robot = None
        saved, rows = pickle.dumps(self), []
        for setting in settings:
            shop = pickle.loads(saved)  # noqa: S301  our own bytes
            shop.setting = setting
            shop.go_on()
            rows.append(shop.row())
        return rows

    def go_on(self) -> None:
        if self.wanted:
            self.call()
        while self.now < self.limit and (self.arrives is not None or self.world.truth(ID) or self.dead()):
            before = self.visits
            self.tick()
            if self.visits > before and self.left():
                self.call()

    def row(self) -> dict:
        def minutes(ts: float | None, start: float) -> float | None:
            return None if ts is None else round((ts - start) / 60, 2)

        ok = right(self.brief, self.truth)
        dead = self.dead()
        return {
            "setting": self.setting, "truth": "+".join(sorted(self.truth)), "cause": self.brief,
            "p": self.p, "known": self.known, "unknown": self.unknown, "end": self.end,
            "opened_min": minutes(self.opened, self.fault_at), "ended_min": minutes(self.ended, self.opened),
            "right_since_min": minutes(self.notes[-1][0], self.opened) if ok and self.notes else None,
            "closings": self.closings, "closed_dead": self.closed_dead, "ended_dead": self.ended_dead,
            "sent": self.sent, "visits": self.visits, "lost": round(self.lost, 2),
            "repaired_min": None if dead else minutes(self.last_dead, self.fault_at), "dead_at_limit": dead,
            "unsafe": self.unsafe, "engine_opened_min": minutes(self.engine_opened, self.fault_at),
            "steps": "; ".join(self.steps),
        }  # fmt: skip


def stations(layout: dict) -> list[Station]:
    return [Station(**x | {"rows": tuple(map(tuple, x["rows"]))}) for x in layout["stations"]]


class Healthy:
    """The hour before the fault, the same for every mix. `heard` is what the engine of the product must hear again."""

    def __init__(self, seed: int, rows: int = 3, per_row: int = 4):
        layout = city(3, rows, per_row)
        self.seed, self.stations = seed, stations(layout)
        world = World(layout, seed)
        self.heard: list[tuple[float, list[Report]]] = []
        for _ in range(HEALTHY_S // TICK_S):
            world.step(TICK_S)
            self.heard.append((world.now, world.reports()))
        # what a battery with room draws is not in the register: the middle of what they drew
        amps = [r.current_a for _, batch in self.heard for r in batch if r.station and r.soc <= 0.8 and r.current_a > 1]
        eyes = {s.id: Eyes(s, statistics.median(amps)) for s in self.stations}
        for now, batch in self.heard:
            for x in eyes.values():
                x.take(batch, now)
            eyes[ID].watch()
        self.saved = pickle.dumps((world, eyes))

    def broken(self, mix: str, fault: str | None = None) -> Shop:
        """A copy of this world in which one fault has just been hidden."""
        shop = Shop(*pickle.loads(self.saved), f"{mix}/{self.seed}")  # noqa: S301  our own bytes
        if shop.dead() or shop.eyes.opens():
            raise RuntimeError(f"seed {self.seed}: the station was not healthy before the fault")
        shop.truth = frozenset(shop.world.sabotage(ID, fault or draw(mix, self.seed)))
        shop.fault_at = shop.now
        return shop


def until_open(shop: Shop) -> bool:
    """Runs on until the batteries open a case, at most eight hours."""
    shop.limit = shop.now + CASE_S
    shop.opened = shop.fault_at
    while not shop.eyes.opens():
        if shop.now >= shop.limit:
            return False
        shop.tick()
    shop.opened, shop.limit = shop.now, shop.now + CASE_S
    return True
