"""One seed after another: every arm of a case starts from a copy of the same station."""

import pickle
import time
from collections.abc import Sequence

from world import Robot

from .arms import checklist, primary, product, technician
from .score import ARMS, ERRORS, MIXES, PRIMARY, SIDE_ERROR
from .shop import ID, MOVED_EVERY, TECHNICIAN, Healthy, Shop, is_sealed, right, until_open

SETTINGS = tuple(TECHNICIAN)
LARGE = (5, 8)
MOVES = ("right", "lost", "visits", "closed_dead", "dead_at_limit")  # what the technician's numbers can change


class Chance(float):
    """How often the partner is wrong. It remembers the numbers it was compared with."""

    def __init__(self, value: float):
        self.drawn: list[float] = []

    def __gt__(self, number: float) -> bool:
        self.drawn.append(number)
        return float(self) > number


def seed_rows(
    seed: int,
    mixes: Sequence[str] = MIXES,
    shape: tuple[int, int] = (3, 4),
    errors: Sequence[float] = ERRORS,
    use: Sequence[str] = (*ARMS, "word_told"),
    moved_every: int = MOVED_EVERY,
) -> list[dict]:
    """The cases of one seed, one for each mix, in every arm. Only the primary ones run at every partner error."""
    healthy = Healthy(seed, *shape)
    settings = SETTINGS if moved_every and seed % moved_every == 0 else SETTINGS[:1]
    return [row for mix in mixes for row in _case(healthy, mix, errors, use, settings)]


def _case(
    healthy: Healthy, mix: str, errors: Sequence[float], use: Sequence[str], settings: Sequence[str]
) -> list[dict]:
    shop = healthy.broken(mix)
    truth, broken = shop.truth, pickle.dumps(shop)
    opened = until_open(shop)
    saved, times = pickle.dumps(shop), (shop.opened, shop.limit)

    def fresh(data: bytes, error: float, setting: str = "base") -> Shop:
        case = pickle.loads(data)  # noqa: S301  our own bytes
        case.robot, case.setting = Robot(case.world, ID, error), setting
        return case

    def simple(arm: str, errors: Sequence[float]) -> dict[float, list[dict]]:
        """His mistakes are drawn for each step, so a case in which no number fell between two error rates is the same
        case at both of them: it runs once. Not in the arm that is told his error rate."""
        if not opened:
            return {error: [fresh(saved, error).row()] for error in errors}
        found: dict[float, list[dict]] = {}
        for error in sorted(errors, reverse=True):
            if error in found:
                continue
            case = fresh(saved, chance := Chance(error))
            {"checklist": checklist, "technician": technician}.get(arm, lambda x: primary(x, arm))(case)
            wrong = max((x for x in chance.drawn if x < error), default=-1.0)
            same = [error] if arm == "word_told" else [e for e in errors if wrong < e <= error]
            rows = case.outcomes(settings if SIDE_ERROR in same else SETTINGS[:1])
            found |= {e: [dict(x) for x in (rows if e == SIDE_ERROR else rows[:1])] for e in same}
        return found

    def engine() -> list[dict]:
        found = []
        for setting in settings:  # it sends its technician while the case goes on, so the whole case runs again
            case = fresh(broken, SIDE_ERROR, setting)
            case.opened, case.limit = times
            began = time.process_time()
            product(case, healthy.heard)
            found += case.outcomes([setting])
            found[-1]["cpu_s"] = round(time.process_time() - began, 2)
            if not case.sent:
                break
        return found

    rows = []
    for arm in use:
        some = errors if arm in PRIMARY else (SIDE_ERROR,)
        for error, found in ({SIDE_ERROR: engine()} if arm == "product" else simple(arm, some)).items():
            for x in found:
                x["right"] = None if arm == "technician" else right(x["cause"], truth)
            row = {"mix": mix, "seed": healthy.seed, "error": error, "arm": arm, "opened": opened}
            row |= {"sealed": is_sealed(truth)} | found[0]
            for x in found[1:]:
                row |= {f"{k}_{x['setting']}": x[k] for k in MOVES}
            rows.append(row)
    return rows


def large_rows(seed: int) -> list[dict]:
    """The primary comparison and the product on 40 sockets in five rows, with the time of every choice."""
    from theek import engine

    choose, times = engine.choose, []

    def timed(*args, **more):
        began = time.process_time()
        found = choose(*args, **more)
        times.append(f"{1000 * (time.process_time() - began):.1f}")
        return found

    engine.choose = timed
    try:
        rows = seed_rows(seed, ("mixed",), LARGE, (SIDE_ERROR,), ("word", "current", "product"), moved_every=0)
    finally:
        engine.choose = choose
    rows[-1]["choice_ms"] = " ".join(times)
    return rows
