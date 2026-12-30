"""What the agent believes about one station: a chance for every cause, for every pair, and for "something else".

A hypothesis is what broke first; it keeps its name after the repair, so that the case can say what it was. Beside
it runs a flag per cause: still active or over. The belief is a table [hypothesis, flags].

Reports repeat every 30 seconds and say the same thing again. So nothing is multiplied per report: between two steps
(a window) only the first and the last state of each battery count, and a battery that stays as it was while its path
stayed as it was adds nothing. That also makes the order in which reports arrive irrelevant.
"""

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cache, cached_property, lru_cache
from math import comb, factorial
from pathlib import Path

import numpy as np
import yaml

from theek.brain.readings import DRAWS_FOR_S, Place, most
from theek.types import Claim, Line, Reading, Station, Status, Step

B = yaml.safe_load(Path(__file__).with_name("beliefs.yaml").read_text(encoding="utf-8"))

INTACT, LOW, HOT, DEAD, FLAT = range(5)  # state of the path from the wall to a socket; the worst one counts
FACE = {"low": LOW, "hot": HOT, "dead": DEAD}
SEEN_AS = np.array([B["reading"][k] for k in ("intact", "low", "hot", "dead", "unknown")])
AT = {Status.CHARGING: 0, Status.WEAK: 1, Status.NONE: 2}  # full and silent carry no weight
LOW_STATES = (Status.WEAK, Status.NONE)
ALONE = ("UNKNOWN", "NONE", "SILENT")
CHARGER = ("CHARGER_STUCK", "CHARGER_HOT", "CHARGER_DEAD")
AREA = ("GRID_CUT", "LOW_VOLTAGE")
AT_SOCKET = ("REPLUG", "POWER_CYCLE", "COOL")
AWAY_S, AWAY_SOC = 3600, 0.1  # an hour without a word, or less charge than before: the battery may have been away
AT_HAND_S = 600  # a battery that reports at all does so more often than this
AGENT = (
    "NEIGHBOURS", "WAIT_POWER", "DISPATCH", "CANCEL_DISPATCH", "VERIFY", "CLOSE", "HUMAN", "KEEP", "HOLD", "REDIRECT",
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Prior:
    """How often each cause was behind a case, counted: the guesses of beliefs.yaml plus every proven case."""

    counts: Mapping[str, float]
    cases: float
    pairs: float


def first_prior() -> Prior:
    return Prior(**B["prior"])


def learn(prior: Prior, verified_cause: str) -> Prior:
    """Only for causes that a measurement or a technician proved."""
    kinds = [c.split(":")[0] for c in verified_cause.split("+")]
    counts = dict(prior.counts)
    for k in kinds:
        counts[k] = counts.get(k, 0) + 1
    return Prior(counts, prior.cases + 1, prior.pairs + (len(kinds) > 1))


@dataclass(frozen=True, slots=True)
class Reliability:
    """How often this partner's word was right, where a measurement could tell."""

    right: float = B["partner"]["right"]
    wrong: float = B["partner"]["wrong"]

    @property
    def mean(self) -> float:
        return self.right / (self.right + self.wrong)


def learn_partner(reliability: Reliability, was_right: bool) -> Reliability:
    return Reliability(reliability.right + was_right, reliability.wrong + (not was_right))


class Space:
    """All hypotheses for a rack with these rows and n batteries that might be locked. a and b are the two causes.

    Two causes cut a rack into four regions: hit by neither, by a, by b, by both. Inside a region all sockets are
    alike, so the tables need no socket dimension and a rack of 40 costs little more per hypothesis than one of 12.
    """

    def __init__(self, rows: tuple[tuple[int, ...], ...], n: int):
        self.sockets = [s for row in rows for s in row]
        self.kind: list[str] = []
        self.unit: list[int | None] = []  # row number, socket number, or index of the battery
        hits, face, share, self.part = [], [], [], []

        def add(kind: str, unit: int | None, where: Iterable[int], of: int) -> None:
            for name, part in B["effect"].get(kind, {"": 1.0}).items():
                self.kind.append(kind)
                self.unit.append(unit)
                hits.append(np.isin(self.sockets, list(where)))
                face.append(FACE.get(name, FLAT))
                share.append(part / of)
                self.part.append(part)

        for kind in (*AREA, "MAIN_TRIP", "UNKNOWN"):
            add(kind, None, self.sockets, 1)
        for kind in ("NONE", "SILENT"):
            add(kind, None, (), 1)
        if len(rows) > 1:  # with a single row there is no row breaker
            for i, row in enumerate(rows, 1):
                add("ROW_TRIP", i, row, len(rows))
        for kind in ("PLUG_LOOSE", *CHARGER):
            for x in self.sockets:
                add(kind, x, (x,), len(self.sockets))
        for i in range(n):
            add("BATTERY_LOCKED", i, (), n)
        self.at = {x: c for c, x in enumerate(zip(self.kind, self.unit, strict=True))}
        self.share = np.array(share)
        k = self.k = len(self.kind)
        self.lock = [k - n + i for i in range(n)]
        self.hits = np.array([*hits, np.zeros(len(self.sockets), dtype=bool)])  # [cause, socket]; the last is "none"

        i, j = np.triu_indices(k, 1)
        kinds = np.array(self.kind)
        unit = np.array([u or 0 for u in self.unit])
        alone, area, charger = (np.isin(kinds, x) for x in (ALONE, AREA, CHARGER))
        same_charger = charger[i] & charger[j] & (unit[i] == unit[j])  # a charger is in one state
        ok = ~(alone[i] | alone[j] | (area[i] & area[j]) | same_charger)
        self.a = np.concatenate([np.arange(k), i[ok]])
        self.b = np.concatenate([np.full(k, k), j[ok]])  # k means: no second cause
        self.single = self.b == k
        self.unknown = self.kind.index("UNKNOWN")
        flag = np.arange(4)
        self.on_a = np.broadcast_to(flag & 1 > 0, (len(self.a), 4))
        self.on_b = (flag & 2 > 0) & ~self.single[:, None]
        self.region = (self.hits[self.a] + 2 * self.hits[self.b]).astype(np.int8)  # [hypothesis, socket]
        worst = np.array([*face, INTACT], dtype=np.int8)
        self.cat = np.maximum(  # [hypothesis, flags, region]: state of the path
            worst[self.a][:, None, None] * self.on_a[..., None] * (flag & 1),
            worst[self.b][:, None, None] * self.on_b[..., None] * (flag >> 1),
        ).astype(np.int8)
        self.full = np.where(self.single, 1, 3)  # both flags on: how every case starts

    def sizes(self, free: list[int], keep: np.ndarray) -> np.ndarray:
        """[hypothesis, region]: how many of these sockets."""
        part = self.region[keep][:, free]
        return np.stack([(part == q).sum(1) for q in range(4)], 1)

    def path(self, at: int, keep: np.ndarray | slice = slice(None)) -> np.ndarray:
        """[hypothesis, flags]: state of the path to one socket."""
        cat = self.cat[keep]
        return cat[np.arange(len(cat)), :, self.region[keep][:, at]]

    def worst(self, value: Sequence[float], other: float, pick: np.ufunc) -> np.ndarray:
        """[hypothesis, flags]: the value of the active causes, the higher or the lower one, and `other` for none."""
        v = np.array([*value, other])
        return pick(np.where(self.on_a, v[self.a][:, None], other), np.where(self.on_b, v[self.b][:, None], other))

    def by_kind(self, table: Mapping[str, float], pick: np.ufunc) -> np.ndarray:
        return self.worst([table.get(k, table["other"]) for k in self.kind], table["other"], pick)

    def prior(self, prior: Prior, batteries: int = 1, again: Sequence[float] = ()) -> np.ndarray:
        """batteries: how many the station holds. Any of them could be the locked one, not only those we list.

        again: in a case that opens again, a weight for each cause that it is the old one.
        """
        rate = np.array([prior.counts[k] for k in self.kind]) * self.share
        rate[self.lock] *= len(self.lock) / batteries
        if sum(again):
            rate = B["new_fault"] * rate / rate.sum() + (1 - B["new_fault"]) * np.array(again) / sum(again)
        rate = np.append(rate / rate.sum(), 1.0)
        p = rate[self.a] * rate[self.b]
        two = prior.pairs / prior.cases
        p = np.where(self.single, p * (1 - two), p * two / p[~self.single].sum())
        out = np.zeros((len(p), 4))
        out[np.arange(len(p)), self.full] = p
        return out

    @cached_property
    def group(self) -> np.ndarray:
        """Hypotheses with the same name get the same number (low voltage has two faces)."""
        first = {}
        name = [first.setdefault((k, u), i) for i, (k, u) in enumerate(zip(self.kind, self.unit, strict=True))]
        name = np.array([*name, self.k])
        return name[self.a] * (self.k + 1) + name[self.b]


@lru_cache(maxsize=256)
def space_for(rows: tuple[tuple[int, ...], ...], n: int) -> Space:
    return Space(rows, n)


def _when(r: Reading) -> tuple[float, str]:
    return r.ts, r.status


@dataclass(frozen=True, slots=True)
class Seen:
    """What one battery showed in this window. Built from sets, so the order of arrival does not matter."""

    early: tuple[Reading, ...]  # the first two of every status
    recent: tuple[Reading, ...]  # the last three

    def add(self, r: Reading) -> "Seen":
        early = sorted({_when(x): x for x in (*self.early, r)}.values(), key=_when)
        recent = sorted({_when(x): x for x in (*self.recent, r)}.values(), key=_when)
        return Seen(tuple(x for s in AT for x in [y for y in early if y.status is s][:2]), tuple(recent[-3:]))

    @property
    def first(self) -> Status:
        """What it showed at first. One report is no state, unless there is nothing else."""
        twice = [x for i, x in enumerate(self.early) if x.status in [y.status for y in self.early[:i]]]
        return min(twice, key=_when).status if twice else self.state

    @property
    def state(self) -> Status:
        return most([x.status for x in self.recent])

    @property
    def low(self) -> bool:
        """Without current for two reports: long enough to be touched, too long for a bad report."""
        return sum(x.status in LOW_STATES for x in self.early) > 1 or self.state in LOW_STATES


@dataclass(frozen=True, slots=True, eq=False)
class Belief:
    station: Station
    prior: Prior
    space: Space
    base: np.ndarray  # when the window began
    p: np.ndarray  # now; sums to one
    batteries: tuple[str, ...] = ()  # those that may be locked: seen without current when the case opened
    opened: bool = False  # the first readings are part of base
    step: Step | None = None  # the step that began this window
    done: float = 1.0  # chance that he really did it
    before: Mapping[str, Status] = field(default_factory=dict)  # each battery when the window began
    seen: Mapping[str, Seen] = field(default_factory=dict)
    latest: Mapping[str, Reading] = field(default_factory=dict)
    fell: frozenset[str] = frozenset()
    words: Mapping[str, tuple[str, float]] = field(default_factory=dict)  # question: answer, how far to trust it
    old_places: Mapping[str, Place] = field(default_factory=dict)
    places: Mapping[str, Place] = field(default_factory=dict)  # give this to proof()
    old_down: frozenset[int] = frozenset()
    down: frozenset[int] = frozenset()  # sockets where a battery that wants charge got none at the last reading
    hit: frozenset[int] = frozenset()  # every socket that was ever down in this case
    lifted: frozenset[str] = frozenset()  # batteries taken out of their socket to make room for another
    room: Mapping[Status, int] = field(default_factory=dict)  # sockets left free when the window began, see _left
    aside: frozenset[str] = frozenset()  # batteries taken out of use: leave them out of line()
    began: float | None = None  # station time when the window began
    acted: float | None = None  # station time of the last step that was more than watching
    sent: bool = False  # a technician is on his way or was here
    again: Mapping[str, float] = field(default_factory=dict)  # the case was closed: old causes that may be back
    again_at: frozenset[int] = frozenset()  # and the sockets they took down
    hazard: bool = False  # only a person in the control room sets it back
    smell_clear: bool = False

    @property
    def hot(self) -> bool:
        return any((r.temp_c or 0) >= B["hot_c"] for r in self.latest.values())

    @property
    def watched(self) -> float:
        """Minutes since then, on the clock of the reports: how often somebody calls us does not matter."""
        return 0.0 if self.acted is None else (_now(self) - self.acted) / 60

    @property
    def at_hand(self) -> set[str]:
        """Batteries that can show something: not full, and heard now. The others may have left with a driver."""
        now = _now(self)
        return {x for x, r in self.latest.items() if r.status in AT and now - r.ts <= AT_HAND_S}

    def chance(self, *kinds: str, active: bool = True) -> float:
        """That one of these kinds is behind the case, or with active: still is."""
        s = self.space
        want = np.array([*(k in kinds for k in s.kind), False])
        a, b = want[s.a][:, None], want[s.b][:, None]
        return float(self.p[(a & s.on_a) | (b & s.on_b) if active else np.broadcast_to(a | b, self.p.shape)].sum())


def start(layout_station: Station, prior: Prior | None = None) -> Belief:
    prior = prior or first_prior()
    space = space_for(layout_station.rows, 0)
    p = space.prior(prior)
    return Belief(layout_station, prior, space, p, p)


def top(belief: Belief, n: int = 5) -> list[tuple[str, float]]:
    """The likeliest causes, whether still active or already over."""
    s = belief.space
    groups, where = np.unique(s.group, return_index=True)
    p = np.bincount(np.searchsorted(groups, s.group), belief.p.sum(1))
    best = np.argsort(-p, kind="stable")[:n]
    return [(_name(belief, where[i]), float(p[i])) for i in best]


def _name(belief: Belief, h: int) -> str:
    s = belief.space
    return "+".join(sorted(cause_name(belief, c) for c in (s.a[h], s.b[h]) if c < s.k))


def cause_name(belief: Belief, c: int) -> str:
    kind, unit = belief.space.kind[c], belief.space.unit[c]
    if kind == "BATTERY_LOCKED":
        unit = belief.batteries[unit]
    return kind if unit is None else f"{kind}:{unit}"


def affected(belief: Belief) -> list[int]:
    """Sockets that must be proven before the case may close: those seen down, and those the likely cause takes down.

    While nobody knows where a battery stopped, or when no socket can be named at all, that is every socket.
    """
    b = fold(belief)
    s = b.space
    p = np.where(s.a == s.unknown, 0.0, b.p.sum(1)) @ (s.region > 0)  # an unknown cause names no socket
    named = b.hit | {k for k, x in zip(s.sockets, p, strict=True) if x > 0.5}
    lost = any(p.socket is None and b.before.get(x) in LOW_STATES for x, p in b.places.items())
    return sorted(s.sockets if lost or not named else named)


def suspects(belief: Belief) -> list[str]:
    """Batteries that stopped, still draw nothing and may themselves be the fault. Give them to proven().

    Another battery proves the socket, but the one that stopped still stops the next socket. A battery that is silent
    or has left is no open question: silence is unknown, never a fault.
    """
    b = fold(belief)
    s = b.space
    active = np.bincount(s.a, (b.p * s.on_a).sum(1), s.k + 1) + np.bincount(s.b, (b.p * s.on_b).sum(1), s.k + 1)
    low = {x: p for x, p in zip(b.batteries, active[s.lock], strict=True) if b.before.get(x) in LOW_STATES}
    at_hand = b.at_hand
    return [x for x, p in low.items() if p >= B["costs"]["nothing_left"] and x not in b.aside and x in at_hand]


# --- evidence from current -------------------------------------------------------------------------------------------


def see(
    belief: Belief, readings: Iterable[Reading], stopped: Iterable[str] = (), siblings: Iterable[Line] = ()
) -> Belief:
    """stopped: batteries that fell from charging to none or weak. siblings: lines of stations on the same feeder.

    A report from before the last step is no result of that step, so it is left out.
    """
    readings = [r for r in readings if belief.began is None or r.ts > belief.began]
    seen, latest, before = dict(belief.seen), dict(belief.latest), dict(belief.before)
    now = max((r.ts for r in (*readings, *latest.values())), default=0.0)
    for i, ln in enumerate(siblings):
        if ln.wanting:
            readings.append(Reading(f"feeder:{i}", Status.CHARGING if ln.drawing else Status.NONE, now, 0.5))
    places = dict(belief.old_places)
    for r in sorted(readings, key=_when):
        x = r.battery
        if not x.startswith("feeder:"):
            old = latest.get(x, r)
            latest[x] = max(old, r, key=lambda y: (y.ts, y.status is Status.SILENT, y.status))
            early, late = sorted((old, r), key=_when)
            if late.soc < early.soc - AWAY_SOC:  # it was on the road: what we knew of it from before is over
                before.pop(x, None)
                places.pop(x, None)
                if r is early:
                    continue
                seen.pop(x, None)
            elif belief.again and not belief.opened and late.ts - early.ts > AWAY_S:
                places.pop(x, None)  # between closing and opening again nobody may have watched
        if r.status in AT:
            seen[x] = seen.get(x, Seen((), ())).add(r)
    fell = belief.fell | frozenset(stopped)
    new = replace(belief, seen=seen, latest=latest, before=before, fell=fell, old_places=places)
    if _facts(new) == _facts(belief):
        return new
    if not belief.opened:
        # A battery that never charged may be locked too. That only matters when nothing fell, so in the other case
        # these hypotheses are left out: with 75 batteries they would be most of the table and explain nothing.
        here = [b for b in seen if not b.startswith("feeder:")]
        low = [b for b in here if seen[b].low]
        low = tuple(sorted([b for b in low if _in_socket(new, b)] or low))
        space = space_for(belief.station.rows, len(low))
        new = replace(new, batteries=low, space=space)
        again = [belief.again.get(cause_name(new, c), 0.0) * part for c, part in enumerate(space.part)]
        new = replace(new, base=space.prior(belief.prior, max(1, len(here)), again))
    return _settle(replace(new, p=_normal(new.space, _solve(new))))


def _facts(b: Belief) -> tuple:
    """All that _solve and _settle take from the readings. Nothing new here means nothing to compute."""
    return (
        b.fell,
        _radio(b),
        _waited(b),
        _all_draw(b),
        b.old_places,
        _taken(b),
        _left(b, b.before),
        {k: (*_from_to(b, k), _in_socket(b, k), s.low) for k, s in b.seen.items()},
    )


def _now(b: Belief) -> float | None:
    return max((r.ts for r in b.latest.values()), default=None)


def _waited(b: Belief) -> float:
    """Minutes since the window began, on the clock of the reports, in steps of five."""
    now = _now(b)
    return 0.0 if b.began is None or now is None else max(0.0, now - b.began) // 300 * 5


def _all_draw(b: Belief) -> bool:
    """As many batteries draw as there are sockets. Then every socket works, and those that do not draw are in none."""
    now = dict(b.before) | {x: _from_to(b, x)[1] for x in b.seen}
    drawing = [x for x in b.at_hand if now.get(x) is Status.CHARGING and _now(b) - b.latest[x].ts < DRAWS_FOR_S]
    return len(drawing) >= len(b.space.sockets)


def _radio(b: Belief) -> Status | None:
    """More than half of the batteries silent looks like a radio problem, whatever the others say."""
    silent = sum(r.status is Status.SILENT for r in b.latest.values())
    return None if not b.latest else Status.NONE if 2 * silent > len(b.latest) else Status.CHARGING


def _from_to(b: Belief, battery: str) -> tuple[Status, Status]:
    """State when the window began and state now. A battery that fell before we looked began as fallen."""
    s = b.seen[battery]
    first = b.before.get(battery)
    if first is None:
        fell = s.state in LOW_STATES and (battery in b.fell or s.first is Status.CHARGING)
        first = s.state if fell else s.first
    elif sum(r.status is s.state for r in s.recent) < 2 and not battery.startswith("feeder:"):
        return first, first  # one report is no change (a line of another station is already many batteries)
    return first, s.state


def _in_socket(b: Belief, battery: str) -> bool:
    """Was it in a socket when the window began? A battery without current that never charged may stand on the shelf."""
    first, _ = _from_to(b, battery)
    if battery in b.old_places or first is not Status.NONE:
        return True
    return battery not in b.before and (battery in b.fell or b.seen[battery].first is Status.CHARGING)


def _left(b: Belief, was: Mapping[str, Status]) -> Counter[Status]:
    """Batteries that were drawing or weak, so in a socket, and are full or gone now: they made room for others."""
    return Counter(was[x] for x in was if _gone(b, x) and was[x] in (Status.CHARGING, Status.WEAK))


def _gone(b: Belief, battery: str) -> bool:
    r = b.latest.get(battery)
    return r is not None and (r.status is Status.FULL or (r.status in AT and _now(b) - r.ts > AT_HAND_S))


def _came(b: Belief) -> dict[str, Status]:
    """What the batteries read that took a socket in this window. The one that we moved is not among them."""
    out = {}
    for x in b.seen:
        placed = _in_socket(b, x)
        if not (x.startswith("feeder:") or (placed and x in b.before) or (b.step and x in b.step.args)):
            out[x] = _from_to(b, x)[0 if placed else 1]
    return out


def _taken(b: Belief) -> set[int | None]:
    """Sockets with a known battery. A full one goes to the next driver, and another battery takes its socket."""
    return {p.socket for x, p in b.old_places.items() if x not in b.latest or b.latest[x].status is not Status.FULL}


def _normal(space: Space, mass: np.ndarray) -> np.ndarray:
    mass = mass / mass.sum()
    mass[space.unknown, 1] = max(mass[space.unknown, 1], 1e-6)  # "something else" never dies out
    return mass / mass.sum()


@cache
def _changes(r0: int, r1: int) -> np.ndarray:
    """[state of the path before, now]: chance to read r1 now, if the reading was r0."""
    out = np.tile(SEEN_AS[:, r1], (5, 1))
    np.fill_diagonal(out, 1.0 if r0 == r1 else [B["flip"]] * 4 + [SEEN_AS[FLAT, r1]])
    return out


def _solve(b: Belief) -> np.ndarray:
    """The belief now, not normalised: base, times what the window showed, summed over the flags at its beginning."""
    s, base = b.space, b.base
    if not b.opened:
        base = base * _opening(b)[:, None]
    keep = np.flatnonzero(base.max(1) > 1e-12 * base.max())
    base = base[keep]
    cat = s.cat[keep]
    c0, c1 = cat[:, :, None, :], cat[:, None, :, :]  # before and now; the last index is the region
    taken = _taken(b)
    free = [i for i, x in enumerate(s.sockets) if x not in taken] or list(range(len(s.sockets)))
    share = s.sizes(free, keep) / len(free)  # [hypothesis, region]
    # A battery that reads like the one that made room for it tells nothing new: such a socket was there before.
    # Otherwise every driver who brings a battery would speak against the fault once more.
    room, fills = Counter(b.room) + _left(b, b.before), set()
    for x, r in sorted(_came(b).items()):
        if room[r] > 0:
            room[r] -= 1
            fills.add(x)

    # sensors that are not batteries: the stations on the feeder, and the radio
    sensors = [(k, *_from_to(b, k), B["sibling_dark"]) for k in b.seen if k.startswith("feeder:")]
    if radio := _radio(b):
        sensors.append(("radio", b.before.get("radio", radio), radio, B["mostly_silent"]))
    batteries = [x for x in b.seen if not x.startswith("feeder:")]

    def average(x: np.ndarray) -> np.ndarray:
        """Over the sockets a battery of unknown place can be in."""
        return np.einsum("h...q,hq->h...", x, share)

    for key, r0, _, table in sensors:
        if key not in b.before:
            dark = s.by_kind(table, np.maximum)[keep]
            base = base * (dark if r0 is Status.NONE else 1 - dark)
    if b.opened:  # newcomers after the opening: one that draws shows a good socket, one that does not may just wait
        for x in batteries:
            r = _from_to(b, x)[0]
            if x not in b.before and (r is not Status.NONE or x in b.fell) and x not in fills:
                base = base * average(SEEN_AS[c0, AT[r]])[..., 0]

    out = np.zeros((len(s.a), 4))
    moved = b.step is not None and b.step.action == "MOVE"
    new = [x for x in batteries if len({*_from_to(b, x)}) == 2 and (x not in fills or x in b.batteries)]
    changed = new or any(r0 is not r1 for _, r0, r1, _ in sensors)
    if not (changed or moved or _cures(b.step)):
        # nothing changed: the longer it lasts, the less it is the area, whose power comes back by itself
        lasts = np.exp(-_waited(b) / B["area_lasts_minutes"])
        out[keep] = base
        return out * _words(b) * s.by_kind(dict.fromkeys(AREA, lasts) | {"other": 1.0}, np.minimum)

    flow = base[:, :, None] * _over(b)[keep]
    for _, r0, r1, table in sensors:
        dark = s.by_kind(table, np.maximum)[keep]
        now = dark if r1 is Status.NONE else 1 - dark
        stays = 1.0 if r0 is r1 else np.minimum(now, B["flip"])[:, None, :]
        flow *= np.where(dark[:, :, None] == dark[:, None, :], stays, now[:, None, :])
    loose: dict[str, tuple[int, int]] = {}  # in some socket, nobody knows which: reading before and now

    both = c0.astype(np.intp) * 5 + c1

    @cache
    def unplaced(in_socket: bool, i0: int, i1: int) -> np.ndarray:
        """Chance of this change for a battery of unknown place."""
        if not in_socket:  # it came from the shelf into some socket
            return np.broadcast_to(average(SEEN_AS[c1, i1]), flow.shape)
        was = SEEN_AS[:, i0]
        return average((was[:, None] * _changes(i0, i1)).ravel()[both]) / average(was[c0])

    all_draw = _all_draw(b)
    if all_draw:  # no cause we know is left at any socket; something unknown may still come and go
        works = np.where(c1 == FLAT, 1.0, SEEN_AS[c1, 0])
        flow *= np.prod(works ** s.sizes(list(range(len(s.sockets))), keep)[:, None, None], -1)
    turned = still = 0  # batteries that changed, and those that stay without current
    for x in batteries:
        (r0, r1), place = _from_to(b, x), b.old_places.get(x)
        i0, i1 = AT[r0], AT[r1]
        stays = 1.0 if r0 is r1 else B["flip"]
        if moved and b.step.args[0] == x:
            path = s.path(s.sockets.index(int(b.step.args[1])), keep)[:, None, :]
            f = np.broadcast_to(b.done * SEEN_AS[path, i1] + (1 - b.done) * stays, flow.shape)
            locked = b.done * SEEN_AS[DEAD, i1] + (1 - b.done) * stays
            flow *= f
        elif _in_socket(b, x):
            if moved and (place is None or place.socket is None) and r0 is Status.CHARGING and r1 is not r0:
                continue  # it made room for the moved one
            if all_draw and r1 is not Status.CHARGING:
                continue  # another battery has its socket
            turned, still = turned + (r0 is not r1), still + (r0 is r1 and r0 in LOW_STATES)
            f = unplaced(True, i0, i1)
            if place and place.socket is not None:
                path = s.path(s.sockets.index(place.socket), keep)
                here = _changes(i0, i1)[path[:, :, None], path[:, None, :]]
                f = place.trust * here + (1 - place.trust) * f
                flow *= f
            else:
                loose[x] = i0, i1
                continue
            locked = 1.0 if r0 is r1 else SEEN_AS[DEAD, i1]
        elif r1 is Status.NONE:
            continue  # it still waits on the shelf
        else:
            f = np.ones(flow.shape) if x in fills else unplaced(False, i0, i1)
            flow *= f
            locked = SEEN_AS[DEAD, i1]
        if x in b.batteries:  # where this battery is the locked one, its path does not matter
            c = s.lock[b.batteries.index(x)]
            for of, on in ((s.a, s.on_a), (s.b, s.on_b)):
                rows = np.flatnonzero(of[keep] == c)
                was, now = on[keep[rows]][:, :, None], on[keep[rows]][:, None, :]
                over = unplaced(False, i0, i1)[rows]  # it was locked and is free now: the path decides
                right = np.where(now, np.where(was, locked, SEEN_AS[DEAD, i1]), np.where(was, over, f[rows]))
                flow[rows] *= right / f[rows]
    if loose:
        size, types = s.sizes(free, keep), Counter(loose.values())
        chance = _together(size, both, flow > 0, types)
        # Where one of them is the locked one, it explains itself and takes a good socket.
        # ponytail: with two locked batteries only one is taken out here, count both if that pair ever matters
        for kind in sorted(types):
            locks = [s.lock[b.batteries.index(x)] for x, y in loose.items() if y == kind and x in b.batteries]
            for of, on in ((s.a, s.on_a), (s.b, s.on_b)):
                rows = np.flatnonzero(np.isin(of[keep], locks))
                was = np.broadcast_to(on[keep[rows]][:, :, None], (len(rows), 4, 4))
                less = size[rows]
                less[np.arange(len(rows)), np.where(less[:, 0] > 0, 0, less.argmax(1))] -= 1
                rest = _together(less, both[rows], was & (flow[rows] > 0), types - Counter([kind]))
                after = unplaced(False, *kind)[rows]  # it is free now: the path decides
                mine = np.where(
                    on[keep[rows]][:, None, :], 1.0 if kind[0] == kind[1] else SEEN_AS[DEAD, kind[1]], after
                )
                chance[rows] = np.where(was, rest * mine, chance[rows])
        flow *= chance
    if turned:
        # Something unknown may change by itself, but then any number of batteries may follow, and which ones is chance.
        # Without this it would explain "exactly this row came back" as well as the breaker of the row does. And that
        # it changes in the few minutes of our own step is as unlikely as for any other cause.
        at, n = np.flatnonzero(keep == s.unknown), turned + still
        alone = SEEN_AS[FLAT, 0] if b.step is None or b.step.action in AGENT else B["flip"]
        flow[at, 1, 1] *= alone * 2 / (n + 1) / comb(n, turned) * SEEN_AS[FLAT, 0] ** -turned
    out[keep] = flow.sum(1)
    return out * _words(b)


def _together(size: np.ndarray, both: np.ndarray, need: np.ndarray, types: Counter[tuple[int, int]]) -> np.ndarray:
    """[h, flags before, flags now]: chance of all changes of the batteries of unknown place, taken together.

    Two batteries are never in one socket, so "all came back but one" says much more than twelve single changes do.
    size: [h, region]. both: [h, before, now, region] state of the path before and now in one number.
    types: how many batteries read this before and that now.
    """
    out = np.ones(need.shape)
    kinds = tuple(sorted((i0, i1, n) for (i0, i1), n in types.items()))
    if not kinds or not need.any():
        return out
    name = np.random.default_rng(0).integers(1 << 62, size=25)  # their sum tells the racks apart in any order
    code = (size[:, None, None, :] * name[both]).sum(-1)
    _, first, back = np.unique(code[need], return_index=True, return_inverse=True)
    h, now = np.nonzero(need)[0][first], both[need][first]
    chance = []
    for i, paths in zip(h.tolist(), now.tolist(), strict=True):
        rack: Counter[int] = Counter()
        for n, path in zip(size[i].tolist(), paths, strict=True):
            rack[path] += n
        rack[INTACT] += max(0, types.total() - rack.total())  # the asset register is behind
        chance.append(_joint(tuple(sorted(rack.items())), kinds))
    out[need] = np.array(chance)[back]
    return out


@lru_cache(maxsize=100_000)
def _joint(rack: tuple[tuple[int, int], ...], types: tuple[tuple[int, int, int], ...]) -> float:
    """rack: (path before and now, sockets). types: (reading before, reading now, batteries)."""
    want = tuple(n for _, _, n in types)
    was, then = [], []
    for path, n in rack:
        chance = [SEEN_AS[path // 5, i0] for i0, _, _ in types]
        was.append((n, 1.0, chance))
        turn = [_changes(i0, i1)[divmod(path, 5)] for i0, i1, _ in types]
        then.append((n, 1.0, [x * y for x, y in zip(chance, turn, strict=True)]))
    return _spread(then, want) / _spread(was, want)


def _spread(rack: list[tuple[int, float, list[float]]], want: tuple[int, ...]) -> float:
    """Sum over all ways to put these batteries into the sockets. rack: (sockets, weight if empty, weight per type)."""
    a = np.zeros([w + 1 for w in want])
    a[(0,) * len(want)] = 1
    for count, empty, weight in rack:
        for _ in range(count):
            new = a * empty
            for t, w in enumerate(weight):
                to = (slice(None),) * t
                new[(*to, slice(1, None))] += w * a[(*to, slice(-1))]
            a = new
    return float(a[(-1,) * len(want)])


def _cures(step: Step | None) -> bool:
    return step is not None and step.action in B["cure"]


def cures(space: Space, step: Step, batteries: Sequence[str]) -> np.ndarray:
    """[cause]: chance that this step, really done, cures it."""
    out = np.zeros(space.k)
    target = step.args[0]
    if step.action == "SET_ASIDE":
        unit = batteries.index(target) if target in batteries else -1
    else:
        unit = None if target == "main" else int(target)
    for kind, chance in B["cure"][step.action].items():
        if (kind, unit) in space.at:
            out[space.at[kind, unit]] = chance
    return out


def _over(b: Belief) -> np.ndarray:
    """[h, flags before, flags now]: causes end by the step or by themselves, and may return."""
    s = b.space
    partner = b.step is not None and b.step.action not in AGENT
    ends = np.array([B["ends"].get(k, 0.0) for k in s.kind]) * (B["ends_during_step"] if partner else 1.0)
    if _cures(b.step):
        ends = 1 - (1 - ends) * (1 - b.done * cures(s, b.step, b.batteries))
    back = np.array([*(B["returns"].get(k, 0.0) for k in s.kind), 0.0])
    m = np.arange(4)

    def both(ends: np.ndarray) -> np.ndarray:
        ends = np.append(ends, 0.0)
        one = np.stack([np.stack([1 - back, back], -1), np.stack([ends, 1 - ends], -1)], 1)  # [cause, before, now]
        return one[s.a][:, (m & 1)[:, None], m & 1] * one[s.b][:, (m >> 1)[:, None], m >> 1]

    if not b.sent or partner:
        return both(ends)
    came = B["ends_with_technician"]  # he ends every cause that a hand can end, two at once too
    return (1 - came) * both(ends) + came * both(np.where(np.isin(s.kind, (*ALONE[1:], *AREA)), ends, 1.0))


def _opening(b: Belief) -> np.ndarray:
    """[h]: chance of the first picture. Nobody knows which battery is in which socket, so count the ways.

    The batteries that draw, draw weakly or fell are spread over the sockets at random; a hypothesis is good if many of
    these spreads put the drawing ones on good sockets and the fallen ones on bad ones.
    """
    s = b.space
    state = {x: _from_to(b, x)[0] for x in b.seen if not x.startswith("feeder:")}
    if not state:
        return np.ones(len(s.a))
    loose = {x: AT[r] for x, r in state.items() if x not in b.old_places and _in_socket(b, x)}
    if _all_draw(b):
        loose = {x: r for x, r in loose.items() if r == AT[Status.CHARGING]}
    waiting = [x for x in state if x not in loose and x not in b.old_places]
    taken = _taken(b)
    free = [i for i, x in enumerate(s.sockets) if x not in taken]
    every = np.arange(len(s.a))
    size, cat = s.sizes(free, every), s.cat[every, s.full]
    n = np.stack([(size * (cat == c)).sum(1) for c in range(5)], 1)  # sockets by state
    want = np.tile(np.bincount(list(loose.values()), minlength=3), (len(n), 1))
    out = np.ones(len(n))
    for x, c in zip(b.batteries, s.lock, strict=True):  # a locked battery explains itself and fills a socket
        if x in b.old_places:
            continue
        rows = np.flatnonzero((s.a == c) | (s.b == c))
        n[rows, np.where(n[rows, INTACT] > 0, INTACT, DEAD)] -= 1
        if x in loose:
            want[rows, loose[x]] -= 1
            out[rows] *= SEEN_AS[DEAD, loose[x]]
        else:
            out[rows] *= 0.5  # in a socket or on the shelf
    n = np.maximum(n, 0)
    gap = B["idle"]["intact_waiting" if waiting else "intact"]
    code = np.hstack([n, want]) @ (1 << 7 * np.arange(8))  # eight small numbers in one, much faster to sort
    _, first, back = np.unique(code, return_index=True, return_inverse=True)
    keys = np.hstack([n, want])[first]
    ways = [
        _unknown_ways(k[4], tuple(k[5:]), gap) if k[4] else _ways(tuple(k[:4]), tuple(k[5:]), gap)
        for k in keys.tolist()
    ]
    out *= np.array(ways)[back]
    for x, place in b.old_places.items():  # told where it is before the first picture
        if x in state and place.socket is not None:
            at = SEEN_AS[s.path(s.sockets.index(place.socket))[every, s.full], AT[state[x]]]
            out *= place.trust * at + (1 - place.trust) * SEEN_AS[FLAT, 0]
    low = {
        b.old_places[x].socket if x in b.old_places else None
        for x, r in state.items()
        if x not in waiting and r in LOW_STATES
    }
    if low and low <= b.again_at:  # something unknown that is back in its old socket needs no second coincidence
        out[s.unknown] = max(out[s.unknown], SEEN_AS[FLAT, 0] * out.max())
    return out


@lru_cache(maxsize=100_000)
def _ways(sockets: tuple[int, ...], want: tuple[int, ...], gap: float) -> float:
    """Chance that this many batteries [drawing, weak, none], put at random into these sockets, read as they do."""
    total = sum(sockets)
    m = sum(want)
    if m > total:  # more batteries draw than sockets are known: the asset register is behind
        sockets, total = (sockets[0] + m - total, *sockets[1:]), m
    rack = [(n, gap if c == INTACT else B["idle"]["hit"], list(SEEN_AS[c])) for c, n in enumerate(sockets)]
    orders = factorial(want[0]) * factorial(want[1]) * factorial(want[2])
    return _spread(rack, want) * orders * factorial(total - m) / factorial(total)


@lru_cache(maxsize=10_000)
def _unknown_ways(total: int, want: tuple[int, ...], gap: float) -> float:
    """An unknown fault may hit any number of sockets, dead or weak."""
    spread, weak = B["unknown_spread"], B["unknown_weak"]
    out = 0.0
    for n in range(1, total + 1):
        share = spread["any"] / total + spread["one"] * (n == 1) + spread["all"] * (n == total)
        dead, low = _ways((total - n, 0, 0, n), want, gap), _ways((total - n, n, 0, 0), want, gap)
        out += share * ((1 - weak) * dead + weak * low)
    return out


def _settle(b: Belief) -> Belief:
    """Where the batteries are and which sockets are down, as far as current has shown it."""
    places, down = dict(b.old_places), set(b.old_down)
    step = b.step
    socket = None
    if step and step.action in AT_SOCKET:
        socket = int(step.args[0])
    elif step and step.action == "MOVE":
        socket = int(step.args[1])
    back = []
    for x, s in b.seen.items():
        if x.startswith("feeder:"):
            continue
        r0, r1 = _from_to(b, x)
        fell = r0 is Status.CHARGING and r1 is not r0
        if fell or (x not in b.before and _in_socket(b, x) and (r1 in LOW_STATES or s.low)):
            if step and step.action == "MOVE" and (x not in places or places[x].socket is None):
                places.pop(x, None)  # it made room
                continue
            down.add(places.setdefault(x, Place(None, "fell")).socket)
        at = places.get(x)
        if r1 is Status.CHARGING:
            if s.low or r0 in LOW_STATES:
                back.append(x)
            if at and at.socket is not None:
                down.discard(at.socket)
    if step and step.action == "MOVE":
        if step.args[0] in back:
            places[step.args[0]] = Place(socket, "measured")
    elif socket is not None:
        here = [x for x in back if x in places and places[x].socket == socket]
        if step.action == "COOL":
            # Ten minutes are long. A battery from the shelf that is there on his word alone may stand elsewhere by now.
            here = [x for x in here if x in b.batteries]
        lost = [x for x in back if x in places and places[x].socket is None]
        if here or len(lost) == 1:
            places[(here or lost)[0]] = Place(socket, "measured")
            down.discard(socket)
    else:  # a reset, or the power came back: nobody moves half a rack at once
        came = [x for x in back if x in places]
        gone = [x for x in places if b.before.get(x) in LOW_STATES or (x in b.seen and b.seen[x].low)]
        if len(came) >= 2 and 2 * len(came) >= len(gone):
            for x in came:
                places[x] = replace(places[x], source="together")
    down.discard(None)
    hit, lifted = b.hit | down, b.lifted
    if _all_draw(b):
        out = {x for x in places if (_from_to(b, x)[1] if x in b.seen else b.before.get(x)) in LOW_STATES}
        places, down, lifted = {x: p for x, p in places.items() if x not in out}, set(), lifted | out
    return replace(b, places=places, down=frozenset(down), hit=hit, lifted=lifted)


def fold(b: Belief) -> Belief:
    """Close the window: what it showed becomes the base of the next one."""
    if not b.opened and not b.seen:
        return replace(b, step=None)  # nothing measured yet; the words wait for the first readings
    before = dict(b.before) | {x: _from_to(b, x)[1] for x in b.seen}
    room = Counter(b.room) + _left(b, before) - Counter(_came(b).values() if b.opened else ())
    before = {x: r for x, r in before.items() if not _gone(b, x)}
    if _radio(b):
        before["radio"] = _radio(b)
    return replace(
        b, base=b.p, opened=True, before=before, seen={}, fell=frozenset(), words={}, step=None, done=1.0,
        old_places=b.places, old_down=b.down, began=_now(b), room=room,
    )  # fmt: skip


# --- steps -----------------------------------------------------------------------------------------------------------


def transition(belief: Belief, step: Step, done: float | None = None) -> Belief:
    """The world after a step that was reported as done. done: chance that he really did it (his reliability).

    Both stories stay alive: done and cured or not, and never done. The readings that follow decide.
    Say CLOSE when the case is proven and REOPEN when charging stops again, then see() the new picture.
    """
    if step.action == "REOPEN":
        return _reopen(belief)
    b = replace(fold(belief), step=step, done=B["done"] if done is None else done)
    if step.action != "VERIFY" or b.acted is None:
        b = replace(b, acted=_now(b))
    places, before = dict(b.places), dict(b.before)
    if step.action == "MOVE":
        battery, socket = step.args[0], int(step.args[1])
        for x in [x for x, p in places.items() if p.socket == socket and x != battery]:
            del places[x]  # lifted out to make room; without current it only waits
            before[x] = Status.NONE
            b = replace(b, lifted=b.lifted | {x})
        places[battery] = Place(socket, "told", b.done)
    elif step.action == "SET_ASIDE":
        places.pop(step.args[0], None)
        before[step.args[0]] = Status.NONE
        b = replace(b, aside=b.aside | {step.args[0]})
    if step.action in ("DISPATCH", "CANCEL_DISPATCH"):
        b = replace(b, sent=step.action == "DISPATCH")
    b = replace(b, places=places, old_places=places, before=before)
    return replace(b, p=_normal(b.space, _solve(b)))


def _reopen(b: Belief) -> Belief:
    """The same case opens again. It starts like a new one, but it knows what it was and that the cure did not last.

    A loose plug that was pushed in seldom comes back, a dying charger often does. So each old cause counts as much as
    it was believed when the case was closed, times its chance to return. Or this is a new fault.
    """
    s = b.space
    p = b.base if b.step and b.step.action == "CLOSE" else b.p  # what was seen since then is read again now
    in_case = np.bincount(s.a, p.sum(1), s.k + 1) + np.bincount(s.b, p.sum(1), s.k + 1)
    again: Counter[str] = Counter()
    for c, kind in enumerate(s.kind):
        again[cause_name(b, c)] += in_case[c] * B["returns"].get(kind, 0.0)
    places = {x: p for x, p in b.places.items() if p.socket is not None}
    latest = {x: r for x, r in b.latest.items() if x in places}
    return replace(
        start(b.station, b.prior), again=again, places=places, old_places=places, latest=latest, aside=b.aside,
        hazard=b.hazard, smell_clear=False, again_at=b.hit,
    )  # fmt: skip


# --- evidence from words ---------------------------------------------------------------------------------------------


def hear(belief: Belief, claim: Claim, reliability: Reliability, step: Step | None = None) -> Belief:
    """step: the question that a claim of kind "answer" answers. Words move the belief a little and prove nothing."""
    trust = min(0.99, 0.5 + (reliability.mean - 0.5) * claim.confidence)
    if claim.kind == "hazard":
        return replace(belief, hazard=True)
    if claim.kind == "where" and claim.battery is not None:
        return _where(belief, claim.battery, claim.socket, trust)
    if claim.kind == "fixed":
        words = {"fixed": ("yes", trust)}
    elif claim.kind == "answer":
        if step is None:
            raise ValueError("an answer means nothing without the step it answers")
        if step.action == "SMELL_HEAT":  # taken at its word, however unreliable he is; only a clear no allows a touch
            return replace(belief, hazard=belief.hazard or claim.value == "yes", smell_clear=claim.value == "no")
        if claim.value not in ("yes", "no") or not step.action.startswith("LOOK_"):
            return belief
        words = {str(step): (claim.value, trust)}
    else:  # done, cannot, unknown: nothing about the fault; the current will tell
        return belief
    b = replace(belief, words=dict(belief.words) | words)  # the same question again replaces the answer
    return replace(b, p=_normal(b.space, _solve(b)))


def yes(b: Belief, question: str) -> np.ndarray:
    """[h, flags]: chance that the true answer is yes."""
    s = b.space
    action, _, unit = question.partition(":")
    if action == "LOOK_LIGHTS":
        return s.by_kind(B["lights_on"], np.minimum)
    if action == "LOOK_BREAKER":
        t = B["lever_down"]
        mine = [("MAIN_TRIP", None) if unit == "main" else ("ROW_TRIP", int(unit))]
        v = [
            t["tripped"] if x in mine else t["UNKNOWN"] if x[0] == "UNKNOWN" else t["other"]
            for x in zip(s.kind, s.unit, strict=True)
        ]
        return s.worst(v, t["other"], np.maximum)
    if action == "LOOK_LAMP":
        t, at = B["lamp_on"], s.sockets.index(int(unit))
        reach = s.hits[: s.k, at]
        return s.worst([t[k] if r else t["other"] for k, r in zip(s.kind, reach, strict=True)], t["other"], np.minimum)
    if action == "fixed":  # he says that all is well
        return ~alive(s)
    raise ValueError(question)


def alive(s: Space) -> np.ndarray:
    """[h, flags]: is anything still wrong?"""
    return (s.on_a & (s.a != s.kind.index("NONE"))[:, None]) | s.on_b


def _words(b: Belief) -> np.ndarray | float:
    out: np.ndarray | float = 1.0
    for question, (answer, trust) in b.words.items():
        q = yes(b, question)
        q = q if answer == "yes" else 1 - q
        out = out * (trust * q + (1 - trust) * (1 - q))
    return out


def where_is(b: Belief, battery: str) -> tuple[list[int], np.ndarray, np.ndarray]:
    """Sockets it can be in, its chance for each [h, flags, socket], and for the shelf [h, flags]. b must be folded."""
    s = b.space
    known = {x: p for x, p in b.places.items() if p.source == "measured" and x != battery}
    taken = _taken(replace(b, old_places=known))
    free = [i for i, x in enumerate(s.sockets) if x not in taken]
    r = b.before.get(battery)
    w = np.ones((len(s.a), 4, len(free)))
    if r in AT:
        w = np.moveaxis(SEEN_AS[np.stack([s.path(i) for i in free]), AT[r]], 0, -1)
    if battery in b.batteries:
        c = s.lock[b.batteries.index(battery)]
        locked = (s.on_a & (s.a == c)[:, None]) | (s.on_b & (s.b == c)[:, None])
        w = np.where(locked[..., None], SEEN_AS[DEAD, 2], w)
    shelf = 0.0
    if battery not in b.places and r is Status.NONE:
        waiting = sum(
            v is Status.NONE and x not in b.places and x != "radio" and x[:7] != "feeder:" for x, v in b.before.items()
        )
        w, shelf = w / max(1, waiting), 1.0
    total = w.sum(-1) + shelf
    return [s.sockets[i] for i in free], w / total[..., None], shelf / total


def _where(belief: Belief, battery: str, socket: int | None, trust: float) -> Belief:
    b = fold(belief)
    places = dict(b.places)
    if not b.opened:
        if socket is not None:
            places[battery] = Place(socket, "told", trust)
        return replace(b, places=places, old_places=places)
    free, at, shelf = where_is(b, battery)
    down = b.down
    if socket is None:  # he says it is in no socket
        f = trust * shelf + (1 - trust) * (1 - shelf)
        places.pop(battery, None)
        b.before[battery] = Status.NONE
    elif socket not in free:  # current has shown another battery there
        return b
    else:
        right = trust * at[..., free.index(socket)]
        f = right + (1 - trust) / len(free)
        places[battery] = Place(socket, "told", float((b.p * right).sum() / (b.p * f).sum()))
        if b.before.get(battery) in LOW_STATES:
            down = down | {socket}
    p = _normal(b.space, b.p * f)
    return replace(b, base=p, p=p, places=places, old_places=places, down=down, old_down=down, hit=b.hit | down)


def hear_outcome(belief: Belief, step: Step, worked: bool, reliability: Reliability) -> Belief:
    """The arm "word" of docs/EVALUATION.md: call it after transition(belief, step), in place of see().

    The same update as from current, with one difference: whether the battery draws is what he says. His word is a
    reading that is right as often as he is.
    """
    b = belief
    fallen = [x for x, p in b.old_places.items() if b.before.get(x) in LOW_STATES]
    if step.action in AT_SOCKET:
        scope = [x for x, p in b.old_places.items() if p.socket == int(step.args[0])]
    elif step.action == "MOVE":
        scope = [step.args[0]]
    elif step.action == "RESET" and step.args[0] == "main":
        scope = fallen
    elif step.action == "RESET":
        row = b.station.rows[int(step.args[0]) - 1]
        scope = [x for x in fallen if b.old_places[x].socket is None or b.old_places[x].socket in row]
    else:
        return b
    if not scope:
        return b

    def if_read(status: Status) -> np.ndarray:
        r = Reading(scope[0], status, 0.0, 0.5)
        return _solve(replace(b, seen={scope[0]: Seen((), (r, r))}))

    draws, not_ = if_read(Status.CHARGING), if_read(Status.NONE)
    said, other = (draws, not_) if worked else (not_, draws)
    p = _normal(b.space, reliability.mean * said + (1 - reliability.mean) * other)
    sockets = {b.places[x].socket for x in scope if x in b.places} - {None}
    down = b.down - sockets if worked else b.down
    now = Status.CHARGING if worked else Status.NONE
    before = dict(b.before) | {x: now for x in (scope if worked else scope[:1])}
    return replace(
        b, base=p, p=p, before=before, seen={}, step=None, done=1.0, old_places=b.places, down=down, old_down=down
    )
