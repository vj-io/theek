"""The gate in front of every step. It does not trust the brain: whatever is not clearly allowed is refused."""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from theek.types import Station, Step

HOT_C = 55.0  # an assumption: from here on no hand near a lithium pack. The same as hot_c in brain/beliefs.yaml


@dataclass
class Facts:
    """What the gate needs to know about a case."""

    station: Station
    hazard: bool = False
    smell_clear: bool = False
    hot_battery: bool = False
    area_dark: bool = False
    batteries: frozenset[str] = frozenset()  # in this station now
    where: dict[str, int] = field(default_factory=dict)  # battery: socket, as far as known
    asked: Counter[str] = field(default_factory=Counter)  # how often each step was already given out
    reset: frozenset[str] = frozenset()  # breakers already reset in this case
    retired: frozenset[int] = frozenset()  # out of service: nobody works there but the technician


CONDITIONS: dict[str, Callable[[Step, Facts], bool]] = {
    "smell_heat_clear": lambda s, f: f.smell_clear,
    "target_free_or_swappable": lambda s, f: f.where.get(s.args[0]) != int(s.args[1]),
    "hazard": lambda s, f: f.hazard,
    "hot_battery": lambda s, f: f.hot_battery,
    "area_dark": lambda s, f: f.area_dark,
    "tripped_again": lambda s, f: s.args[0] in f.reset,
}


def _socket(arg: str, f: Facts) -> bool:
    return arg.isdecimal() and 1 <= int(arg) <= f.station.sockets and int(arg) not in f.retired


def _breaker(arg: str, f: Facts) -> bool:
    rows = len(f.station.rows)  # with one row there is no row breaker
    return arg == "main" or (rows > 1 and arg.isdecimal() and 1 <= int(arg) <= rows)


def _battery(arg: str, f: Facts) -> bool:
    return arg in f.batteries


ARGS: dict[str, tuple[Callable[[str, Facts], bool], ...]] = {
    "LOOK_BREAKER": (_breaker,),
    "RESET": (_breaker,),
    "LOOK_LAMP": (_socket,),
    "REPLUG": (_socket,),
    "POWER_CYCLE": (_socket,),
    "COOL": (_socket,),
    "WHERE": (_battery,),
    "SET_ASIDE": (_battery,),
    "MOVE": (_battery, _socket),
    "DISPATCH": (lambda arg, f: True,),
}


def refusal(step: Step, catalogue: dict[str, dict[str, Any]], f: Facts, *, again: bool = False) -> str | None:
    """Why this step may not be given out, or None. `again` checks a step that is already out: its count is spent."""
    spec = catalogue.get(step.action)
    if spec is None:
        return "not in the catalogue"
    checks = ARGS.get(step.action, ())
    if len(step.args) != len(checks) or not all(ok(arg, f) for ok, arg in zip(checks, step.args, strict=True)):
        return "no such place"
    for name in spec["needs"]:
        if name not in CONDITIONS or not CONDITIONS[name](step, f):
            return f"needs {name}"
    for name in spec["forbidden_when"]:
        if again and name == "tripped_again":
            continue
        if name not in CONDITIONS or CONDITIONS[name](step, f):
            return name
    key = step.action if spec["who"] == "agent" else str(step)
    if not again and f.asked[key] >= spec["max_times"]:
        return "max_times"
    return None
