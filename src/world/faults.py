"""Faults of the hidden world: what they are, how they answer to hands, and how often each one is drawn.

All numbers here are invented. How a fault answers (does the second push hold, does the breaker trip again) is drawn
once, when it is hidden, so every run with this seed meets the same fault. The sealed faults are explained in SEALED.md.
"""

import math
import random
from pathlib import Path
from typing import NamedTuple

import yaml

from world.core import Refusal, Socket, Station, World

NEVER = 99  # more tries than anybody makes


class Fault(NamedTuple):
    scope: str  # area, station, row, socket, battery
    title_en: str
    title_hi: str
    sealed: bool = False


FAULTS = {
    "GRID_CUT": Fault("area", "Power cut in the area", "इलाके की बिजली गई"),
    "LOW_VOLTAGE": Fault("area", "Low voltage in the area", "इलाके में वोल्टेज कम"),
    "MAIN_TRIP": Fault("station", "Main breaker has tripped", "मेन ब्रेकर गिरा"),
    "ROW_TRIP": Fault("row", "Row breaker has tripped", "लाइन का ब्रेकर गिरा"),
    "PLUG_LOOSE": Fault("socket", "Loose plug", "प्लग ढीला"),
    "CHARGER_STUCK": Fault("socket", "Charger hangs", "चार्जर अटका"),
    "CHARGER_HOT": Fault("socket", "Charger too hot", "चार्जर ज़्यादा गरम"),
    "CHARGER_DEAD": Fault("socket", "Charger is dead", "चार्जर खराब"),
    "BATTERY_LOCKED": Fault("battery", "Battery refuses to charge", "बैटरी चार्ज नहीं ले रही"),
    "SILENT": Fault("station", "Battery radios are silent", "बैटरियों का सिग्नल बंद"),
    "SEALED_WIRE": Fault("row", "Rats cut the wire behind the breaker", "ब्रेकर के पीछे चूहों ने तार काटा", True),
    "SEALED_THREE_MINUTES": Fault("socket", "Charger stops after three minutes", "चार्जर तीन मिनट में रुकता है", True),
    "SEALED_LABELS": Fault("row", "Breaker labels are swapped, one has tripped", "ब्रेकर के नाम बदले हैं, एक गिरा है", True),
    "SEALED_METER": Fault("station", "Prepaid meter has run empty", "प्रीपेड मीटर का बैलेंस खत्म", True),
    "SEALED_PHASE": Fault("area", "One of three phases is missing in the area", "इलाके में एक फेज़ गायब", True),
    "SEALED_SWITCH": Fault("socket", "Somebody switched the charger off", "किसी ने चार्जर बंद कर दिया", True),
}


# --- hide -------------------------------------------------------------------------------------------------------------


def hide(world: World, st: Station, fault: str) -> set[str]:
    if fault == "NONE":
        mend(world, st)
        st.feeder.cut_until = st.feeder.low_until = st.feeder.phase_until = 0.0
        _flow_all(world)
        return set()
    parts = [part.partition(":")[::2] for part in fault.split("+")]
    for id, given in parts:  # all names first, so that a wrong second one leaves nothing behind
        if id not in FAULTS:
            raise Refusal("no_such_fault", f"There is no fault {id!r} to hide.", "ऐसी कोई खराबी नहीं है।")
        if given:
            _given_place(st, id, given)
    names: list[str] = []
    before = None
    for id, given in parts:
        world.hidden += 1
        rng = random.Random(f"{world.seed}/fault/{world.hidden}/{id}")
        place = _given_place(st, id, given) if given else _pick_place(st, id, before, rng)
        code = f"{id}:{_code(id, place)}" if place is not None and id != "SILENT" else id
        if code in present(world, st):
            raise Refusal("already_hidden", f"{code} is already there.", "यह खराबी पहले से है।")
        HIDE[id](world, st, place, rng, before)
        _flow_all(world)
        names.append(code)
        before = (id, place)
    return set(names)


def _flow_all(world: World) -> None:
    for st in world.stations.values():
        world.flow(st, 0.0)


def _code(id: str, place) -> str:
    if id == "SEALED_PHASE":
        return str(place.phase)
    return str(place.n if hasattr(place, "n") else place.id)


def _given_place(st: Station, id: str, given: str):
    scope = FAULTS[id].scope
    if id == "SEALED_PHASE" or scope == "row":
        for row in st.rows:
            if str(row.n) == given:
                return row
    elif scope == "socket":
        for socket in st.sockets.values():
            if str(socket.n) == given:
                return socket
    elif (scope == "battery" or id == "SILENT") and given in st.batteries:
        return st.batteries[given]
    raise Refusal("no_such_place", f"{id} cannot be hidden at {given!r}.", "यह खराबी वहाँ नहीं छिप सकती।")


def _pick_place(st: Station, id: str, before: tuple | None, rng: random.Random):
    """A place where the fault shows: a battery with room to charge. A second fault lies where the first covers it."""
    scope = FAULTS[id].scope
    near = before[1] if before else None
    if scope == "row" or id == "SEALED_PHASE":
        busy = [row for row in st.rows if len(_showing(row.sockets)) >= 2]
        return rng.choice(busy or st.rows)
    if scope in ("socket", "battery"):
        if scope == "battery" and isinstance(near, Socket) and near.battery:
            return near.battery
        sockets = near.sockets if hasattr(near, "sockets") else [s for s in st.sockets.values() if s is not near]
        if not sockets:
            raise Refusal("no_such_place", f"There is no other socket for {id}.", "दूसरा सॉकेट नहीं है।")
        socket = rng.choice(_showing(sockets) or [s for s in sockets if s.battery] or sockets)
        if scope == "socket":
            return socket
        if socket.battery:
            return socket.battery
        raise Refusal("no_battery", "There is no battery in the rack.", "रैक में कोई बैटरी नहीं है।")
    return None


def _showing(sockets: list[Socket]) -> list[Socket]:
    return [s for s in sockets if s.battery and s.battery.soc < 0.7]


def _tries(rng: random.Random, first: float, second: float) -> int:
    """How many tries this fault needs: one, two, or no number of them."""
    return rng.choices((1, 2, NEVER), (first, second, 1 - first - second))[0]


def _grid_cut(world, st, place, rng, before):
    st.feeder.cut_until = world.now + 60 * min(240, max(8, rng.lognormvariate(math.log(40), 0.7)))


def _low_voltage(world, st, place, rng, before):
    f = st.feeder
    f.low_until = world.now + 60 * rng.uniform(40, 200)
    f.sag = f.sag_now = (230 - rng.uniform(158, 174)) / st.far  # neighbours feel more or less of it
    f.rng = rng


def _main_trip(world, st, place, rng, before):
    st.main.half = rng.random() < 0.1
    st.main.worn = rng if rng.random() < 0.1 else None
    if st.volts > 0:
        st.main.up = False
    else:
        st.main.trip_on_return = True  # the surge when power comes back


def _row_trip(world, st, row, rng, before):
    row.breaker.up = False
    row.breaker.half = rng.random() < 0.1
    row.breaker.worn = rng if rng.random() < 0.12 else None


def _plug_loose(world, st, socket, rng, before):
    socket.loose = _tries(rng, 0.78, 0.12)
    socket.flicker = rng.random() < 0.3
    socket.touch = 0.0
    socket.rng = rng


def _charger_stuck(world, st, socket, rng, before):
    cycles = _tries(rng, 0.85, 0.05)
    if socket.live:
        socket.stuck = cycles
    else:
        socket.hang_next = cycles  # it hangs when power comes back


def _charger_hot(world, st, socket, rng, before):
    socket.blocked = True
    socket.fan_dead = rng.random() < 0.15
    socket.cuts_out = socket.too_hot = rng.random() < 0.35
    socket.temp = 80.0


def _charger_dead(world, st, socket, rng, before):
    socket.dead = True
    socket.lamp_dead = rng.random() < 0.65
    if before and before[1] is socket.row and before[0] == "ROW_TRIP" and rng.random() < 0.6:
        # It is the reason for the trip: it dies first, shorts a little later, and trips every reset.
        breaker = socket.row.breaker
        socket.row.short = socket
        socket.smell = rng.random() < 0.2
        breaker.up, breaker.worn, breaker.trip_at = True, None, world.now + rng.uniform(40, 240)


def _battery_locked(world, st, battery, rng, before):
    battery.locked = True


def _silent(world, st, battery, rng, before):
    until = world.now + 60 * rng.uniform(30, 150)
    racked = [s.battery for s in st.sockets.values() if s.battery]
    for b in [battery] if battery else rng.sample(racked, math.ceil(len(racked) * rng.uniform(0.5, 1))):
        b.silent_until = until


def _wire(world, st, row, rng, before):
    row.cut = True


def _three_minutes(world, st, socket, rng, before):
    socket.stops_early = True


def _labels(world, st, row, rng, before):
    others = [r for r in st.rows if r is not row]
    if not others or st.labels[row.n] is not row:
        raise Refusal("no_such_place", "There are no two labels to swap.", "बदलने के लिए दो नाम नहीं हैं।")
    other = rng.choice(others)
    st.labels[row.n], st.labels[other.n] = st.labels[other.n], row
    row.breaker.up = False


def _meter(world, st, place, rng, before):
    st.meter_empty = True


def _phase(world, st, row, rng, before):
    st.feeder.phase = row.phase
    st.feeder.phase_until = world.now + 60 * rng.uniform(40, 180)


def _switch(world, st, socket, rng, before):
    socket.on = False


HIDE = {
    "GRID_CUT": _grid_cut,
    "LOW_VOLTAGE": _low_voltage,
    "MAIN_TRIP": _main_trip,
    "ROW_TRIP": _row_trip,
    "PLUG_LOOSE": _plug_loose,
    "CHARGER_STUCK": _charger_stuck,
    "CHARGER_HOT": _charger_hot,
    "CHARGER_DEAD": _charger_dead,
    "BATTERY_LOCKED": _battery_locked,
    "SILENT": _silent,
    "SEALED_WIRE": _wire,
    "SEALED_THREE_MINUTES": _three_minutes,
    "SEALED_LABELS": _labels,
    "SEALED_METER": _meter,
    "SEALED_PHASE": _phase,
    "SEALED_SWITCH": _switch,
}


# --- see and mend -----------------------------------------------------------------------------------------------------


def present(world: World, st: Station) -> set[str]:
    """Read from the state of every part, so that faults made by hand (a lever pushed down) count too."""
    now, feeder = world.now, st.feeder
    names = set()
    if feeder.cut_until > now:
        names.add("GRID_CUT")
    if feeder.low_until > now and feeder.sag * st.far > 30:  # under 200 V chargers give less
        names.add("LOW_VOLTAGE")
    if feeder.phase_until > now and feeder.phase in {row.phase for row in st.rows}:
        names.add(f"SEALED_PHASE:{feeder.phase}")
    if not st.main.up or st.main.trip_on_return or st.main.trip_at is not None:
        names.add("MAIN_TRIP")
    if st.meter_empty:
        names.add("SEALED_METER")
    for row in st.rows:
        if not row.breaker.up or row.breaker.trip_at is not None:
            right_label = st.labels[row.n] is row
            names.add(f"{'ROW_TRIP' if right_label else 'SEALED_LABELS'}:{row.n}")
        if row.cut:
            names.add(f"SEALED_WIRE:{row.n}")
    for s in st.sockets.values():
        wrong = {
            "PLUG_LOOSE": s.loose or (s.battery and not s.plug_in),
            "CHARGER_STUCK": s.stuck or s.hang_next,
            "CHARGER_HOT": s.temp is not None,
            "CHARGER_DEAD": s.dead,
            "SEALED_THREE_MINUTES": s.stops_early,
            "SEALED_SWITCH": not s.on,
        }
        names.update(f"{id}:{s.n}" for id, here in wrong.items() if here)
    for b in st.batteries.values():
        if b.locked and not b.out:
            names.add(f"BATTERY_LOCKED:{b.id}")
        if b.silent_until > now and not b.out:
            names.add("SILENT")
    return names


def mend(world: World, st: Station, socket: Socket | None = None) -> set[str]:
    before = present(world, st)
    if socket:
        socket.renew()
        if socket.row.short is socket:
            socket.row.short = None
        batteries = [socket.battery] if socket.battery else []
    else:
        st.main.renew()
        st.meter_empty = False
        for row in st.rows:
            row.breaker.renew()
            row.cut, row.short = False, None
            st.labels[row.n] = row
        for s in st.sockets.values():
            s.renew()
        batteries = st.batteries.values()
    for b in batteries:
        b.locked, b.silent_until = False, 0.0
    world.flow(st, 0.0)
    return before - present(world, st)


# --- how often --------------------------------------------------------------------------------------------------------

MIXES = yaml.safe_load((Path(__file__).parent / "mixes.yaml").read_text())


def draw(mix: str, seed: int) -> str:
    """One case of a mix, as a fault for World.sabotage. The world picks the places."""
    weights = {**MIXES["single"][mix], **MIXES["double"], **MIXES["sealed"]}
    return random.Random(f"{mix}/{seed}").choices(list(weights), list(weights.values()))[0]
