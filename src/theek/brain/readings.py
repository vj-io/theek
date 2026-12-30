"""From battery reports to readings, a station line and proof. docs/CONTRACTS.md, sections 3 and 6."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace

from theek.types import Line, Proof, Reading, Report, Station, Status

FULL_FROM = 0.95
TAPER_FROM = 0.80
PERIOD_S = {"sim": 30.0, "laptop": 1.0, "browser": 1.0}
REPORTS_NEEDED = 3
# A battery without a report for two periods may have left with a driver, and the next one may stand in its socket.
# It counts as drawing no longer: two batteries after each other are not two sockets.
DRAWS_FOR_S = 2 * PERIOD_S["sim"]
LOW = (Status.WEAK, Status.NONE)


@dataclass(frozen=True, slots=True)
class Place:
    """Where a battery is, and what we know it from.

    source: "fell" it stopped charging here, socket unknown; "told" somebody tapped or was asked to put it there;
    "measured" its current changed when that socket was touched; "together" it came back with the others after a
    reset or a power cut, so its own socket works, whichever it is.
    """

    socket: int | None
    source: str
    trust: float = 1.0


def expected_a(soc: float, rate: float) -> float:
    """Full rate up to 0.80, then a straight line down to a tenth of it at 0.95."""
    if soc <= TAPER_FROM:
        return rate
    return rate * (1 - 0.9 * min(1.0, (soc - TAPER_FROM) / (FULL_FROM - TAPER_FROM)))


def read(report: Report, now: float, rate: float) -> Reading:
    """rate: what a battery with much room draws from a healthy charger, in ampere."""

    def made(status: Status, ratio: float | None = None, basis: str = "current") -> Reading:
        return Reading(report.battery, status, report.ts, report.soc, ratio, basis, report.temp_c)

    if now - report.ts > 3 * PERIOD_S[report.source]:
        return made(Status.SILENT)
    if report.source != "sim":  # a real device: mains present proves the path at every charge level
        if report.mains is None:
            return made(Status.SILENT, basis="mains")
        if not report.mains:
            return made(Status.NONE, basis="mains")
        return made(Status.CHARGING, basis="current" if (report.current_a or 0) > 0 else "mains")
    if report.soc >= FULL_FROM:
        return made(Status.FULL)
    if report.current_a is None:
        return made(Status.SILENT)
    ratio = report.current_a / expected_a(report.soc, rate)
    return made(Status.CHARGING if ratio >= 0.6 else Status.WEAK if ratio >= 0.1 else Status.NONE, ratio)


def most(said: list[Status]) -> Status:
    """What most of the last three reports say. Without a majority the last one counts, but not for charging."""
    x = said[-3:]
    return max(reversed(x), key=lambda s: (x.count(s), s is not Status.CHARGING))


def line(layout_station: Station, readings: Iterable[Reading]) -> Line:
    """Give the last three readings of every battery: what most of them say counts, so one bad report hides no fault.

    One reading each works too. Leave out batteries that were set aside: they want charge but must not get it.
    """
    said: dict[str, list[Status]] = {}
    heard: dict[str, float] = {}
    for r in sorted(readings, key=lambda r: r.ts):
        said.setdefault(r.battery, []).append(r.status)
        heard[r.battery] = r.ts
    newest = max(heard.values(), default=0.0)
    count = dict.fromkeys(Status, 0)
    for battery, x in said.items():
        now = most(x)
        if now is not Status.CHARGING or newest - heard[battery] < DRAWS_FOR_S:
            count[now] += 1
    drawing = count[Status.CHARGING]
    wanting = drawing + count[Status.WEAK] + count[Status.NONE]
    out = Line(layout_station.sockets, 0, wanting, drawing, count[Status.FULL], count[Status.SILENT])
    return replace(out, working=out.sockets - out.shortfall)


def proof(
    affected: Iterable[int], readings_since: Iterable[Reading], socket_map: Mapping[str, Place], sockets: int = 0
) -> list[Proof]:
    """What each affected socket has shown since the last step. Only current counts, never a tapped place.

    A socket is proven by the battery measured in it. Without such a battery there are two proofs by counting:
    batteries that came back together, and more batteries charging at once than the other sockets can hold
    (give `sockets` for that one).
    """
    affected = sorted(set(affected))
    history: dict[str, dict[float, Reading]] = {}
    for r in readings_since:
        history.setdefault(r.battery, {})[r.ts] = r
    runs = {b: _run([rs[ts] for ts in sorted(rs)]) for b, rs in history.items()}
    newest = max((max(rs) for rs in history.values()), default=0.0)

    def shown(socket: int, battery: str | None, ok: bool = True) -> Proof:
        reports, basis = runs.get(battery, (0, "current"))
        return Proof(socket, battery, reports, REPORTS_NEEDED, ok and reports >= REPORTS_NEEDED, basis)

    measured: dict[int, str] = {}
    for b, p in sorted(socket_map.items()):
        if p.source == "measured" and p.socket in affected:
            if p.socket not in measured or runs.get(b, (0,))[0] > runs.get(measured[p.socket], (0,))[0]:
                measured[p.socket] = b
    # a place that was only tapped proves nothing, but a battery without current there says that the socket is not done
    stopped = {p.socket for b, p in socket_map.items() if b in history and history[b][max(history[b])].status in LOW}
    proofs = {s: shown(s, b, s not in stopped) for s, b in measured.items()}
    placed = {p.ok and p.battery for p in proofs.values()}
    # counting only works for batteries that charge at the same time: two can use one socket after each other
    drawing = [
        b
        for b, (n, _) in sorted(runs.items())
        if n >= REPORTS_NEEDED and b not in placed
        if newest - max(history[b]) < DRAWS_FOR_S
        if most([history[b][ts].status for ts in sorted(history[b])]) is Status.CHARGING
    ]
    together = [b for b in drawing if b in socket_map and socket_map[b].source == "together"]
    beyond = len(drawing) - (sockets - len(affected)) if sockets else 0
    by_count = together if len(together) >= beyond else drawing[-beyond:]
    left = [s for s in affected if s not in proofs or not proofs[s].ok]
    if len(by_count) >= len(left):
        proofs |= {s: shown(s, b) for s, b in zip(left, by_count, strict=False)}
    return [proofs.get(s) or shown(s, None, ok=False) for s in affected]


def _run(readings: list[Reading]) -> tuple[int, str]:
    """Longest row of charging reports, or nothing if the battery has stopped again since."""
    best = now = 0
    for r in readings:
        now = now + 1 if r.status is Status.CHARGING else 0
        best = max(best, now)
    if readings[-1].status in LOW:
        best = 0
    return best, readings[-1].basis


def proven(proofs: list[Proof], now_line: Line, suspects: Iterable[str] = ()) -> bool:
    """The closing rule: every affected socket has shown current and nobody who wants to charge is left without.

    now_line: with drivers about, the line with the smallest shortfall since the last step, not older than the ten or
    fifteen minutes of way "b". A socket that is free for a moment is no fault, and among forty one always is.
    suspects: batteries that stopped, have not charged since and may be the fault (way "a" of the contracts is open).
    """
    return bool(proofs) and all(p.ok for p in proofs) and now_line.shortfall == 0 and not list(suspects)
