"""Check what batteries and driver apps send. A bad entry is dropped and counted; it never stops the good ones."""

from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, OnErrorOmit, TypeAdapter, ValidationError
from pydantic_core import from_json

from theek.drivers import Driver
from theek.engine import MAX_DRIVERS, Engine
from theek.texts import Refused
from theek.types import Report

MAX_ENTRIES = 2000
Code = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")]


class Entry(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    ts: AwareDatetime


class ReportIn(Entry):
    battery: Code
    station: Code | None
    current_a: float | None = Field(None, ge=-100, le=100)
    voltage_v: float | None = Field(None, ge=0, le=150)
    soc: float = Field(ge=0, le=1)
    temp_c: float | None = Field(None, ge=-40, le=200)
    source: Literal["sim", "laptop", "browser"] = "sim"
    mains: bool | None = None


class DriverIn(Entry):
    driver: Code
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    heading: Code | None
    range_km: float = Field(ge=0, le=1000)
    eta_min: float = Field(ge=0, le=1440)
    needs: int = Field(ge=1, le=2)


REPORTS = TypeAdapter(list[OnErrorOmit[ReportIn]])
DRIVERS = TypeAdapter(list[OnErrorOmit[DriverIn]])


def ingest(engine: Engine, body: bytes, *, dock: bool = False) -> dict[str, int]:
    """Take in one batch. `dock` is the narrow way in for one real device."""
    try:
        data = from_json(body, allow_inf_nan=False)
        raw, raw_drivers = data.get("reports") or [], data.get("drivers") or []
        if len(raw) > MAX_ENTRIES or len(raw_drivers) > MAX_ENTRIES:
            raise Refused(413, "too_large")
        found, drivers = REPORTS.validate_python(raw), DRIVERS.validate_python(raw_drivers)
    except (ValueError, AttributeError, TypeError, ValidationError) as e:
        raise Refused(400, "bad_request") from e
    if dock:
        _only_its_own(engine, found, len(raw_drivers))
    engine.dropped["impossible"] += len(raw) - len(found) + len(raw_drivers) - len(drivers)
    accepted = engine.take([
        Report(r.battery, r.station, r.ts.timestamp(), r.soc, r.current_a, r.voltage_v, r.temp_c, r.source, r.mains)
        for r in found
    ])
    accepted += engine.drivers.take([
        Driver(d.driver, d.ts.timestamp(), d.lat, d.lon, d.heading, d.range_km, d.eta_min, d.needs) for d in drivers
    ], MAX_DRIVERS)
    return {"accepted": accepted, "dropped": len(raw) + len(raw_drivers) - accepted}


def _only_its_own(engine: Engine, found: list[ReportIn], drivers: int) -> None:
    """A dock speaks for one real battery in a table room, never for a swap battery and never for a driver."""
    known = engine.batteries.get(found[0].battery) if found else None
    if (
        drivers or len(engine.sites) != 1 or len({r.battery for r in found}) > 1
        or any(r.source == "sim" or r.mains is None for r in found)
        or known is not None and known.report.source == "sim"
    ):
        raise Refused(403, "not_yours")
