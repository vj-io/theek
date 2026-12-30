"""A simulated partner. He does what a step says after a human delay and says what an honest eye sees.

With probability wrong_word his word is wrong. Half of these times he did nothing and says "theek hai"; the other half
he did it and reports the opposite. He never does anything he was not asked to do.
Two things he does not do: invent a danger that is not there (he may overlook one), and act where it is impossible.
"""

import random
from typing import NamedTuple

from theek.types import Claim, Step
from world.core import Refusal, World

LOOKS = ("SMELL_HEAT", "LOOK_LIGHTS", "LOOK_BREAKER", "LOOK_LAMP", "WHERE")
TOUCHES = ("REPLUG", "POWER_CYCLE", "COOL", "MOVE", "RESET", "SET_ASIDE")


class Said(NamedTuple):
    step: Step
    claim: Claim
    ts: float
    did: bool  # truth: did he really do it? For the stage page and for tests, never for the product


class Robot:
    def __init__(self, world: World, station: str, wrong_word: float = 0.0):
        self.world, self.station, self.wrong_word = world, station, wrong_word
        self.asked: dict[str, int] = {}
        self._todo: list[tuple[float, object]] = []  # (when, what) in order of time
        self._said: list[Said] = []
        world.robots.append(self)

    def ask(self, step: Step) -> None:
        """Give him a step of the catalogue. Time passes in world.step(); then said() has his answer."""
        if step.action not in LOOKS + TOUCHES:
            raise Refusal("not_for_partner", f"{step} is not a step for the partner.", "यह काम दुकानदार का नहीं है।")
        name = str(step)
        self.asked[name] = self.asked.get(name, 0) + 1
        # Seeded by the step itself: he makes the same mistake whichever way the case came here.
        rng = random.Random(f"{self.world.seed}/robot/{self.station}/{name}/{self.asked[name]}")
        start = self.world.now + rng.uniform(20, 90)
        wrong = rng.random() < self.wrong_word
        idle = rng.random() < 0.5
        if step.action in LOOKS:
            self._at(start, lambda: self._say(step, self._see(step, wrong, rng), True))
        elif wrong and idle:
            self._at(start, lambda: self._say(step, Claim("fixed", "yes"), False))
        else:
            self._touch(step, start, wrong)

    def said(self) -> list[Said]:
        """What he said since the last call."""
        out, self._said = self._said, []
        return out

    def tick(self) -> None:
        while self._todo and self._todo[0][0] <= self.world.now:
            self._todo.pop(0)[1]()

    def _at(self, when: float, what) -> None:
        self._todo.append((when, what))
        self._todo.sort(key=lambda x: x[0])

    def _say(self, step: Step, claim: Claim, did: bool) -> None:
        self._said.append(Said(step, claim, self.world.now, did))

    def _see(self, step: Step, wrong: bool, rng: random.Random) -> Claim:
        world, st = self.world, self.station
        try:
            if step.action == "WHERE":
                battery = step.args[0] if step.args else None
                socket = world.where(st, battery)
                if wrong:
                    socket = rng.choice([n for n in (*world.stations[st].sockets, None) if n != socket])
                return Claim("where", None if socket else "shelf", socket=socket, battery=battery)
            seen = world.look(st, step.action, step.args)
        except Refusal as refusal:
            return Claim("cannot", refusal.en)
        if step.action == "SMELL_HEAT":
            return Claim("hazard", "smell") if seen and not wrong else Claim("answer", "no")
        return Claim("answer", "yes" if seen != wrong else "no")

    def _touch(self, step: Step, start: float, wrong: bool) -> None:
        world, args = self.world, step.args
        acts = {
            "REPLUG": [(0, "unplug", ("socket",)), (5, "plug", ("socket",))],
            "POWER_CYCLE": [
                (0, "charger_switch", ("socket",), {"on": False}),
                (10, "charger_switch", ("socket",), {"on": True}),
            ],
            "COOL": [(0, "clear_air", ("socket",))],
            "MOVE": [(20, "move_battery", ("battery", "socket"))],
            "RESET": [(0, "lever", ("which",), {"up": True})],
            "SET_ASIDE": [(10, "take_out", ("battery",))],
        }[step.action]
        look_after = 600 if step.action == "COOL" else 15
        failed = []

        def do(act: str, names: tuple, more: dict) -> None:
            if failed:
                return
            try:
                world.hands(self.station, act, dict(zip(names, args, strict=False)) | more)
            except Refusal as refusal:
                if refusal.code in ("already_out", "already_off"):
                    return  # somebody was there before him; he goes on with the second half
                failed.append(refusal)
                self._say(step, Claim("cannot", refusal.en), False)

        def tell() -> None:
            if not failed:
                better = self._better(step) != wrong
                self._say(step, Claim("fixed", "yes") if better else Claim("done", "no"), True)

        for after, act, names, *more in acts:
            self._at(start + after, lambda act=act, names=names, more=more: do(act, names, more[0] if more else {}))
        self._at(start + acts[-1][0] + look_after, tell)

    def _better(self, step: Step) -> bool:
        """What he honestly sees afterwards: the charging lamp of this socket, or lamps on again behind a breaker."""
        world, args = self.world, step.args
        if step.action == "SET_ASIDE" or args[-1] == "shelf":
            return True
        if step.action == "MOVE":
            return world.look(self.station, "CHARGES", args[1:])
        if step.action != "RESET":
            return world.look(self.station, "CHARGES", args)
        st = world.stations[self.station]
        rows = st.rows if args[0] == "main" else [st.rows[int(args[0]) - 1]]
        return any(world.look(self.station, "CHARGES", (s.n,)) for row in rows for s in row.sockets)
