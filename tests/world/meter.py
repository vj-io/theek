"""The two ways to open a case, read again from docs/CONTRACTS.md section 3. Written for these tests only:
the world is checked against the contract, not against the product's code."""

from theek.types import Report


class Meter:
    """One station, as somebody sees it who has nothing but the reports."""

    def __init__(self, station: str, sockets: int):
        self.station, self.sockets = station, sockets
        self.last: dict[str, Report] = {}
        self.ratio: dict[str, float] = {}
        self.was_charging: set[str] = set()
        self.bad: dict[str, int] = {}  # reports in a row
        self.short_since: float | None = None
        self.longest = 0.0

    def feed(self, r: Report) -> str | None:
        """Way (a). Returns the battery that stopped."""
        b = r.battery
        if r.station != self.station:
            self.last.pop(b, None)
            self.was_charging.discard(b)
            self.bad.pop(b, None)
            return None
        self.last[b] = r
        expected = 25 if r.soc <= 0.8 else 25 - 22.5 * (r.soc - 0.8) / 0.15
        self.ratio[b] = 1.0 if r.soc >= 0.95 else r.current_a / expected
        if r.soc >= 0.95 or self.ratio[b] >= 0.6:
            self.bad[b] = 0
            if r.soc < 0.95:
                self.was_charging.add(b)
            return None
        self.bad[b] = self.bad.get(b, 0) + 1
        return b if b in self.was_charging and self.bad[b] == 3 else None

    def shortfall(self, now: float) -> int:
        """Way (b), first half: min(sockets, wanting) minus drawing."""
        wanting = [b for b, r in self.last.items() if r.soc < 0.95 and now - r.ts <= 100]
        drawing = sum(self.ratio[b] >= 0.6 for b in wanting)
        return max(0, min(self.sockets, len(wanting)) - drawing)

    def idle(self, now: float) -> bool:
        """Way (b): the shortfall is above zero for ten minutes."""
        if not self.shortfall(now):
            self.short_since = None
            return False
        self.short_since = now if self.short_since is None else self.short_since
        self.longest = max(self.longest, now - self.short_since)
        return now - self.short_since >= 600


def watch(world, meters: dict[str, Meter], seconds: float) -> list[tuple[float, str, str]]:
    """Runs the world and returns every case that opens: (time, station, reason)."""
    opened = []
    for _ in range(round(seconds / 30)):
        world.step(30)
        for r in world.reports():
            for meter in meters.values():
                stopped = meter.feed(r)
                if stopped:
                    opened.append((world.now, meter.station, f"stopped {stopped}"))
        for meter in meters.values():
            if meter.idle(world.now):
                opened.append((world.now, meter.station, "idle"))
                meter.short_since = None
    return opened


def meters(world) -> dict[str, Meter]:
    return {st.id: Meter(st.id, len(st.sockets)) for st in world.stations.values()}
