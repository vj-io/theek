"""The arms: who decides what is done at the station, and what counts as the outcome of a step."""

import logging
from contextlib import contextmanager
from dataclasses import replace

import yaml

from theek.brain import (
    Belief,
    Reliability,
    affected,
    fixed,
    hear,
    hear_outcome,
    line,
    proof,
    proven,
    see,
    start,
    suspects,
    transition,
)
from theek.brain.belief import fold
from theek.types import History, Report, Station, Step

from .shop import ID, LOW, ROOT, SETTLE_S, WATCH_S, Shop, TimeUp

ORDER = yaml.safe_load((ROOT / "docs/spec/fixed_order.yaml").read_text(encoding="utf-8"))
TRUST = Reliability()  # nobody knows this partner yet, in "word" and in "current"
SEE_S = 120  # three reports after a step
LOOK_S = 60  # while a case only waits
WINDOW_S = 600  # as long as nothing is to do, the belief starts a new window this often (wait_minutes in beliefs.yaml)


def primary(shop: Shop, arm: str) -> None:
    """The arms "word", "current" and "word_told". Lines with `arm` are the only difference between them."""
    case = Primary(shop, arm)
    try:
        shop.finish(case.run(), case.b)
    except TimeUp:
        shop.finish("time", case.b)


class Primary:
    def __init__(self, shop: Shop, arm: str):
        self.shop, self.eyes, self.arm = shop, shop.eyes, arm
        self.trust = TRUST
        if arm == "word_told":  # the true rate of this partner, which nobody knows outside a simulation
            says_right = min(0.99, 1 - float(shop.robot.wrong_word))
            self.trust = Reliability(says_right, 1 - says_right)
        self.b: Belief = start(shop.eyes.station)
        self.history = History()
        self.begin()

    def begin(self) -> None:
        self.told = False  # the neighbours are compared from the step NEIGHBOURS on
        self.frozen: list | None = None  # "word", after his first touch: the last readings it may know
        self.works = False  # what he said last about a step
        self.waiting: Step | None = None
        self.since = 0.0

    def change(self, new: Belief) -> None:
        self.eyes.was -= new.lifted - self.b.lifted  # taken out on our own request: that is no fault
        if new.p is not self.b.p:
            self.shop.note(new)
        self.b = new

    def look(self) -> None:
        if self.frozen is None:
            near = self.shop.neighbours() if self.told else ()
            self.change(see(self.b, self.eyes.new(), self.eyes.stopped(), near))

    def line(self):
        if self.frozen is None:
            return self.eyes.best_line()
        b = fold(self.b)
        now = [replace(r, status=b.before.get(r.battery, r.status)) for r in self.frozen]
        if self.works:  # then a battery without current whose socket nobody knows only waits for a free one
            now = [r for r in now if r.status not in LOW or r.battery in b.places]
        return line(self.eyes.station, now)

    def closes(self, step: Step) -> bool:
        if self.frozen is not None:
            return step.action == "VERIFY"
        now, b = self.eyes.best_line(), self.b
        if now.shortfall or self.eyes.stopped():  # way (b) or way (a) is open
            return False
        return proven(proof(affected(b), self.eyes.since, b.places, self.eyes.station.sockets), now, suspects(b))

    def run(self) -> str:
        """Returns how the case ended."""
        shop = self.shop
        shop.wait(SETTLE_S)
        self.eyes.begin()
        self.look()
        while True:
            step = fixed(self.b, self.line(), self.history, ORDER)
            if self.waiting and step != self.waiting and self.frozen is None:
                self.waiting = None  # the picture has just changed: let every battery report before anything is asked
                shop.wait(SETTLE_S)
                self.look()
                continue
            if self.closes(step):
                if shop.stays_closed():
                    return "closed"
                self.b = transition(transition(self.b, Step("CLOSE")), Step("REOPEN"))
                self.history = History([x for x in self.history.steps if x.action == "RESET"])
                self.begin()
                shop.wait(SETTLE_S)
                self.eyes.begin()
                self.look()
            elif step.action in ("DISPATCH", "HUMAN"):
                return "person"
            else:
                self.do(step)

    def do(self, step: Step) -> None:
        shop = self.shop
        if step.action in ("VERIFY", "WAIT_POWER"):
            if self.waiting != step or shop.now - self.since >= WINDOW_S:
                self.waiting, self.since = step, shop.now
                shop.log(step)
                self.change(transition(self.b, step))
            shop.wait(LOOK_S)
            return self.look()
        self.waiting = None
        if step.action == "NEIGHBOURS":
            self.told = True
            shop.log(step)
            self.history.steps.append(step)
            return self.look()
        known = self.eyes.readings()
        claim = shop.ask(step)
        if claim.kind == "cannot":
            self.history.refused.append(step)
            return self.look()
        self.history.steps.append(step)
        if step.action in ("SMELL_HEAT", "LOOK_LIGHTS", "WHERE"):
            self.look()
            return self.change(hear(self.b, claim, self.trust, step))
        self.change(transition(self.b, step))
        self.eyes.touched()
        if self.arm != "current":
            self.frozen, self.works = self.frozen or known, claim.kind == "fixed"
            self.change(hear_outcome(self.b, step, self.works, self.trust))
        else:
            shop.wait(SEE_S)
            self.look()


# --- the paper checklist and the technician -----------------------------------------------------------------

# What the operator reads in the station's line, what he then writes down as the cause, and what he asks for.
# In every case first the question about smoke. It works, says the partner: closed. It does not, or it stops again:
# a technician. With the lights off he looks at the main breaker once. If that was down and helped, it was the cause;
# else the power cut is waited for, and every half hour he is asked whether the lights are back.
PAPER = {
    "nothing charges, lights off": ("GRID_CUT", "RESET:main"),
    "nothing charges, lights on": ("MAIN_TRIP", "RESET:main"),
    "several stopped, all in one row": ("ROW_TRIP:{row}", "RESET:{row}"),
    "one stopped": ("PLUG_LOOSE:{socket}", "REPLUG:{socket}"),
    "anything else": ("UNKNOWN", None),
}
ASK_AGAIN_S = 1800


def checklist(shop: Shop) -> None:
    try:
        shop.finish(_paper(shop))
    except TimeUp:
        shop.finish("time")


def _paper(shop: Shop) -> str:
    shop.wait(SETTLE_S)
    shop.eyes.begin()
    if shop.ask(Step("SMELL_HEAT")).kind == "hazard":
        return "person"
    stopped, now, sockets, rows = shop.eyes.stopped(), shop.eyes.line(), [], set()
    if now.wanting and not now.drawing:
        lights = shop.ask(Step("LOOK_LIGHTS")).value
        sign = f"nothing charges, lights {'off' if lights == 'no' else 'on'}"
    else:
        sockets = [shop.ask(Step("WHERE", (b,))).socket for b in stopped[:2]]
        rows = {n for n, row in enumerate(shop.eyes.station.rows, 1) for s in sockets if s in row}
        if len(stopped) > 1 and None not in sockets and len(rows) == 1:
            sign = "several stopped, all in one row"
        else:
            sign = "one stopped" if len(stopped) == 1 and sockets[0] else "anything else"
    cause, step = (x and x.format(row=min(rows, default=0), socket=(sockets or [0])[0]) for x in PAPER[sign])
    shop.say(cause)
    if step:
        action, *args = step.split(":")
        works = shop.ask(Step(action, tuple(args))).kind == "fixed"
        if cause == "GRID_CUT" and works:
            shop.say("MAIN_TRIP")
        while cause == "GRID_CUT" and not works:
            shop.wait(ASK_AGAIN_S)
            works = shop.ask(Step("LOOK_LIGHTS")).value == "yes"
    else:
        return "person"
    return "closed" if works and shop.stays_closed() else "person"


def technician(shop: Shop) -> None:
    shop.finish("person")


# --- the full product ---------------------------------------------------------------------------------------


class Loud(logging.Handler):
    """The engine survives its own mistakes and calls a person. Here a mistake must be seen, not scored."""

    def emit(self, record: logging.LogRecord) -> None:
        raise RuntimeError(f"the engine failed: {record.getMessage()}") from (record.exc_info or (0, None))[1]


@contextmanager
def loud():
    log, handler = logging.getLogger("theek"), Loud(logging.ERROR)
    log.addHandler(handler)
    try:
        yield
    finally:
        log.removeHandler(handler)


def start_engine(stations: list[Station]):
    from theek.engine import Engine
    from theek.store import Store

    return Engine("EVAL22", stations, Store(":memory:"))


@loud()
def product(shop: Shop, heard: list[tuple[float, list[Report]]]) -> None:
    """The engine of the service itself. It gets reports and answers; `heard` is the healthy hour before the fault."""
    from theek.texts import Refused

    engine = start_engine([x.station for x in shop.all_eyes.values()])
    for _, batch in heard:
        engine.take(batch)
        engine.tick()
    site, p, busy, closed_at, taken = engine.sites[ID], None, None, None, False
    while shop.now < shop.limit:
        visits = shop.visits
        engine.take(shop.tick())
        case = site.case
        if shop.visits > visits:
            if not taken:  # a person has taken the case over: this belief is the final one. The engine goes on
                taken = True
                shop.finish("person", case.belief)
            if case.technician["state"] == "sent":
                engine.technician(case.id, "arrived")
            engine.technician(case.id, "done")
        for said in shop.robot.said():
            out = case.shown
            id = out.id if out and out.step == said.step else busy  # asked twice meanwhile: he answers the last one
            try:
                engine.claims(ID, [shop.heard(said.step, said.claim)], id)
            except Refused as refused:
                if refused.status != 409:  # 409: the batteries had answered before him
                    raise
            busy = None
        engine.tick()
        case = site.case
        if case is None:
            continue
        shop.engine_opened = case.opened
        if case.belief.p is not p and not taken:
            p = case.belief.p
            shop.note(case.belief)
        # "sent": the engine calls him off itself ("cancelled"), or keeps him, also for a closed case, because the
        # repairs did not last. "arrived": what he did shows no current, so he is still needed, until it closes
        his = case.technician["state"] if case.technician else None
        coming = his == "sent" or his == "arrived" and case.state != "watching"
        if coming and shop.arrives is None:
            shop.log("DISPATCH")
            shop.call()
        elif not coming and shop.arrives is not None:
            shop.log("CANCEL_DISPATCH")
            shop.arrives = None
        if case.state == "watching":
            if closed_at is None:
                closed_at = shop.now
                shop.closed_now()
            elif shop.now - closed_at >= WATCH_S:
                break
            continue
        if closed_at is not None:
            closed_at = None
            shop.log("REOPEN")
            shop.reopened()
        if case.state in ("human", "hazard"):
            break
        out = case.shown
        if out and out.done is None and busy is None:
            busy = out.id
            shop.send(out.step)
    case = site.case
    how = {"watching": "closed", "human": "person", "hazard": "person"}
    end = how.get(case.state, "time") if case else "not opened"
    if not taken:
        shop.finish(end, case and case.belief)
    shop.wanted = end == "person"
