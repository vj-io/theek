"""Types shared by the brain, the service and the evaluation. Meaning: docs/CONTRACTS.md, sections 2 to 6."""

from dataclasses import dataclass, field
from enum import StrEnum


class Status(StrEnum):
    CHARGING = "charging"
    WEAK = "weak"
    NONE = "none"
    FULL = "full"
    SILENT = "silent"


@dataclass(frozen=True, slots=True)
class Station:
    """What an asset register knows about a station. No truth in it."""

    id: str
    name: str
    lat: float
    lon: float
    sockets: int
    rows: tuple[tuple[int, ...], ...]
    feeder: str | None = None


@dataclass(frozen=True, slots=True)
class Report:
    battery: str
    station: str | None
    ts: float  # station time, seconds since 1970
    soc: float
    current_a: float | None = None
    voltage_v: float | None = None
    temp_c: float | None = None
    source: str = "sim"  # sim, laptop, browser
    mains: bool | None = None


@dataclass(frozen=True, slots=True)
class Reading:
    battery: str
    status: Status
    ts: float
    soc: float
    ratio: float | None = None  # measured current over the current this charge level should draw
    basis: str = "current"  # current or mains
    temp_c: float | None = None


@dataclass(frozen=True, slots=True)
class Line:
    """The station as one row of numbers."""

    sockets: int
    working: int
    wanting: int
    drawing: int
    full: int
    silent: int
    held: int = 0  # pairs promised to drivers; the service fills it in

    @property
    def shortfall(self) -> int:
        """Sockets that should charge and do not. Silence is unknown, so it never counts as a fault."""
        return max(0, min(self.sockets - self.silent, self.wanting) - self.drawing)


@dataclass(frozen=True, slots=True)
class Step:
    """One step from the catalogue. str(step) is its name in the contracts, for example MOVE:B-0147:4."""

    action: str
    args: tuple[str, ...] = ()

    def __str__(self) -> str:
        return ":".join((self.action, *self.args))


@dataclass(frozen=True, slots=True)
class Claim:
    """What somebody said, after rules (or a model) read it."""

    kind: str  # answer, done, cannot, fixed, hazard, where, unknown
    value: str | None = None  # yes, no, or the text
    socket: int | None = None
    battery: str | None = None
    confidence: float = 1.0


@dataclass(frozen=True, slots=True)
class Option:
    step: Step
    cost_min: float  # expected minutes of lost charging if this step comes next
    chosen: bool = False


@dataclass(frozen=True, slots=True)
class Choice:
    step: Step
    options: tuple[Option, ...] = ()
    why_en: str = ""
    why_hi: str = ""


@dataclass(frozen=True, slots=True)
class Proof:
    """Has this socket shown that it works since the last step?"""

    socket: int
    battery: str | None
    reports: int
    needed: int
    ok: bool
    basis: str = "current"


@dataclass(slots=True)
class History:
    """What was already done in this case. The brain reads it; the service writes it."""

    steps: list[Step] = field(default_factory=list)
    failed: list[Step] = field(default_factory=list)  # done or claimed done, and current did not change
    refused: list[Step] = field(default_factory=list)  # the partner cannot or will not
    dispatched: bool = False
