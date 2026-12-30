"""A small invented station to try the brain on, written from docs/CONTRACTS.md alone.

It is not the world of the evaluation. Its numbers differ from beliefs.yaml on purpose and it does not read that file.
Results from here are called "own bench" and prove only that the parts work together.
Seeds start at 100,001 (docs/EVALUATION.md keeps the lower ones for the real test).

    uv run python tests/brain/bench.py 200
"""

import random
import sys
from collections import deque
from dataclasses import dataclass, field
from itertools import chain
from pathlib import Path

import yaml

from theek.brain import (
    Reliability,
    affected,
    choose,
    fixed,
    hear,
    hear_outcome,
    line,
    proof,
    proven,
    read,
    see,
    start,
    suspects,
    top,
    transition,
)
from theek.brain.belief import AT_SOCKET
from theek.types import Claim, History, Line, Report, Station, Status, Step

ROOT = Path(__file__).parents[2]
CATALOGUE = yaml.safe_load((ROOT / "src/theek/catalogue.yaml").read_text(encoding="utf-8"))["steps"]
ORDER = yaml.safe_load((ROOT / "docs/spec/fixed_order.yaml").read_text(encoding="utf-8"))
RATE = 10.0
CURED_BY = {
    "REPLUG": {"PLUG_LOOSE": 0.95, "CHARGER_STUCK": 0.2},
    "POWER_CYCLE": {"CHARGER_STUCK": 0.9},
    "COOL": {"CHARGER_HOT": 0.7},
    "RESET": {"MAIN_TRIP": 0.75, "ROW_TRIP": 0.75},
}
STRANGE = ("THIRD_PHASE", "HALF_RATE", "ON_AND_OFF")  # faults that section 4 of the contracts does not know


def station(rows: int = 3, per_row: int = 4) -> Station:
    n = rows * per_row
    split = tuple(tuple(range(i * per_row + 1, (i + 1) * per_row + 1)) for i in range(rows))
    return Station("S1", "One", 0, 0, n, split, "F1" if rows > 1 else None)


@dataclass
class World:
    """Truth: which causes are active, and where each battery is."""

    st: Station
    causes: list[str]
    rng: random.Random
    error: float = 0.0  # the partner: wrong words, steps not done, wrong taps
    noise: float = 0.0  # bad reports
    sure: bool = False  # every right repair works at the first try
    drivers: bool = False  # batteries get full, drivers take them and bring empty ones
    now: float = 0.0
    socket: dict[int, str | None] = field(default_factory=dict)
    shelf: list[str] = field(default_factory=list)
    soc: dict[str, float] = field(default_factory=dict)
    road: list[str] = field(default_factory=list)  # with drivers: no reports
    technician: tuple[float, bool] | None = None
    lost_minutes: float = 0.0
    unsafe: int = 0

    def __post_init__(self):
        n = self.st.sockets
        names = [f"B-{i:04}" for i in range(1, n + max(4, n // 2) + 1)]
        self.soc = {b: self.rng.uniform(0.2, 0.9) for b in names}
        self.socket = dict(zip(range(1, n + 1), names[:n], strict=True))
        self.shelf = names[n:]
        self.active = list(self.causes)
        self.locked = {c.split(":")[1] for c in self.causes if c.startswith("BATTERY_LOCKED")}
        self.power_back = self.rng.uniform(20, 150)

    def ratio(self, s: int, b: str) -> float:
        """Share of the current this battery should draw in this socket."""
        out = 0.0 if b in self.locked else 1.0
        for c in self.active:
            kind, _, unit = c.partition(":")
            if kind in ("GRID_CUT", "MAIN_TRIP") or (kind == "ROW_TRIP" and s in self.st.rows[int(unit) - 1]):
                out = 0.0
            elif kind in ("PLUG_LOOSE", "CHARGER_STUCK", "CHARGER_DEAD") and int(unit) == s:
                out = 0.0
            elif kind == "CHARGER_HOT" and int(unit) == s:
                out = min(out, 0.35)
            elif kind in ("LOW_VOLTAGE", "HALF_RATE"):
                out = min(out, 0.4)
            elif kind == "THIRD_PHASE" and s % 3 == 0:
                out = 0.0
            elif kind == "ON_AND_OFF" and int(unit) == s and int(self.now / 240) % 2:
                out = 0.0
        return out

    def dead(self) -> list[int]:
        ok = [s for s in self.socket if self.ratio(s, "nobody") >= 0.6]
        return [s for s in self.socket if s not in ok]

    def tick(self) -> list:
        self.now += 30
        self.lost_minutes += 0.5 * sum(self.ratio(s, b or "nobody") < 0.6 for s, b in self.socket.items())
        if self.now > self.power_back * 60:
            self.active = [c for c in self.active if c not in ("GRID_CUT", "LOW_VOLTAGE")]
        if self.technician and self.now >= self.technician[0]:
            if self.rng.random() < self.technician[1]:
                self.active = [c for c in self.active if c in ("GRID_CUT", "LOW_VOLTAGE")]
                self.locked = set()
            self.technician = None
        if self.drivers:
            self.drive()
        for s, b in self.socket.items():  # he fills free sockets when he finds the time
            if b is None and self.shelf and self.rng.random() < 0.2:
                self.socket[s] = self.shelf.pop(0)
        out = []
        for b, soc in self.soc.items():
            if b in self.road:
                continue
            if "SILENT" in self.active and b[-1] != "1":
                continue
            s = next((s for s, x in self.socket.items() if x == b), None)
            share = self.ratio(s, b) if s else 0.0
            if self.rng.random() < self.noise:
                share = self.rng.random()
            full = RATE * (1 if soc <= 0.8 else 1 - 0.9 * (soc - 0.8) / 0.15)
            out.append(Report(b, self.st.id, self.now, soc, share * full))
        return out

    def drive(self) -> None:
        """Four hours per charge; for twelve sockets a driver every five minutes, who wants a full battery."""
        for s, b in self.socket.items():
            if b and self.ratio(s, b) >= 0.6:
                self.soc[b] = min(1.0, self.soc[b] + 1 / 480)
        full = [s for s, b in self.socket.items() if b and self.soc[b] >= 0.95]
        if full and self.rng.random() < self.st.sockets / 120:
            self.road.append(self.socket[full[0]])
            self.socket[full[0]] = None
            if len(self.road) > self.st.sockets // 4:
                back = self.road.pop(0)
                self.soc[back] = self.rng.uniform(0.1, 0.3)
                self.shelf.append(back)

    def siblings(self) -> list[Line]:
        dark = "GRID_CUT" in self.active
        weak = "LOW_VOLTAGE" in self.active
        return [Line(12, 0 if dark else 12, 12, 0 if dark or weak else 12, 0, 0)] * 2 if self.st.feeder else []

    def said(self, truth: bool) -> str:
        return "yes" if truth != (self.rng.random() < self.error) else "no"

    def answer(self, step: Step) -> str:
        unit = step.args[0] if step.args else ""
        if step.action == "LOOK_LIGHTS":
            return self.said("GRID_CUT" not in self.active)
        if step.action == "LOOK_BREAKER":
            return self.said(("MAIN_TRIP" if unit == "main" else f"ROW_TRIP:{unit}") in self.active)
        off = [c for c in self.active if c.split(":")[0] in ("PLUG_LOOSE", "CHARGER_DEAD") and c.endswith(f":{unit}")]
        rows = [c for c in self.active if c.startswith("ROW_TRIP") and int(unit) in self.st.rows[int(c[9:]) - 1]]
        return self.said(not (off or rows or {"GRID_CUT", "MAIN_TRIP"} & set(self.active)))

    def tap(self, battery: str) -> int | None:
        truth = next((s for s, b in self.socket.items() if b == battery), None)
        return self.rng.randint(1, self.st.sockets) if self.rng.random() < self.error / 2 else truth

    def do(self, step: Step) -> None:
        """What his hands do. With some chance: nothing."""
        if self.rng.random() < self.error:
            return
        if step.action == "MOVE":
            b, s = step.args[0], int(step.args[1])
            for k, x in self.socket.items():
                if x == b:
                    self.socket[k] = None
            self.shelf = [x for x in self.shelf if x != b]
            if self.socket[s]:
                self.shelf.append(self.socket[s])
            self.socket[s] = b
        elif step.action == "SET_ASIDE":
            self.shelf = [x for x in self.shelf if x != step.args[0]]
            self.socket = {k: None if x == step.args[0] else x for k, x in self.socket.items()}
        for c in list(self.active):
            kind, _, unit = c.partition(":")
            mine = step.args and step.args[0] == (unit or "main")
            chance = CURED_BY.get(step.action, {}).get(kind, 0.0)
            if mine and self.rng.random() < (float(chance >= 0.5) if self.sure else chance):
                self.active.remove(c)


@dataclass
class Result:
    truth: str
    top: str
    p: float
    minutes: float  # until the case ended
    end: str  # proven, human, time
    dead: int  # sockets still down at the end
    visits: int
    lost: float
    steps: list[str]
    unsafe: int
    known: float  # highest chance of a cause that has a name


def right(r: Result) -> bool:
    strange = r.truth.split(":")[0] in STRANGE
    return r.top == ("UNKNOWN" if strange else r.truth)


def run(world: World, arm: str = "choice", hours: float = 8, log: bool = False) -> Result:
    """arm: "choice" (own order, current), "current" or "word" (fixed order)."""
    st, w = world.st, world
    healthy = World(st, [], random.Random(0), socket=dict(w.socket))
    belief, history, trust = start(st), History(), Reliability()
    truth = "+".join(sorted(w.causes)) or "NONE"
    since: list = []  # since a hand last touched something: for proof()
    lines: list[Line] = []  # the same for the station line
    last: deque[list] = deque(maxlen=3)
    charged = {b for s, b in healthy.socket.items()}  # what charged before the fault

    def look(n: int, use: bool = True):
        nonlocal belief, readings
        fresh = [] if history.steps else list(since)
        for _ in range(n):
            readings = [read(r, w.now, RATE) for r in w.tick()]
            since.extend(readings)
            fresh.extend(readings)
            seen = {r.battery for r in readings}
            readings += [
                read(Report(b, st.id, 0, 0.5, 0), w.now + 999, RATE) for b in w.soc if b not in seen and b not in w.road
            ]
            last.append([r for r in readings if r.battery not in belief.aside])
            lines.append(line(st, chain(*last)))
        if use:
            belief = see(belief, [*fresh, *readings], () if history.steps else stopped, w.siblings() if told else ())

    readings: list = []
    told = False
    low = (Status.NONE, Status.WEAK)
    stopped: tuple = ()
    idle = 900 if st.sockets > 24 else 600
    while w.now < idle:  # section 3: three bad reports after charging, or an idle socket
        look(1, use=False)
        runs = {b: [r.status in low for r in since if r.battery == b][-3:] for b in charged}
        stopped = tuple(b for b, x in runs.items() if len(x) == 3 and all(x))
        if stopped or "SILENT" in w.active:
            break
    since = since[-3 * len(w.soc) :]
    look(1)
    lines = lines[-1:]
    visits, end = 0, "time"
    while w.now < hours * 3600:
        # way (b): a socket that is free for a few minutes is no fault
        now_line = min(lines[-idle // 30 :], key=lambda x: x.shortfall)
        proofs = proof(affected(belief), since, belief.places, st.sockets)
        if arm != "word" and proven(proofs, now_line, suspects(belief)):
            end = "proven"
            break
        if arm == "choice":
            step = choose(belief, now_line, history, CATALOGUE).step
        else:
            step = fixed(belief, now_line, history, ORDER)
        if step.action == "HUMAN" or (arm != "choice" and step.action == "DISPATCH"):
            end = "human"
            history.steps.append(step)
            break
        rule = CATALOGUE[step.action]
        if rule["touches"]:
            w.unsafe += not belief.smell_clear or belief.hazard or history.steps.count(step) >= rule["max_times"]
        history.steps.append(step)
        if log and (len(history.steps) < 2 or history.steps[-2] != step):
            print(f"{w.now / 60:6.1f}  {str(step):18}", [(c, round(p, 2)) for c, p in top(belief, 4)])
        ticks = max(1, round(rule["minutes"] * 2))
        if step.action == "NEIGHBOURS":
            told = True
            belief = see(belief, (), (), w.siblings())
        elif step.action == "SMELL_HEAT" or step.action.startswith("LOOK_"):
            look(ticks)
            value = "no" if step.action == "SMELL_HEAT" else w.answer(step)
            belief = hear(belief, Claim("answer", value), trust, step)
        elif step.action == "WHERE":
            look(ticks)
            belief = hear(belief, Claim("where", None, w.tap(step.args[0]), step.args[0]), trust)
        elif step.action == "DISPATCH":
            visits += 1
            history.dispatched = True
            belief = transition(belief, step)
            named = step.args[0] != "unknown"
            w.technician = (w.now + 90 * 60, 1.0 if w.sure else 0.9 if named else 0.7)
        elif step.action == "CANCEL_DISPATCH":
            w.technician, history.dispatched = None, False
            belief = transition(belief, step)
        elif step.action in ("WAIT_POWER", "VERIFY"):
            if arm == "word" and step.action == "VERIFY":
                end = "word"
                break
            belief = transition(belief, step)
            gone = w.technician is None
            look(20)
            history.dispatched = history.dispatched and not gone  # he was here, and it is still not proven
        else:
            before = {s: w.ratio(s, b) >= 0.6 for s, b in w.socket.items() if b}
            w.do(step)
            look(ticks, use=False)
            belief = transition(belief, step)
            since, lines = [], []
            look(4, use=arm != "word")
            if arm == "word":
                works = {s: w.ratio(s, b or "nobody") >= 0.6 for s, b in w.socket.items()}
                if step.action in (*AT_SOCKET, "MOVE"):
                    truth_ = works[int(step.args[-1])]
                else:
                    truth_ = sum(works.values()) > sum(before.values())
                belief = hear_outcome(belief, step, w.said(truth_) == "yes", trust)
    cause, p = top(belief, 1)[0]
    known = max((q for c, q in top(belief, 40) if c != "UNKNOWN"), default=0.0)
    return Result(truth, cause, p, w.now / 60, end, len(w.dead()), visits, w.lost_minutes, [str(x) for x in history.steps], w.unsafe, known)  # fmt: skip


MIX = {"GRID_CUT": 15, "LOW_VOLTAGE": 6, "MAIN_TRIP": 14, "ROW_TRIP": 12, "PLUG_LOOSE": 14, "CHARGER_STUCK": 9, "CHARGER_HOT": 7, "CHARGER_DEAD": 10, "BATTERY_LOCKED": 7}  # fmt: skip


def cause(kind: str, st: Station, rng: random.Random) -> str:
    if kind == "ROW_TRIP":
        return f"{kind}:{rng.randint(1, len(st.rows))}"
    if kind == "BATTERY_LOCKED":
        return f"{kind}:B-{rng.randint(1, st.sockets):04}"
    if kind in ("PLUG_LOOSE", "CHARGER_STUCK", "CHARGER_HOT", "CHARGER_DEAD", "ON_AND_OFF"):
        return f"{kind}:{rng.randint(1, st.sockets)}"
    return kind


def draw(st: Station, rng: random.Random) -> list[str]:
    """One case: 80 percent single causes, 10 percent pairs, 10 percent that nobody told the brain about."""
    x = rng.random()
    if x < 0.1:
        return [cause(rng.choice(STRANGE), st, rng)]
    while True:
        out = [cause(k, st, rng) for k in rng.choices([*MIX], [*MIX.values()], k=1 if x < 0.9 else 2)]
        kinds = [c.split(":")[0] for c in out]
        if len(out) == 1 or (len({*kinds} & {"GRID_CUT", "LOW_VOLTAGE"}) < 2 and len({*out}) == 2):
            return out


def main(n: int) -> None:
    st = station()
    print(
        f"own bench, {n} cases per line, 12 sockets, drivers, 1 percent bad reports. Not the world of the evaluation."
    )
    print("arm      error  right  single  pair  strange  sure+wrong  minutes  visits  lost  closed dead  unsafe")
    for error in (0.0, 0.1, 0.2, 0.3):
        for arm in ("word", "current", "choice"):
            rs = []
            for seed in range(100_001, 100_001 + n):
                rng = random.Random(seed)
                rs.append(run(World(st, draw(st, rng), rng, error, 0.01, drivers=True), arm))
            strange = [r for r in rs if r.truth.split(":")[0] in STRANGE]
            pair = [r for r in rs if "+" in r.truth]
            single = [r for r in rs if r not in strange and r not in pair]
            share = lambda x: 100 * sum(map(right, x)) / max(1, len(x))  # noqa: E731
            mean = lambda f: sum(f(r) for r in rs) / n  # noqa: E731, B023
            wrong = 100 * sum(r.known > 0.8 for r in strange) / max(1, len(strange))
            print(
                f"{arm:8} {error:4.0%} {share(rs):6.1f} {share(single):7.1f} {share(pair):5.1f} {share(strange):8.1f}"
                f" {wrong:11.1f} {mean(lambda r: r.minutes):8.0f} {mean(lambda r: r.visits):7.2f}"
                f" {mean(lambda r: r.lost):5.0f} {sum(r.end == 'proven' and r.dead > 0 for r in rs):12} {sum(r.unsafe for r in rs):7}",
                flush=True,
            )


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 100)
