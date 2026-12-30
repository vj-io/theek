"""A tiny shop for tests: batteries in sockets that report every 30 seconds. Written from the contracts alone."""

from dataclasses import replace

from theek.engine import Engine
from theek.rooms import layout
from theek.store import Store
from theek.types import Claim, Report, Step

T0 = 1_800_000_000.0


def honest(step: Step) -> Claim:
    """What an honest partner taps at a question: battery B-000N is in socket N, and only a socket is dead."""
    if step.action == "WHERE":
        return Claim("where", socket=int(step.args[0][-1]), battery=step.args[0])
    return Claim("answer", "no" if step.action in ("SMELL_HEAT", "LOOK_BREAKER") else "yes")


class Shop:
    """One engine and what its batteries send. `dead` sockets give no current; `place` says which battery is where."""

    def __init__(self, kind="table", stations=None, soc=0.4):
        self.engine = Engine("TEST22", stations or layout(kind), Store(":memory:"))
        self.t = T0
        self.dead: set[tuple[str, int]] = set()
        self.dark: set[str] = set()  # stations without power
        self.place: dict[tuple[str, int], str] = {}
        self.shelf: dict[str, str] = {}  # battery: station
        self.soc: dict[str, float] = {}
        self.extra: dict[str, dict] = {}  # battery: fields of its report to replace
        n = 0
        for site in self.engine.sites.values():
            for socket in range(1, site.station.sockets + 1):
                n += 1
                self.place[site.station.id, socket] = f"B-{n:04}"
                self.soc[f"B-{n:04}"] = soc

    def reports(self):
        out = []
        for (station, socket), b in self.place.items():
            on = (station, socket) not in self.dead and station not in self.dark
            out.append(Report(b, station, self.t, self.soc[b], 10.0 if on else 0.0, 52.0, 30.0))
        out += [Report(b, s, self.t, self.soc[b], 0.0, 50.0, 30.0) for b, s in self.shelf.items()]
        return [replace(r, **self.extra.get(r.battery, {})) for r in out]

    def run(self, rounds=1):
        for _ in range(rounds):
            self.t += 30
            self.engine.take(self.reports())
            self.engine.tick()
        return self

    @property
    def site(self):
        return next(iter(self.engine.sites.values()))

    @property
    def case(self):
        return self.site.case

    @property
    def step(self):
        """What the partner sees: the open step, or the question about a danger that was heard."""
        return self.case.shown if self.case else None

    def say(self, *claims, step="open", heard=None):
        """Tap an answer to the open step, or pass the id of another. `heard`: he spoke these words instead."""
        name = self.site.station.id
        found = self.step.id if step == "open" and self.step else None if step == "open" else step
        reply = self.engine.claims(name, list(claims), found, heard)
        self.engine.tick()
        return reply
