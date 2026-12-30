"""Which step comes next.

This is decision-theoretic troubleshooting after Heckerman, Breese and Rommelse, "Decision-theoretic troubleshooting",
Communications of the ACM 38(3), 1995: every step costs time while sockets stand still; repairs are tried in the order
chance over cost; a question is worth its price if the plan after the answer is cheaper than the plan without it.
Above the arithmetic stand the rules that a price must never override.
"""

from collections.abc import Iterable, Mapping, Set
from typing import Any

import numpy as np

from theek.brain.belief import (
    AGENT,
    AREA,
    AT,
    AT_SOCKET,
    DEAD,
    INTACT,
    LOW_STATES,
    SEEN_AS,
    B,
    Belief,
    Reliability,
    cures,
    fold,
    suspects,
    top,
    where_is,
    yes,
)  # fmt: skip
from theek.types import Choice, History, Line, Option, Status, Step

COSTS = B["costs"]
NO_REPAIR = ("NONE", "SILENT", *AREA)  # nothing a hand or a technician at the station can change
DONE = B["done"]
TRUST = Reliability().mean  # planning only: what he says is weighed with his own reliability in hear()
LOOK_SOCKETS = 8  # sockets considered in one choice: all that are down, then the likeliest


def choose(
    belief: Belief,
    line: Line,
    history: History,
    catalogue: Mapping[str, Any],
    costs: Mapping[str, float] = COSTS,
) -> Choice:
    """The next step, with every option and its price in minutes of one socket not charging."""
    return _Choice(fold(belief), line, history, catalogue.get("steps", catalogue), costs).run()


class _Choice:
    def __init__(self, b: Belief, line: Line, history: History, steps: Mapping[str, Any], costs: Mapping[str, float]):
        self.b, self.line, self.history, self.steps, self.costs = b, line, history, steps, costs
        s = self.s = b.space
        self.h, self.m = np.nonzero(b.p > 1e-6)  # the states worth looking at, together more than 0.998
        self.w = b.p[self.h, self.m]
        self.a, self.bb = s.a[self.h], s.b[self.h]
        self.on_a, self.on_b = s.on_a[self.h, self.m], s.on_b[self.h, self.m]
        want = max(1, min(line.sockets, line.wanting))
        lost = {"MAIN_TRIP": want, "ROW_TRIP": want / len(b.station.rows), "UNKNOWN": max(1, line.shortfall)}
        self.lost = np.array([*(0.0 if k in NO_REPAIR else lost.get(k, 1.0) for k in s.kind), 0.0])
        self.active = self.marginal(self.w, self.w)
        self.alive = (self.on_a & (self.lost[self.a] > 0)) | (self.on_b & (self.lost[self.bb] > 0))
        self.broken = float(self.w[self.alive].sum())
        self.area = b.chance(*AREA)
        p = self.active * (self.lost > 0)
        at_socket = (p * (self.lost == 1)) @ s.hits
        likely = sorted(range(len(s.sockets)), key=lambda i: (s.sockets[i] not in b.down, -at_socket[i], i))
        self.near = [s.sockets[i] for i in likely[: max(LOOK_SOCKETS, min(len(b.down), 12))] if at_socket[i] > 0.01]
        self.bad = [1 - x for x in self.good_chance()]
        self.suspects = suspects(b)
        self.dark = self.area >= costs["enough"]
        # a repair at an empty socket shows nothing: first a battery must go in
        self.empty = b.down - {p.socket for p in b.places.values()} if self.spare_battery(()) else frozenset()
        self.hot, self.tripped = b.hot, self.tripped_again()
        self.asked = any(x.action == "SMELL_HEAT" for x in (*history.steps, *history.refused))
        self.dispatch = Step("DISPATCH", (part_for(b),))
        # nothing is repaired while the area is dark, but the plan may count on it for later
        self.repairs = [x for x in self.repair_steps() if self.allowed(x, later=True)]
        self.cure = self.cures(self.repairs)

    # --- rules ---

    def allowed(self, step: Step, later: bool = False) -> bool:
        """max_times, needs and forbidden_when of the catalogue. An unknown condition counts as not met.

        Without power in the area no repair can show a current, so none is asked for. later: once the power is back.
        """
        rule = self.steps.get(step.action)
        if rule is None or step in self.history.refused:
            return False
        if self.dark and not later and rule["who"] == "partner" and rule["evidence"] == "current":
            return False
        if step.action in AT_SOCKET and int(step.args[0]) in self.empty:
            return False
        done = self.history.steps
        times = sum(x.action == "DISPATCH" for x in done) if step.action == "DISPATCH" else done.count(step)
        if times >= rule["max_times"]:
            return False
        met = {
            "smell_heat_clear": self.b.smell_clear or not self.asked,  # not asked yet: run() puts the question first
            "target_free_or_swappable": True,  # a battery can always be lifted out, except a hot one, see below
        }
        hit = {
            "hazard": self.b.hazard,
            "hot_battery": self.hot,
            "area_dark": self.dark and not later,
            "tripped_again": self.tripped,
        }
        blocked = any(hit.get(x, True) for x in rule["forbidden_when"])
        return all(met.get(x, False) for x in rule["needs"]) and not blocked

    def tripped_again(self) -> bool:
        """A breaker was reset and is most likely down again. That is a short: nobody lifts it a second time."""
        for x in self.history.steps:
            if x.action == "RESET":
                c = self.cause("MAIN_TRIP", None) if x.args[0] == "main" else self.cause("ROW_TRIP", int(x.args[0]))
                if self.active[c] >= self.costs["enough"]:
                    return True
        return False

    def run(self) -> Choice:
        b, sent = self.b, self.history.dispatched
        if b.hazard:
            return self.result(Step("HUMAN"), {Step("HUMAN"): 0.0}, "danger")
        price = self.prices()
        can_send = not sent and self.allowed(self.dispatch)
        # nothing is seen to stand still (say, only the radio is silent): then no hand has a reason to touch anything
        low = [x for x in b.places if b.before.get(x) in LOW_STATES]
        quiet = not (self.line.shortfall or b.down or low)
        if quiet or (self.broken < self.costs["nothing_left"] and self.area < self.costs["nothing_left"]):
            # No socket is known to stand still, but a battery that stopped still draws nothing: find it and test it.
            prove = [Step("WHERE", (x,)) for x in self.lost_batteries() if x in b.places]
            shown = {p.socket for p in b.places.values() if p.source in ("measured", "together")}
            # it draws, but nothing has shown yet which socket that is
            again = b.hit - shown if b.watched >= self.costs["watch_minutes"] else set()
            to_show = b.down | again
            # a battery that draws before and after a move does not show where it stands: one try for each socket
            moved = {x.args[1] for x in self.history.steps if x.action == "MOVE"}
            for x in self.moves(to_show):
                known = x.args[1] in moved and b.before.get(x.args[0]) is Status.CHARGING
                if x.args[0] in self.suspects or int(x.args[1]) in to_show and not known:
                    prove.append(x)
            prove += [Step("SET_ASIDE", (x,)) for x in self.suspects if self.locked(x) >= self.costs["enough"]]
            prove = [x for x in prove if self.allowed(x)]
            cancel = Step("CANCEL_DISPATCH")
            if prove:
                return self.result(self.clear_first(prove[0]), price, "prove")
            if sent and self.line.drawing and not self.line.shortfall and self.allowed(cancel):
                return self.result(cancel, price, "cancel")
            if b.watched >= self.costs["idle_minutes"] and self.line.shortfall and not sent:
                # A socket still stands idle and no cause explains it. Somebody must look.
                look = Step("DISPATCH", ("unknown",))
                return self.result(look if self.allowed(look) else Step("HUMAN"), price, "unknown")
            return self.result(Step("VERIFY"), price | {Step("VERIFY"): 0.0}, "watch")
        if self.history.steps and self.history.steps[-1].action == "SET_ASIDE" and not b.down:
            return self.result(Step("VERIFY"), price, "refill")  # the free socket is no fault, give him time to fill it
        if can_send and self.tripped:
            return self.result(Step("DISPATCH", ("breaker",)), price, "tripped")
        if can_send and b.chance("UNKNOWN") > self.costs["enough"]:
            return self.result(Step("DISPATCH", ("unknown",)), price, "unknown")
        if not price:
            return self.result(Step("HUMAN"), {Step("HUMAN"): 0.0}, "nothing")
        # a measured step beats a spoken one at equal price
        best = min(price, key=lambda x: (round(price[x], 3), self.steps[x.action]["evidence"] in ("word", "tap")))
        # the arithmetic is rough: a step out of turn must save at least one request to the partner
        if self.first in price and best.action not in AGENT and price[self.first] - price[best] < self.costs["effort"]:
            best = self.first
        return self.result(self.clear_first(best), price, best.action)

    def clear_first(self, step: Step) -> Step:
        """Smoke, smell, heat, water? Always asked before the first touch."""
        needs = "smell_heat_clear" in self.steps[step.action]["needs"] or self.steps[step.action]["touches"]
        return Step("SMELL_HEAT") if needs and not self.b.smell_clear else step

    def result(self, step: Step, price: dict[Step, float], why: str) -> Choice:
        if step not in price:  # chosen by a rule: it costs what the best plan costs, plus its own minutes
            price = price | {step: min(price.values(), default=0.0) + self.steps[step.action]["minutes"]}
        options = sorted(price.items(), key=lambda x: x[1])
        en, hi = _why(self.b, step, why)
        return Choice(step, tuple(Option(x, round(c, 1), x == step) for x, c in options), en, hi)

    # --- candidates ---

    def cause(self, kind: str, unit: int | None) -> int:
        return self.s.at[kind, unit]

    def locked(self, battery: str) -> float:
        return float(self.active[self.s.lock[self.b.batteries.index(battery)]])

    def good_chance(self) -> np.ndarray:
        """[socket]: chance that the path is intact."""
        cat = self.s.cat[self.h, self.m]
        region = self.s.region[self.h]
        return np.array([self.w[cat[np.arange(len(cat)), r] == INTACT].sum() for r in region.T])

    def repair_steps(self) -> list[Step]:
        s = self.s
        out = [Step("RESET", ("main",))]
        if "ROW_TRIP" in s.kind:
            out += [Step("RESET", (str(i),)) for i in range(1, len(self.b.station.rows) + 1)]
        out += [Step(x, (str(n),)) for n in self.near for x in ("REPLUG", "POWER_CYCLE", "COOL")]
        for x, c in zip(self.b.batteries, s.lock, strict=True):
            if self.active[c] > 0.02 and x not in self.b.aside:
                out.append(Step("SET_ASIDE", (x,)))
        return out

    def moves(self, sockets: Set[int]) -> list[Step]:
        """The battery of a bad socket or a suspect into a good socket, a good battery into the bad one."""
        b = self.b
        out = []
        for socket in sorted(sockets)[:4]:
            here = [x for x, p in b.places.items() if p.socket == socket and b.before.get(x) in LOW_STATES]
            if here and (good := self.good_socket(socket)) is not None:
                out.append(Step("MOVE", (here[0], str(good))))
            if other := self.spare_battery(here):
                out.append(Step("MOVE", (other, str(socket))))
        for battery in self.suspects:
            here = b.places[battery].socket if battery in b.places else None
            tried = sum(x.action == "MOVE" and x.args[0] == battery for x in self.history.steps)
            if here not in b.down and tried < 2 and (good := self.good_socket(here)) is not None:
                out.append(Step("MOVE", (battery, str(good))))
        return out

    def good_socket(self, not_this: int | None) -> int | None:
        """Best a socket that needs no proof, then one where current was measured or told, then the likeliest."""
        b = self.b
        shown = {p.socket for x, p in b.places.items() if b.before.get(x) is Status.CHARGING}
        order = [i for i, x in enumerate(self.s.sockets) if x != not_this and x not in b.down]
        name = self.s.sockets
        best = min(order, key=lambda i: (name[i] in b.hit, name[i] not in shown, self.bad[i]), default=None)
        return None if best is None else name[best]

    def spare_battery(self, not_these: Iterable[str]) -> str | None:
        """Best one that waits on the shelf: if it draws now, the socket did it. Else one that draws elsewhere."""
        b = self.b
        at_hand = b.at_hand
        seen = {x: v for x, v in b.before.items() if x in at_hand and x not in b.aside and x not in not_these}
        tried = {x.args[0] for x in self.history.steps if x.action == "MOVE"}
        waits = [x for x, v in seen.items() if v is Status.NONE and x not in b.places]
        draws = [x for x, v in seen.items() if v is Status.CHARGING]
        # one that fell itself is a poor witness
        order = sorted(waits, key=lambda x: (x in b.batteries, x in tried, x))
        order += sorted(draws, key=lambda x: (x in b.places, x))
        return next(iter(order), None)

    def looks(self) -> list[Step]:
        b = self.b
        out = [Step("LOOK_LIGHTS"), Step("LOOK_BREAKER", ("main",))]
        if "ROW_TRIP" in self.s.kind:
            out += [Step("LOOK_BREAKER", (str(i),)) for i in range(1, len(b.station.rows) + 1)]
        out += [Step("LOOK_LAMP", (str(n),)) for n in self.near]
        # the same question again makes sense only after a hand has touched something
        done = self.history.steps
        touched = max((i for i, x in enumerate(done) if self.steps.get(x.action, {}).get("touches")), default=-1)
        return [x for x in out if x not in done[touched + 1 :]]

    def lost_batteries(self) -> list[str]:
        """Whose socket to ask for: one that stopped (they are all alike), else two of those that wait."""
        b = self.b
        fell = [x for x, p in b.places.items() if p.socket is None and b.before.get(x) in LOW_STATES]
        at_hand = b.at_hand
        waits = [x for x, v in b.before.items() if v is Status.NONE and x in at_hand and x not in b.places]
        fell, waits = ([x for x in sorted(y) if self.allowed(Step("WHERE", (x,)))] for y in (fell, waits))
        return fell[:1] or [x for x in waits if x not in b.aside][: 2 * (not b.down)]

    # --- arithmetic ---

    def marginal(self, wa: np.ndarray, wb: np.ndarray) -> np.ndarray:
        """[cause]: chance that it is active, from a weight per state (one for each of its two causes)."""
        n = self.s.k + 1
        return np.bincount(self.a, wa * self.on_a, n) + np.bincount(self.bb, wb * self.on_b, n)

    def after(self, chance: np.ndarray) -> tuple[np.ndarray, float]:
        """The part of the belief where something is seen that has this chance in each state."""
        w = self.w * chance
        return self.marginal(w, w), float(w[self.alive].sum())

    def cures(self, steps: list[Step]) -> np.ndarray:
        """[cause, step]"""
        out = np.zeros((self.s.k + 1, len(steps)))
        for j, x in enumerate(steps):
            out[:-1, j] = DONE * cures(self.s, x, self.b.batteries)
        return out

    def outcomes(self, step: Step) -> list[tuple[np.ndarray, float]]:
        """What may be seen after a step, each with the belief that is left (not normalised)."""
        s, b, w = self.s, self.b, self.w
        if step.action in B["cure"]:
            q = self.cure[:, self.repairs.index(step)]
            blocks = self.blocks(step)
            qa, qb = np.where(blocks[self.a], q[self.a], 1.0), np.where(blocks[self.bb], q[self.bb], 1.0)
            any_ = (self.on_a & blocks[self.a]) | (self.on_b & blocks[self.bb])
            works = any_ * np.where(self.on_a, qa, 1.0) * np.where(self.on_b, qb, 1.0)
            # it works: what blocked is gone, the other cause stays. It does not: what blocked may still be cured
            ok = self.marginal(w * works * ~blocks[self.a], w * works * ~blocks[self.bb])
            left = (self.on_a & ~blocks[self.a] & (self.lost[self.a] > 0)) | (
                self.on_b & ~blocks[self.bb] & (self.lost[self.bb] > 0)
            )
            no = self.marginal(
                w * np.where(blocks[self.a], 1 - qa, 1 - works), w * np.where(blocks[self.bb], 1 - qb, 1 - works)
            )
            return [
                (ok, float((w * works)[left].sum())),
                (no, float((w * (1 - works))[self.alive].sum())),
            ]
        if step.action == "MOVE":
            battery, socket = step.args
            path = s.cat[self.h, self.m, s.region[self.h, s.sockets.index(int(socket))]]
            if battery in b.batteries:
                c = s.lock[b.batteries.index(battery)]
                path = np.where((self.on_a & (self.a == c)) | (self.on_b & (self.bb == c)), DEAD, path)
            stays = 1.0 if b.before.get(battery) is Status.CHARGING else B["flip"]
            draws = DONE * SEEN_AS[path, AT[Status.CHARGING]] + (1 - DONE) * stays
            return [self.after(draws), self.after(1 - draws)]
        if step.action == "WHERE":
            _, at, shelf = where_is(b, step.args[0])
            at, shelf = at[self.h, self.m], np.broadcast_to(shelf, b.p.shape)[self.h, self.m]
            return [self.after(TRUST * x + (1 - TRUST) / at.shape[1]) for x in at.T] + [self.after(TRUST * shelf)]
        if step.action == "NEIGHBOURS":
            answer = s.by_kind(B["sibling_dark"], np.maximum)[self.h, self.m]
        else:
            answer = yes(b, str(step))[self.h, self.m]
            answer = TRUST * answer + (1 - TRUST) * (1 - answer)
        return [self.after(answer), self.after(1 - answer)]

    def blocks(self, step: Step) -> np.ndarray:
        """[cause]: must it be gone before this step shows a current?"""
        s = self.s
        wide = np.array([k in (*AREA, "MAIN_TRIP", "UNKNOWN") for k in s.kind])
        if step.action == "RESET":
            row = self.cause("ROW_TRIP", int(step.args[0])) if step.args[0] != "main" else -1
            mine = wide | (np.arange(s.k) == row)
        elif step.action == "SET_ASIDE":
            mine = np.arange(s.k) == s.lock[self.b.batteries.index(step.args[0])]
        else:
            mine = s.hits[:-1, s.sockets.index(int(step.args[0]))]
        return np.append(mine, False)

    def minutes(self, step: Step) -> float:
        rule = self.steps[step.action]
        wait = rule["who"] == "partner" and rule["evidence"] == "current"
        return rule["minutes"] + wait * self.costs["see_minutes"]

    def plan(self, p: np.ndarray, alive: np.ndarray, may: np.ndarray) -> tuple[np.ndarray, ...]:
        """[outcome]: price of the plain plan, of a technician at once, of waiting for the power; order of the repairs.
        Once he is on his way: price of the plain plan until he comes, and twice that of doing nothing.

        The plain plan: the allowed repairs in the order chance over cost, stopped where a technician is cheaper. He
        repairs more often when the brief names the cause, so knowing more pays until he arrives. Waiting tells an area
        without power from a fault of the station, so it saves the visit in the first case. Everything is linear in the
        belief (nearly: `right` is a ratio), so beliefs need no normalising.
        """
        cost = self.costs
        loss = p * self.lost
        rate = loss.sum(1, keepdims=True)  # sockets standing still
        minutes = np.array([self.minutes(x) for x in self.repairs])
        for j, x in enumerate(self.repairs):
            if x.action == "SET_ASIDE":  # a good battery put aside is lost: only when it is probably the fault
                lock = self.cause("BATTERY_LOCKED", self.b.batteries.index(x.args[0]))
                may[:, j] *= p[:, lock] >= cost["enough"] * alive
        gain = loss @ self.cure * may  # may: [outcome, repair] can still be tried
        order = np.argsort(-gain / minutes, axis=1, kind="stable") if len(minutes) else np.zeros((len(p), 0), dtype=int)
        gain = np.take_along_axis(gain, order, 1)
        t = np.cumsum(minutes[order], 1)
        left = np.maximum(0.0, rate - np.cumsum(gain, 1))
        before = np.hstack([rate, left])[:, :-1]
        area = p[:, np.append(np.isin(self.s.kind, AREA), False)].sum(1)
        repairs = np.where(self.lost[None] > 0, p, 0.0)
        faults = repairs.sum(1, keepdims=True) / np.maximum(alive[:, None], 1e-12)  # one, or up to two in a pair

        def open_(left: np.ndarray) -> np.ndarray:
            """Chance that something is left to repair: with two faults, one repair does not spare the visit."""
            return alive[:, None] * (1 - (1 - left / np.maximum(rate, 1e-12)) ** faults)

        spent = np.cumsum(minutes[order] * before + cost["effort"] * open_(before), 1)
        zero = np.zeros((len(p), 1))
        t, spent, left = np.hstack([zero, t]), np.hstack([zero, spent]), np.hstack([rate, left])
        visit = cost["visit_minutes"]
        until_visit = spent + np.maximum(0.0, visit - t) * left  # price until he arrives, after 0, 1, 2, ... repairs
        named = repairs.max(1) / np.maximum(alive, 1e-12)
        right = cost["repaired_unnamed"] + (cost["repaired_named"] - cost["repaired_unnamed"]) * np.minimum(1.0, named)
        again = (1 / right - 1) * (cost["visit_cost"] * alive + visit * rate[:, 0])  # he comes a second time
        if self.history.dispatched:
            nothing = until_visit[:, 0] + again
            return until_visit[:, 1:].min(1, initial=np.inf) + again, nothing, nothing, order
        # where nothing is wrong the current shows it and he is called back; an area without power he finds for nothing
        at_once = (alive + area) * cost["visit_cost"] + until_visit.min(1) + again
        wait = cost["wait_minutes"] * rate[:, 0] + alive * cost["visit_cost"] + visit * rate[:, 0] + again
        # when the repairs are used up, an area without power still looks like a fault: send for nothing, or wait
        unclear = np.minimum(cost["visit_cost"] * area[:, None], cost["wait_minutes"] * left)
        first_steps = spent + (cost["visit_cost"] * open_(left) + visit * left) / right[:, None] + unclear
        plain = np.where(area < alive, first_steps[:, 1:].min(1, initial=np.inf), np.inf)
        return plain, at_once, wait, order

    def prices(self) -> dict[Step, float]:
        b, cost = self.b, self.costs
        where = [Step("WHERE", (x,)) for x in self.lost_batteries()]
        repairs = [x for x in self.repairs if self.allowed(x)]
        repairs = [x for x in repairs if x.action != "SET_ASIDE" or self.locked(x.args[0]) >= cost["enough"]]
        steps = [*repairs, *(x for x in (*self.looks(), *where, *self.moves(b.down)) if self.allowed(x))]
        feeder = b.station.feeder and not any(x.startswith("feeder:") for x in b.before)
        if feeder and Step("NEIGHBOURS") not in self.history.steps:
            steps.append(Step("NEIGHBOURS"))
        rows = [self.after(np.ones(len(self.w)))]
        of = [0]
        last = {}  # row of an outcome: the repair that cannot be tried once more
        for i, x in enumerate(steps, 1):
            found = self.outcomes(x)
            if x in self.repairs and self.history.steps.count(x) + 1 >= self.steps[x.action]["max_times"]:
                last |= dict.fromkeys(range(len(rows), len(rows) + len(found)), self.repairs.index(x))
            rows += found
            of += [i] * len(found)
        p, alive = (np.array(x) for x in zip(*rows, strict=True))
        may = np.ones((len(rows), len(self.repairs)))
        may[list(last), list(last.values())] = 0
        plain, at_once, wait, order = self.plan(p, alive, may)
        plan = np.bincount(of, np.min([plain, at_once, wait], 0))
        rate = float(self.active @ self.lost)
        price = {}
        for i, x in enumerate(steps, 1):
            effort = 0 if x.action in AGENT else cost["effort"]
            price[x] = float(self.minutes(x) * rate + effort + plan[i])
        # The first repair of the plain plan costs what the plan costs. So any other step must save more than it costs,
        # and a question that tells nothing never wins.
        self.first = self.repairs[order[0, 0]] if order.size else None
        if self.first in price:
            price[self.first] = min(price[self.first], float(plain[0]))
        if not self.history.dispatched and self.allowed(self.dispatch):
            price[self.dispatch] = float(at_once[0])
        if self.area >= cost["nothing_left"]:
            price[Step("WAIT_POWER")] = float(wait[0])
        if self.history.dispatched:
            price[Step("VERIFY")] = float(wait[0])
        return price


# --- the fixed order of docs/spec/fixed_order.yaml -------------------------------------------------------------------


def fixed(belief: Belief, line: Line, history: History, order: Iterable[str]) -> Step:
    """The next step of a list written by hand, for the primary comparison. The belief only fills in the places.

    The list names no WHERE, but "a socket whose place is known" needs one, so the question comes when it is needed.
    It has no step for an area without power either: there nothing is touched and the answer is WAIT_POWER.
    """
    b = fold(belief)
    order = list(order)
    if b.hazard:
        return Step("HUMAN")
    done = [*history.steps, *history.refused]
    asked = {x.action for x in done}
    lost = [x for x, p in sorted(b.places.items()) if p.socket is None and b.before.get(x) in LOW_STATES]
    lost = [x for x in lost if Step("WHERE", (x,)) not in done]
    dark = b.chance(*AREA) >= COSTS["enough"]
    may_touch = b.smell_clear and not b.hot

    def ask(battery: str | None) -> Step | None:
        step = Step("WHERE", (battery,)) if battery else None
        return step if step and step not in done else None

    for name in order:  # what concerns the whole rack
        action, _, what = name.partition(":")
        if name == "NEIGHBOURS" and b.station.feeder and action not in asked:
            return Step(action)
        if name in ("SMELL_HEAT", "LOOK_LIGHTS") and action not in asked:
            return Step(action)
        if name == "RESET:main" and line.drawing == 0 and line.wanting and may_touch and not dark:
            if Step("RESET", ("main",)) not in done:
                return Step("RESET", ("main",))
        if name == "RESET:row" and line.drawing and may_touch and not dark and len(b.station.rows) > 1:
            down = [rows_down(b, row) for row in b.station.rows]
            r = int(np.argmax(down))
            if down[r] >= COSTS["enough"]:
                if Step("RESET", (str(r + 1),)) not in done:
                    return Step("RESET", (str(r + 1),))
            elif sum(down) >= COSTS["enough"] and lost:
                return Step("WHERE", (lost[0],))
    if dark:
        return Step("WAIT_POWER")
    if not b.down and not lost and line.shortfall == 0:
        return Step("VERIFY")
    if may_touch:
        moves = [x for x in history.steps if x.action == "MOVE"]
        for socket in sorted(b.down):
            mine = [x for x, p in sorted(b.places.items()) if p.socket == socket and b.before.get(x) in LOW_STATES]
            mine = [x for x in mine if x not in [m.args[0] for m in moves]]  # not the good one that we put there
            drawing = [x for x, v in sorted(b.before.items()) if v is Status.CHARGING and x in b.at_hand]
            good = next((b.places[x].socket for x in drawing if x in b.places and b.places[x].socket), None)
            for name in order:
                action, _, args = name.partition(":")
                if name in ("REPLUG:socket", "POWER_CYCLE:socket", "COOL:socket"):
                    step = Step(action, (str(socket),))
                elif name == "MOVE:battery:good" and mine:
                    if good is None:
                        if drawing and (step := ask(drawing[0])):
                            return step
                        continue
                    step = Step("MOVE", (mine[0], str(good)))
                elif name == "MOVE:good_battery:socket":
                    # best the battery that was lifted out of the good socket: it can charge and it draws nothing now
                    rest = [x for x in sorted(b.lifted) if x not in b.places and b.before.get(x) is Status.NONE]
                    if any(x.args[1] == str(socket) for x in moves) or not (rest or drawing):
                        continue
                    step = Step("MOVE", ((rest or drawing)[0], str(socket)))
                else:
                    continue
                if step not in done:
                    return step
        if lost:
            return Step("WHERE", (lost[0],))
    if not history.dispatched and "DISPATCH" not in asked:
        return Step("DISPATCH", (part_for(b),))
    return Step("VERIFY")


def rows_down(b: Belief, row: tuple[int, ...]) -> float:
    """Chance that no socket of this row has a path."""
    s = b.space
    bad = np.stack([s.path(s.sockets.index(x)) > INTACT for x in row]).all(0)
    bad[s.unknown] = False  # an unknown cause names no row
    return float(b.p[bad].sum())


def part_for(b: Belief) -> str:
    """What the technician should bring: the part for the likeliest causes that are still active."""
    chance: dict[str, float] = {}
    for kind in dict.fromkeys(b.space.kind):
        if kind not in NO_REPAIR:
            chance[B["part"][kind]] = chance.get(B["part"][kind], 0.0) + b.chance(kind)
    return max(chance, key=chance.__getitem__)


# --- words for the trace ---------------------------------------------------------------------------------------------

WHY = {
    "danger": ("There may be danger. A person decides now.", "खतरा हो सकता है. अब इंसान तय करेगा."),
    "nothing": ("No safe step is left. A person decides now.", "कोई सुरक्षित कदम नहीं बचा. अब इंसान तय करेगा."),
    "watch": ("Nothing points to a fault now. The current must prove it.", "अब खराबी नहीं दिखती. करंट से साबित होगा."),
    "refill": ("The socket is free now. We watch the next battery there.", "सॉकेट खाली है. अगली बैटरी पर नज़र रखेंगे."),
    "prove": ("This socket has not shown current yet.", "इस सॉकेट में अभी करंट नहीं दिखा."),
    "cancel": ("The station came back before the technician.", "तकनीशियन से पहले स्टेशन चालू हो गया."),
    "tripped": ("The breaker fell again after one reset. Nobody lifts it twice.", "ब्रेकर दोबारा गिरा. अब नहीं उठाना है."),
    "unknown": ("No cause we know fits. A technician must look.", "कोई जाना हुआ कारण नहीं मिलता. तकनीशियन देखेगा."),
    "SMELL_HEAT": ("Before the first touch we ask about smoke and heat.", "छूने से पहले धुआं और गर्मी पूछते हैं."),
    "DISPATCH": ("Sending a technician now costs less than waiting.", "अभी तकनीशियन भेजना सस्ता है."),
    "WAIT_POWER": ("Nobody at the station can change this. We watch.", "स्टेशन पर कोई इसे ठीक नहीं कर सकता. हम देख रहे हैं."),
    "VERIFY": ("The technician is on his way. Nothing more to ask.", "तकनीशियन आ रहा है. और कुछ नहीं पूछना."),
    "NEIGHBOURS": ("The stations next door show if the area has power.", "पास के स्टेशन बताएंगे कि बिजली है या नहीं."),
    "LOOK": ("The answer tells the likely causes apart.", "जवाब से कारण साफ होगा."),
    "WHERE": ("We need to know the socket of this battery.", "इस बैटरी का सॉकेट जानना है."),
    "MOVE": ("This shows if the battery or the socket is bad.", "इससे पता चलेगा: बैटरी खराब है या सॉकेट."),
    "CURE": ("This can repair it, and the current will show it.", "इससे ठीक हो सकता है. करंट बताएगा."),
}  # fmt: skip


def _why(b: Belief, step: Step, why: str) -> tuple[str, str]:
    if step.action == "SMELL_HEAT":
        why = "SMELL_HEAT"
    elif why not in WHY:
        why = "LOOK" if why.startswith("LOOK") else "CURE"
    cause, p = top(b, 1)[0]
    names = [B["name"][c.split(":")[0]] for c in cause.split("+")]
    units = [c.partition(":")[2] for c in cause.split("+")]
    en, hi = (" + ".join(f"{n[i]} {u}".strip() for n, u in zip(names, units, strict=True)) for i in (0, 1))
    return f"Most likely {p:.0%}: {en}. {WHY[why][0]}", f"सबसे संभव {p:.0%}: {hi}. {WHY[why][1]}"
