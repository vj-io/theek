"""The hidden world: batteries, chargers, breakers, feeders, partners and drivers of a few invented shops.

Time moves in ticks of five seconds, so step(600) and 600 times step(1) give the same world. Every random choice
comes from a stream of its own (radio, shop, drivers, each fault), so that one different hand action does not
reshuffle the rest: two runs with the same seed stay comparable.

Current flows only when every link is good: feeder, meter, main breaker, row breaker, wire, charger, plug, battery.
Faults change a link (faults.py). Nothing here writes a symptom.
"""

import inspect
import math
import random
from datetime import UTC, datetime

from theek.types import Report

TICK = 5.0
START = datetime(2027, 1, 4, 0, 30, tzinfo=UTC).timestamp()  # six in the morning in Gurugram
RATE = 25.0  # ampere, up to TAPER
TAPER = 0.80
FULL = 0.95  # here the current has fallen to 2.5 A and the charger stops
SLOPE = (RATE - 2.5) / (FULL - TAPER)
SOC_PER_AMP_SECOND = 1 / (3600 * 2000 / 51.2)  # 2 kWh at 51.2 V
KM = 45.0  # one full battery, or one full pair on a heavier vehicle
CRUISE, HURRY = 13.0, 18.0  # km/h: between fares with waiting, and straight to a station
LOST = 1 / 200
HEAT_TAU = 480.0  # seconds in which a charger follows its heat


class Refusal(Exception):
    """Something nobody can do in this state. The text is for the person who tried it."""

    def __init__(self, code: str, en: str, hi: str):
        super().__init__(en)
        self.code, self.en, self.hi = code, en, hi


class Battery:
    __slots__ = ("amps", "id", "locked", "next", "out", "silent_until", "soc", "socket", "station", "temp")

    def __init__(self, id: str, soc: float, first: float):
        self.id, self.soc, self.next = id, soc, first
        self.station: Station | None = None  # None on the road
        self.socket: Socket | None = None  # None on the shelf
        self.amps = 0.0
        self.temp = 32.0
        self.locked = False  # its own electronics refuse to charge
        self.out = False  # taken out of use and switched off
        self.silent_until = 0.0


class Socket:
    """One place in the rack with its charger and its plug."""

    __slots__ = (
        "battery", "blocked", "closed", "cutoff", "cuts_out", "dark_since", "dead", "drained", "fan_dead", "flicker",
        "hang_next", "lamp_dead", "live", "loose", "n", "on", "plug_in", "rng", "row", "smell", "started",
        "stops_early", "stuck", "temp", "too_hot", "touch", "touch_until",
    )  # fmt: skip

    def __init__(self, n: int, row: "Row", cutoff: float):
        self.n, self.row, self.cutoff = n, row, cutoff
        self.battery: Battery | None = None
        self.live = True
        self.dark_since = self.started = 0.0
        self.renew()

    def renew(self) -> None:
        """A charger, plug and wire end as good as new."""
        self.on = self.plug_in = True
        self.dead = self.lamp_dead = self.smell = False
        self.stuck = 0  # power cycles still needed, 0 when it runs
        self.hang_next = 0  # the same, but it hangs only when power comes back
        self.loose = 0  # firm pushes still needed, 0 when the contact is good
        self.flicker = False
        self.touch, self.touch_until = 0.0, 0.0  # quality of a loose contact, and until when
        self.blocked = self.fan_dead = self.cuts_out = self.too_hot = False
        self.temp: float | None = None  # followed only while something is wrong with the air
        self.stops_early = False
        self.closed = False  # taped off: the partner puts nothing in it until it is repaired
        self.rng: random.Random | None = None


class Breaker:
    __slots__ = ("half", "trip_at", "trip_on_return", "up", "worn")

    def __init__(self) -> None:
        self.renew()

    def renew(self) -> None:
        self.up = True
        self.half = False  # tripped, but the lever stands in the middle and does not look down
        self.worn: random.Random | None = None  # trips again some minutes after every reset
        self.trip_at: float | None = None
        self.trip_on_return = False


class Row:
    __slots__ = ("breaker", "cut", "n", "phase", "short", "sockets")

    def __init__(self, n: int):
        self.n = n  # 1, 2, 3 as in the register
        self.phase = (n - 1) % 3 + 1  # rows are spread over the three phases of the feeder; the room is on phase 1
        self.breaker = Breaker()
        self.cut = False  # the wire behind the breaker
        self.short: Socket | None = None  # a charger that trips the breaker whenever it gets power
        self.sockets: list[Socket] = []


class Feeder:
    __slots__ = ("cut_until", "low_until", "phase", "phase_until", "rng", "sag", "sag_now")

    def __init__(self) -> None:
        self.cut_until = self.low_until = self.phase_until = 0.0
        self.sag = self.sag_now = 0.0  # volts missing at a shop with far = 1
        self.phase = 0  # the missing one of three
        self.rng = random.Random(0)


class Station:
    def __init__(self, shop: dict, feeder: Feeder, seed: int, x: float, y: float):
        self.id, self.name, self.feeder, self.x, self.y = shop["id"], shop["name"], feeder, x, y
        rng = self.rng = random.Random(f"{seed}/shop/{self.id}")
        self.far = rng.uniform(0.5, 1.2)  # how much of the feeder's sag reaches this shop
        self.inverter = rng.random() < 0.2  # keeps the room lights on in the dark; the rack is not on it
        self.main = Breaker()
        self.meter_empty = False
        self.rows = [Row(i + 1) for i in range(len(shop["rows"]))]
        self.labels = {row.n: row for row in self.rows}  # what is written beside a lever, and the row it feeds
        self.sockets: dict[int, Socket] = {}
        for row, numbers in zip(self.rows, shop["rows"], strict=True):
            for n in numbers:
                self.sockets[n] = Socket(n, row, rng.uniform(150, 166))
                row.sockets.append(self.sockets[n])
        self.batteries: dict[str, Battery] = {}
        self.promised: dict[str, int] = {}  # driver: full batteries kept for him
        self.visit: float | None = None  # when the partner next goes to the rack
        self.volts = 230.0
        self.powered = self.lights = True

    def put_in(self, socket: Socket, battery: Battery, now: float) -> None:
        socket.battery, battery.socket, battery.out = battery, socket, False
        socket.plug_in = True
        self.push(socket, now)

    def push(self, socket: Socket, now: float) -> None:
        """The plug is pushed home. Some worn plugs need it twice, some never hold."""
        socket.loose = max(0, socket.loose - 1)
        socket.started = now

    def full(self) -> list[Battery]:
        """Full batteries, those on the shelf first."""
        ready = [b for b in self.batteries.values() if b.soc >= FULL and not b.out]
        return sorted(ready, key=lambda b: b.socket is not None)


class Driver:
    def __init__(self, id: str, batteries: list[Battery], home: Station, x: float, y: float, turn_at: float):
        self.id, self.batteries, self.home, self.x, self.y = id, batteries, home, x, y
        self.turn_at = turn_at  # km left at which he looks for a station
        self.goal = (x, y)
        self.heading: Station | None = None
        self.seen: set[str] = set()  # shops that had nothing for him on this trip
        self.stranded = False
        self.wait_until = 0.0
        self.told = 0

    @property
    def range_km(self) -> float:
        return min(b.soc for b in self.batteries) * KM


class World:
    def __init__(self, layout: dict, seed: int, start: float = START, full: bool = False):
        """full: every socket of the first shop holds a battery that wants charge. For the stage, never for a run."""
        self.seed, self.clock, self.now = seed, start, start
        rng = random.Random(f"{seed}/start")
        self.radio = random.Random(f"{seed}/radio")
        self.road = random.Random(f"{seed}/road")
        self.robots: list = []  # robot.py puts itself here
        self.score = {"arrived_ok": 0, "wasted": 0, "stranded": 0, "km": 0.0}
        self.hidden = 0  # how many faults were hidden so far; part of their seed
        self._air: list[tuple[float, Report]] = []
        self._ticks = 0

        shops = layout["stations"]
        self.origin = (shops[0]["lat"], shops[0]["lon"])
        self._km = (111.2, 111.2 * math.cos(math.radians(self.origin[0])))
        self.feeders: dict[str, Feeder] = {}
        self.stations: dict[str, Station] = {}
        self.batteries: list[Battery] = []
        self.fleet: list[Driver] = []
        code = rng.randrange(100, 900)

        def battery(soc: float) -> Battery:
            made = Battery(f"B-{code + len(self.batteries):04d}", soc, start + rng.uniform(0, 30))
            self.batteries.append(made)
            return made

        for shop in shops:
            feeder = self.feeders.setdefault(shop.get("feeder") or f"own {shop['id']}", Feeder())
            x, y = (shop["lon"] - self.origin[1]) * self._km[1], (shop["lat"] - self.origin[0]) * self._km[0]
            st = self.stations[shop["id"]] = Station(shop, feeder, seed, x, y)
            size = len(st.sockets)
            busy = rng.sample(sorted(st.sockets), round(size * rng.uniform(0.5, 0.9)))
            for i in range(round(size * rng.uniform(1.8, 2.0))):
                b = battery(_charged_for(rng.random()) if i < len(busy) else FULL)
                b.station = st
                st.batteries[b.id] = b
                if i < len(busy):
                    st.put_in(st.sockets[busy[i]], b, start)
            if full and shop is shops[0]:  # no random draw here: everything else stays as it is without the flag
                spare = [b for b in st.batteries.values() if b.socket is None]
                for socket in st.sockets.values():
                    if socket.battery is None:
                        st.put_in(socket, spare.pop(), start)
                    socket.battery.soc = min(socket.battery.soc, 0.6 - 0.03 * (socket.n % 10))
            for _ in range(round(size * 0.77)):
                carried = [battery(0.0) for _ in range(rng.choice((1, 2)))]
                turn_at = rng.uniform(8, 12)
                for b in carried:
                    b.soc = rng.uniform(turn_at / KM, FULL)
                carried[-1].soc = carried[0].soc
                away = (x + rng.uniform(-2, 2), y + rng.uniform(-2, 2))
                self.fleet.append(Driver(f"D-{len(self.fleet) + 1:03d}", carried, st, *away, turn_at))
            self.flow(st, 0.0)

    # --- time -------------------------------------------------------------------------------------------------------

    def step(self, seconds: float) -> None:
        self.clock += seconds
        while self.now + TICK <= self.clock + 1e-6:
            self.now += TICK
            self._ticks += 1
            for feeder in self.feeders.values():
                if feeder.low_until > self.now and self._ticks % 12 == 0:
                    feeder.sag_now = feeder.sag * feeder.rng.uniform(0.94, 1.06)
            for st in self.stations.values():
                self.flow(st, TICK)
                if st.visit is not None and st.visit <= self.now:
                    self._serve(st)
            if self._ticks % 3 == 0:
                self._drive(3 * TICK)
            self._report()
            for robot in self.robots:
                robot.tick()

    def room_temp(self) -> float:
        """30 degrees before sunrise, 42 in the afternoon."""
        hour = ((self.now + 19800) % 86400) / 3600
        return 36 + 6 * math.sin((hour - 9) * math.pi / 12)

    # --- electricity ------------------------------------------------------------------------------------------------

    def flow(self, st: Station, dt: float) -> None:
        """Charge for dt seconds with the old current, then find the new current of every socket."""
        now, feeder, main = self.now, st.feeder, st.main
        if feeder.cut_until > now:
            st.volts = 0.0
        else:
            st.volts = 230 - feeder.sag_now * st.far if feeder.low_until > now else 230.0
            if main.trip_on_return:
                main.up = main.trip_on_return = False
        if main.trip_at is not None and main.trip_at <= now and st.volts > 0:
            main.up, main.trip_at = False, None
        st.powered = st.volts > 0 and main.up and not st.meter_empty
        phase = feeder.phase if feeder.phase_until > now else 0
        st.lights = st.inverter or (st.powered and phase != 1)
        for row in st.rows:
            breaker = row.breaker
            fed = st.powered and phase != row.phase
            if fed and breaker.trip_at is not None and breaker.trip_at <= now:
                breaker.up, breaker.trip_at = False, None
            elif fed and breaker.up and row.short and row.short.on and breaker.trip_at is None:
                breaker.trip_at = now + TICK
            fed = fed and breaker.up and not row.cut
            for socket in row.sockets:
                if socket.live != (fed and socket.on):
                    self._switch(socket, not socket.live)
                if socket.temp is not None:
                    self._warm(socket, dt)
                b = socket.battery
                if b is not None:
                    if b.amps:
                        b.soc += b.amps * dt * SOC_PER_AMP_SECOND
                        if b.soc >= FULL:
                            self._call(st)
                    b.amps = self._amps(socket, b, st.volts)

    def _switch(self, socket: Socket, live: bool) -> None:
        """Power at the charger came or went. Off for five seconds or more is a power cycle, whoever caused it."""
        socket.live = live
        if not live:
            socket.dark_since = self.now
            return
        socket.started = self.now
        if self.now - socket.dark_since >= 5:
            socket.stuck = max(0, socket.stuck - 1)
        if socket.hang_next:
            socket.stuck, socket.hang_next = socket.hang_next, 0

    def _amps(self, socket: Socket, b: Battery, volts: float) -> float:
        if not (socket.live and socket.plug_in) or socket.dead or socket.stuck or socket.too_hot:
            return 0.0
        if b.locked or b.soc >= FULL:
            return 0.0
        gives = RATE
        if volts < 200:  # the charger gives less, and below its own limit nothing
            if volts < socket.cutoff:
                return 0.0
            gives *= (volts - 145) / 55
        if socket.temp is not None and socket.temp > 70 and not socket.cuts_out:
            gives *= max(0.15, 1 - (socket.temp - 70) / 15)
        if socket.stops_early and self.now - socket.started > 180:
            return 0.0
        amps = min(_wants(b.soc), gives)
        if socket.loose:
            if socket.flicker and socket.touch_until <= self.now:
                socket.touch = socket.rng.choice((0.0, socket.rng.uniform(0.15, 0.5)))
                socket.touch_until = self.now + socket.rng.uniform(30, 180)
            amps *= socket.touch
        return amps

    def _warm(self, socket: Socket, dt: float) -> None:
        """Heat of a charger whose air is or was blocked. A healthy one stays near room + 20 and is not followed."""
        per_amp = 4.0 if socket.blocked else 3.4 if socket.fan_dead else 0.8
        amps = socket.battery.amps if socket.battery else 0.0
        socket.temp += (self.room_temp() + per_amp * amps - socket.temp) * dt / HEAT_TAU
        if socket.cuts_out:
            socket.too_hot = socket.temp > (62 if socket.too_hot else 82)
        if not (socket.blocked or socket.fan_dead) and socket.temp < 65:
            socket.temp, socket.too_hot = None, False

    # --- the partner's daily work -----------------------------------------------------------------------------------

    def _call(self, st: Station) -> None:
        """Something is to do at the rack. The partner comes after a minute or so and does all of it in one visit.

        While batteries queue for a socket he stays close and is quicker."""
        if st.visit is None:
            waiting = sum(b.socket is None and b.soc < FULL and not b.out for b in st.batteries.values())
            free = sum(socket.battery is None and not socket.closed for socket in st.sockets.values())
            st.visit = self.now + (st.rng.uniform(30, 60) if waiting > free else st.rng.uniform(45, 100))

    def _serve(self, st: Station) -> None:
        st.visit = None
        free = []
        for socket in st.sockets.values():
            if socket.battery and socket.battery.soc >= FULL:
                self._take_off(socket.battery)
            if socket.battery is None and not socket.closed:
                free.append(socket)
        st.rng.shuffle(free)
        waiting = [b for b in st.batteries.values() if b.socket is None and not b.out and b.soc < FULL]
        waiting.sort(key=lambda b: b.soc)
        for b, socket in zip(waiting, free, strict=False):
            st.put_in(socket, b, self.now)
        self.flow(st, 0.0)

    @staticmethod
    def _take_off(b: Battery) -> None:
        if b.socket:
            b.socket.battery = b.socket = None
        b.amps = 0.0

    # --- drivers ----------------------------------------------------------------------------------------------------

    def _drive(self, dt: float) -> None:
        for d in self.fleet:
            if d.wait_until:
                if d.wait_until <= self.now:
                    d.x, d.y = d.heading.x, d.heading.y
                    self._arrive(d)
                continue
            x, y = (d.heading.x, d.heading.y) if d.heading else d.goal
            left = math.hypot(x - d.x, y - d.y)
            km = min(left, (HURRY if d.heading else CRUISE) * dt / 3600)
            if left > 0:
                d.x += (x - d.x) * km / left
                d.y += (y - d.y) * km / left
            for b in d.batteries:
                b.soc = max(0.0, b.soc - km / KM)
            if d.heading:
                self.score["km"] += km
                if km >= left:
                    self._arrive(d)
                elif d.range_km <= 0:  # empty on the road; somebody brings him in after an hour
                    self._strand(d, 3600)
            elif d.range_km <= d.turn_at:
                near = min(self.stations.values(), key=lambda st: math.hypot(st.x - d.x, st.y - d.y))
                d.heading = d.home if self.road.random() < 0.85 else near
            elif km >= left:
                d.goal = (d.home.x + self.road.uniform(-2.5, 2.5), d.home.y + self.road.uniform(-2.5, 2.5))

    def _strand(self, d: Driver, seconds: float) -> None:
        if not d.stranded:
            self.score["stranded"] += 1
        d.stranded, d.wait_until = True, self.now + seconds

    def _arrive(self, d: Driver) -> None:
        st, need = d.heading, len(d.batteries)
        full = st.full()
        if len(full) - sum(n for who, n in st.promised.items() if who != d.id) >= need:
            self._forget(d)
            for b in full[:need]:
                self._take_off(b)
                del st.batteries[b.id]
                b.station = None
            for b in d.batteries:
                b.station = st
                st.batteries[b.id] = b
            self._call(st)
            d.batteries = full[:need]
            if not d.stranded:
                self.score["arrived_ok"] += 1
            d.heading, d.stranded, d.wait_until, d.seen = None, False, 0.0, set()
            return
        if d.stranded:
            d.wait_until = self.now + 300
            return
        self.score["wasted"] += 1
        d.seen.add(st.id)
        others = [s for s in self.stations.values() if s.id not in d.seen]
        near = min(others, key=lambda s: math.hypot(s.x - d.x, s.y - d.y), default=None)
        if near is None or math.hypot(near.x - d.x, near.y - d.y) > d.range_km:
            self._strand(d, 300)  # nothing here and nothing within reach: he waits at this shop
        else:
            d.heading = near

    def _forget(self, d: Driver) -> None:
        for st in self.stations.values():
            st.promised.pop(d.id, None)

    def tell(self, driver: str, kind: str, station: str | None = None, obeys: float = 1.0) -> bool:
        """A message to one driver: keep, hold (full ones are kept for him) or redirect. True when he follows it."""
        d = next((d for d in self.fleet if d.id == driver), None)
        if d is None or d.heading is None:
            raise Refusal(
                "no_such_driver", "This driver is not on his way to a station.", "यह ड्राइवर किसी स्टेशन की ओर नहीं जा रहा।"
            )
        st = self.station(station) if station else d.heading
        d.told += 1
        if d.wait_until and st is not d.heading:
            return False  # he has no range left and cannot follow
        if random.Random(f"{self.seed}/tell/{driver}/{d.told}").random() >= obeys:
            return False
        self._forget(d)
        d.heading = st
        if kind == "hold":
            st.promised[d.id] = len(d.batteries)
        return True

    # --- what leaves the world --------------------------------------------------------------------------------------

    def _report(self) -> None:
        now, radio, room = self.now, self.radio, self.room_temp()
        for b in self.batteries:
            if b.next > now:
                continue
            due = b.next
            b.next += 30
            # Always the same number of draws, so that one silent battery does not shift the others.
            lost, late = radio.random() < LOST, radio.random() * 10
            noise = 0.049 * (radio.random() + radio.random() - 1)  # spread of 2 percent
            amps = b.amps if b.station else -11.0
            b.temp += (room + 0.3 * abs(amps) - b.temp) * 0.03
            if lost or b.out or b.silent_until > due:
                continue
            report = Report(
                b.id,
                b.station.id if b.station else None,
                due,
                round(b.soc, 3),
                round((amps + 1) * (1 + noise) - 1, 2),
                round(45 + 8 * b.soc + 0.04 * amps, 2),
                round(b.temp, 1),
            )
            self._air.append((due + late, report))

    def reports(self) -> list[Report]:
        """Battery reports that arrived since the last call, in the order of their arrival."""
        here = sorted((x for x in self._air if x[0] <= self.now), key=lambda x: x[0])
        self._air = [x for x in self._air if x[0] > self.now]
        return [report for _, report in here]

    def drivers(self) -> list[dict]:
        """Drivers on their way to a station, as their app knows them. A stranded driver stays in the list."""
        rows = []
        for d in self.fleet:
            if d.heading:
                km = math.hypot(d.heading.x - d.x, d.heading.y - d.y)
                lat, lon = self.lat_lon(d.x, d.y)
                rows.append(
                    {
                        "driver": d.id,
                        "ts": self.now,
                        "lat": round(lat, 5),
                        "lon": round(lon, 5),
                        "heading": d.heading.id,
                        "range_km": round(d.range_km, 1),
                        "eta_min": round(km / HURRY * 60, 1),
                        "needs": len(d.batteries),
                    }
                )
        return rows

    def lat_lon(self, x: float, y: float) -> tuple[float, float]:
        return self.origin[0] + y / self._km[0], self.origin[1] + x / self._km[1]

    # --- people -----------------------------------------------------------------------------------------------------

    def station(self, id: str) -> Station:
        if id not in self.stations:
            raise Refusal("no_such_station", f"There is no station {id}.", "ऐसा कोई स्टेशन नहीं है।")
        return self.stations[id]

    def _socket(self, st: Station, n) -> Socket:
        socket = st.sockets.get(_number(n))
        if socket is None:
            raise Refusal("no_such_socket", f"There is no socket {n} here.", "यहाँ ऐसा कोई सॉकेट नहीं है।")
        return socket

    def _battery(self, st: Station, id) -> Battery:
        if not isinstance(id, str) or id not in st.batteries:
            raise Refusal("no_such_battery", f"Battery {id} is not in this shop.", "यह बैटरी इस दुकान में नहीं है।")
        return st.batteries[id]

    def _breaker(self, st: Station, which) -> Breaker:
        """The lever with this label. A label can be wrong."""
        if which == "main":
            return st.main
        row = st.labels.get(_number(which))
        if row is None:
            raise Refusal("no_such_lever", f"There is no lever {which} here.", "यहाँ ऐसा कोई लीवर नहीं है।")
        return row.breaker

    def hands(self, station: str, act: str, args: dict) -> None:
        """What a person does in the shop. Raises Refusal when it cannot be done in this state."""
        st = self.station(station)
        if act not in HANDS:
            raise Refusal("no_such_act", f"Nobody can do {act!r} here.", "यह काम यहाँ नहीं हो सकता।")
        try:
            inspect.signature(HANDS[act]).bind(self, st, **args)
        except TypeError:
            raise _bad_args(act) from None
        HANDS[act](self, st, **args)
        self.flow(st, 0.0)

    def _unplug(self, st: Station, socket) -> None:
        s = self._socket(st, socket)
        if s.battery is None:
            raise Refusal("socket_empty", f"Socket {s.n} is empty.", f"सॉकेट {s.n} खाली है।")
        if not s.plug_in:
            raise Refusal("already_out", f"The plug at {s.n} is already out.", f"सॉकेट {s.n} का प्लग पहले से बाहर है।")
        s.plug_in = False

    def _plug(self, st: Station, socket) -> None:
        s = self._socket(st, socket)
        if s.battery is None:
            raise Refusal("socket_empty", f"Socket {s.n} is empty.", f"सॉकेट {s.n} खाली है।")
        if s.plug_in and not s.loose:
            raise Refusal("already_in", f"The plug at {s.n} is already firmly in.", f"सॉकेट {s.n} का प्लग पहले से कसा है।")
        s.plug_in = True
        st.push(s, self.now)

    def _move(self, st: Station, battery, socket) -> None:
        b = self._battery(st, battery)
        old, target = b.socket, None if socket == "shelf" else self._socket(st, socket)
        if old is target and not b.out:
            raise Refusal("already_there", f"{b.id} is already there.", f"{b.id} पहले से वहीं है।")
        other = target.battery if target else None
        self._take_off(b)
        b.out = False
        if other:  # the two batteries change places
            self._take_off(other)
            if old:
                st.put_in(old, other, self.now)
        if target:
            st.put_in(target, b, self.now)
        self._call(st)

    def _lever(self, st: Station, which, up) -> None:
        breaker = self._breaker(st, which)
        if not isinstance(up, bool):
            raise _bad_args("lever")
        if breaker.up == up:
            where = "up" if up else "down"
            raise Refusal(
                f"already_{where}", f"This lever is already {where}.", f"यह लीवर पहले से {'ऊपर' if up else 'नीचे'} है।"
            )
        breaker.up, breaker.half, breaker.trip_at = up, False, None
        if up and breaker.worn:
            breaker.trip_at = self.now + breaker.worn.uniform(60, 600)

    def _charger_switch(self, st: Station, socket, on) -> None:
        s = self._socket(st, socket)
        if not isinstance(on, bool):
            raise _bad_args("charger_switch")
        if s.on == on:
            where = "on" if on else "off"
            raise Refusal(
                f"already_{where}",
                f"Charger {s.n} is already {where}.",
                f"चार्जर {s.n} पहले से {'चालू' if on else 'बंद'} है।",
            )
        s.on = on

    def _clear_air(self, st: Station, socket) -> None:
        self._socket(st, socket).blocked = False

    def _close_socket(self, st: Station, socket) -> None:
        s = self._socket(st, socket)
        s.closed = True
        if s.battery:
            self._take_off(s.battery)
            self._call(st)

    def _take_out(self, st: Station, battery) -> None:
        b = self._battery(st, battery)
        if b.out:
            raise Refusal("already_out", f"{b.id} is already out of use.", f"{b.id} पहले से अलग रखी है।")
        self._take_off(b)
        b.out = True
        self._call(st)

    def look(self, station: str, what: str, args: tuple = ()) -> bool:
        """What an honest eye sees. `what` is a looking step of the catalogue, or CHARGES (does this socket charge?).

        LOOK_LIGHTS: the lights work. LOOK_BREAKER: the lever is down. LOOK_LAMP: the lamp is on.
        SMELL_HEAT: there is danger. WHERE has its own answer, see where().
        """
        st = self.station(station)
        place = args[0] if args else None
        if what == "LOOK_LIGHTS":
            return st.lights
        if what == "LOOK_BREAKER":
            breaker = self._breaker(st, place)
            return not breaker.up and not breaker.half
        if what == "LOOK_LAMP":
            s = self._socket(st, place)
            return s.live and not s.lamp_dead
        if what == "SMELL_HEAT":
            return any(s.smell for s in st.sockets.values())
        if what == "CHARGES":
            b = self._socket(st, place).battery
            return b is not None and b.soc < FULL and b.amps >= 0.6 * _wants(b.soc)
        raise Refusal("cannot_see", f"Nobody can see {what!r}.", "यह देखा नहीं जा सकता।")

    def where(self, station: str, battery: str) -> int | None:
        """The socket of this battery, None on the shelf."""
        b = self._battery(self.station(station), battery)
        return b.socket.n if b.socket else None

    # --- truth ------------------------------------------------------------------------------------------------------

    def sabotage(self, station: str, fault: str) -> set[str]:
        """Hide a fault: "PLUG_LOOSE:4", "PLUG_LOOSE" (the world picks where it shows) or two joined with "+".

        Returns the names it hid, with their places. "NONE" repairs everything, the area's power included."""
        from world.faults import hide

        return hide(self, self.station(station), fault)

    def repair(self, station: str, socket: int | None = None) -> set[str]:
        """What a technician's visit repairs: the whole shop or one socket. Not the power of the area."""
        from world.faults import mend

        st = self.station(station)
        return mend(self, st, None if socket is None else self._socket(st, socket))

    def truth(self, station: str) -> set[str]:
        """Everything that is wrong at this shop now, also what does not show yet. Names as in the contracts."""
        from world.faults import present

        return present(self, self.station(station))


HANDS = {
    "unplug": World._unplug,
    "plug": World._plug,
    "move_battery": World._move,
    "lever": World._lever,
    "charger_switch": World._charger_switch,
    "clear_air": World._clear_air,
    "close_socket": World._close_socket,
    "take_out": World._take_out,
}


def _bad_args(act: str) -> Refusal:
    return Refusal("bad_args", f"Wrong details for {act!r}.", "जानकारी अधूरी या गलत है।")


def _number(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _wants(soc: float) -> float:
    """Current that a battery below FULL takes when nothing holds it back."""
    return RATE if soc <= TAPER else RATE - SLOPE * (soc - TAPER)


def _charged_for(share: float) -> float:
    """Charge of a battery after this share of a full charging time, so that a new world starts in balance."""
    if share < 0.64:
        return 0.12 + 0.68 * share / 0.64
    return TAPER + RATE / SLOPE * (1 - 10 ** -((share - 0.64) / 0.36 * 0.97))
