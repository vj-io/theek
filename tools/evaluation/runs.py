"""One seed after another: every arm of a case starts from a copy of the same station."""

import pickle
import time
from collections.abc import Sequence

from world import Robot

from .arms import checklist, primary, product, technician
from .score import ARMS, ERRORS, MIXES, SIDE_ERROR
from .shop import ID, TECHNICIAN, Healthy, Shop, is_sealed, right, until_open

SETTINGS = tuple(TECHNICIAN)
LARGE = (5, 8)
MOVES = ("right", "lost", "visits", "closed_dead", "dead_at_limit")  # what the technician's numbers can change


def seed_rows(
    seed: int,
    mixes: Sequence[str] = MIXES,
    shape: tuple[int, int] = (3, 4),
    errors: Sequence[float] = ERRORS,
    use: Sequence[str] = ARMS,
) -> list[dict]:
    """The cases of one seed, one for each mix, in every arm. Only "word" and "current" run at every partner error."""
    healthy = Healthy(seed, *shape)
    return [row for mix in mixes for row in _case(healthy, mix, errors, use)]


def _case(healthy: Healthy, mix: str, errors: Sequence[float], use: Sequence[str]) -> list[dict]:
    shop = healthy.broken(mix)
    truth, broken = shop.truth, pickle.dumps(shop)
    opened = until_open(shop)
    saved, times = pickle.dumps(shop), (shop.opened, shop.limit)

    def fresh(data: bytes, error: float, setting: str = "base") -> Shop:
        case = pickle.loads(data)  # noqa: S301  our own bytes
        case.robot, case.setting = Robot(case.world, ID, error), setting
        return case

    def simple(error: float, arm: str) -> list[dict]:
        case = fresh(saved, error)
        if not opened:
            return [case.row()]
        {"checklist": checklist, "technician": technician}.get(arm, lambda x: primary(x, arm))(case)
        return case.outcomes(SETTINGS if error == SIDE_ERROR else SETTINGS[:1])

    def engine() -> list[dict]:
        found = []
        for setting in SETTINGS:  # it sends its technician while the case goes on, so the whole case runs again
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
        for error in errors if arm in ("word", "current") else (SIDE_ERROR,):
            found = engine() if arm == "product" else simple(error, arm)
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
        rows = seed_rows(seed, ("mixed",), LARGE, (SIDE_ERROR,), ("word", "current", "product"))
    finally:
        engine.choose = choose
    rows[-1]["choice_ms"] = " ".join(times)
    return rows
