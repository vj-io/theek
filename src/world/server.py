"""The world as a program: rooms, hands, faults, a robot, a stream of the truth, and a post of battery reports.

It posts to one address only, THEEK_INGEST_URL from its own environment, and never tells that address the truth.
Section 8 of docs/CONTRACTS.md. Two calls go beyond it: `robot` also takes a step, and `tell` carries a driver message.
"""

import asyncio
import hmac
import json
import logging
import os
import re
import time
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Annotated, Literal

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from theek.types import Step
from world.core import Refusal, Station, World
from world.faults import FAULTS
from world.robot import Robot

log = logging.getLogger("world")

MAX_ROOMS = 50
BEAT = 0.25  # seconds between two looks at a room, so at most four messages a second
PAUSE_AFTER = 600  # seconds without a viewer
DROP_AFTER = 7200
MAX_ENTRIES = 2000  # of one post
MAX_WAITING = 20_000  # reports kept while the product is away; older ones are lost like a lost radio message
MAX_BODY = 200_000
STATUS = {"no_such_room": 404, "no_such_station": 404, "too_many_rooms": 429, "bad_args": 400, "no_such_act": 400}
STATUS |= {"no_such_fault": 400, "not_for_partner": 400}  # every other refusal is 409: not possible in this state

Id = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,24}$")]


class Strict(BaseModel):
    """Unknown fields are refused, so nobody can slip in an address to post to."""

    model_config = ConfigDict(extra="forbid")


class Shop(Strict):
    id: Id
    name: str = Field(max_length=80)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    sockets: int = Field(ge=1, le=100)
    rows: list[list[int]]
    feeder: Id | None = None

    @model_validator(mode="after")
    def rows_hold_every_socket(self):
        if not all(self.rows) or sorted(n for row in self.rows for n in row) != list(range(1, self.sockets + 1)):
            raise ValueError("rows must name every socket once")
        return self


class Layout(Strict):
    stations: list[Shop] = Field(min_length=1, max_length=24)

    @model_validator(mode="after")
    def ids_differ(self):
        if len({shop.id for shop in self.stations}) != len(self.stations):
            raise ValueError("station ids must differ")
        return self


class NewRoom(Strict):
    code: str = Field(pattern=r"^[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{6}$")
    ingest_token: str = Field(pattern=r"^[A-Za-z0-9._~+/=-]{1,2000}$")
    seed: int = 1
    speed: float = Field(1, ge=1, le=60)
    full: bool = False  # every socket of the first shop holds a battery that wants charge
    layout: Layout


class Hands(Strict):
    station: Id
    act: str
    args: dict = {}


class Sabotage(Strict):
    station: Id
    fault: str = Field(max_length=100)


class Repair(Strict):
    station: Id
    socket: int | None = None


class Clock(Strict):
    speed: float | None = Field(None, ge=1, le=60)
    paused: bool | None = None


class AskedStep(BaseModel):  # the whole step of section 6 may be sent; only these two fields matter
    action: str
    args: list[str | int] = []


class RobotSet(Strict):
    on: bool = True
    wrong_word: float = Field(0, ge=0, le=1)
    obeys: float = Field(1, ge=0, le=1)
    station: Id | None = None
    step: AskedStep | None = None


class Tell(Strict):
    driver: Id
    kind: Literal["keep", "hold", "redirect"]
    station: Id | None = None


class Room:
    def __init__(self, body: NewRoom):
        self.code, self.token, self.speed = body.code, body.ingest_token, body.speed
        self.world = World(body.layout.model_dump(), body.seed, start=time.time(), full=body.full)
        self.paused = False
        self.viewers = 0
        self.last_viewer = self.last_beat = time.monotonic()
        self.robot = RobotSet(on=False)
        self.robots: dict[str, Robot] = {}
        self.said: list[dict] = []
        self.waiting: list[dict] = []  # reports not yet posted
        self.next_post = 0.0
        self.posting: asyncio.Task | None = None
        self.ingest = "waiting"
        self.stations: dict[str, dict] = {}
        self.drivers: dict[str, dict] = {}
        self.look()

    @property
    def asleep(self) -> bool:
        return not self.viewers and time.monotonic() - self.last_viewer > PAUSE_AFTER

    def beat(self) -> None:
        """Let time pass as long as it did on the wall, times the speed of the room."""
        now = time.monotonic()
        passed, self.last_beat = min(2.0, now - self.last_beat), now
        if self.viewers:
            self.last_viewer = now
        if not self.paused and not self.asleep:
            self.world.step(passed * self.speed)
            self.waiting += [asdict(r) | {"ts": iso(r.ts)} for r in self.world.reports()]
            del self.waiting[:-MAX_WAITING]
        for robot in self.robots.values():
            for said in robot.said():
                self.said.append(
                    {"n": len(self.said) + 1, "station": robot.station, "step": str(said.step), "ts": iso(said.ts)}
                    | {"claim": asdict(said.claim), "did": said.did}
                )
        if self.viewers:
            self.look()

    def look(self) -> None:
        self.stations = {st.id: station_truth(self.world, st) for st in self.world.stations.values()}
        self.drivers = driver_truth(self.world)


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, UTC).isoformat(timespec="milliseconds")


def station_truth(world: World, st: Station) -> dict:
    """One shop for the stage page. Levers are listed by their labels, as a person in the shop finds them."""

    def lever(which) -> dict:
        breaker = st.main if which == "main" else st.labels[which].breaker
        return {"which": which, "up": breaker.up, "looks_down": world.look(st.id, "LOOK_BREAKER", (which,))}

    def charger(s) -> str:
        if not s.on:
            return "off"
        return "dead" if s.dead else "stuck" if s.stuck else "hot" if s.temp is not None else "ok"

    return {
        "id": st.id,
        "volts": round(st.volts),
        "lights": st.lights,
        "main": lever("main"),
        "rows": [lever(row.n) for row in st.rows],
        "sockets": [
            {
                "socket": s.n,
                "row": s.row.n,
                "battery": s.battery.id if s.battery else None,
                "plug": "out" if not s.plug_in else "loose" if s.loose else "in",
                "charger": charger(s),
                "air_blocked": s.blocked,
                "closed": s.closed,
                "lamp": world.look(st.id, "LOOK_LAMP", (s.n,)),
                "charges": world.look(st.id, "CHARGES", (s.n,)),
            }
            for s in st.sockets.values()
        ],
        "batteries": [
            {
                "id": b.id,
                "place": "out" if b.out else b.socket.n if b.socket else "shelf",
                "soc": round(b.soc, 2),
                "amps": round(b.amps),
                "locked": b.locked,
                "silent": b.silent_until > world.now,
            }
            for b in st.batteries.values()
        ],
        "faults": [
            {"id": code, "hidden": True} | FAULTS[code.partition(":")[0]]._asdict()
            for code in sorted(world.truth(st.id))
        ],
    }


def driver_truth(world: World) -> dict[str, dict]:
    rows = {}
    for d in world.fleet:
        lat, lon = world.lat_lon(d.x, d.y)
        rows[d.id] = {
            "id": d.id,
            "lat": round(lat, 4),
            "lon": round(lon, 4),
            "heading": d.heading.id if d.heading else None,
            "range_km": round(d.range_km),
            "needs": len(d.batteries),
            "stranded": d.stranded,
        }
    return rows


async def deliver(room: Room, client: httpx.AsyncClient, url: str) -> None:
    drivers = [d | {"ts": iso(d["ts"])} for d in room.world.drivers()][:MAX_ENTRIES]
    batch = room.waiting[: MAX_ENTRIES - len(drivers)]
    try:
        answer = await client.post(
            url, json={"reports": batch, "drivers": drivers}, headers={"Authorization": f"Bearer {room.token}"}
        )
    except httpx.HTTPError as error:
        status = type(error).__name__  # keep the batch and try again
    else:
        status = "ok" if answer.is_success else f"refused {answer.status_code}"
        if answer.is_success or (answer.status_code < 500 and answer.status_code != 429):
            sent = {id(r) for r in batch}  # the list may have been cut in the meantime
            room.waiting = [r for r in room.waiting if id(r) not in sent]
    if status != room.ingest:
        log.warning("room %s: ingest %s", room.code, status)
        room.ingest = status
    room.next_post = time.monotonic() + (0 if status == "ok" else 2)


def error(status: int, code: str, en: str, hi: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message_en": en, "message_hi": hi}}, status)


def create_app() -> FastAPI:
    url = os.environ.get("THEEK_INGEST_URL", "")
    if url and not url.startswith(("http://", "https://")):
        raise SystemExit("THEEK_INGEST_URL must start with http:// or https://")
    origins = os.environ.get("THEEK_ORIGIN", "http://localhost:8000,http://127.0.0.1:8000").split(",")
    hosts = {"localhost", "127.0.0.1", "[::1]", *os.environ.get("THEEK_HOST", "").lower().split(",")} - {""}
    rooms: dict[str, Room] = {}

    async def run() -> None:
        async with httpx.AsyncClient(timeout=5, follow_redirects=False, trust_env=False) as client:
            while True:
                for room in list(rooms.values()):
                    if not room.viewers and time.monotonic() - room.last_viewer > DROP_AFTER:
                        del rooms[room.code]
                        continue
                    try:
                        room.beat()
                    except Exception:  # one broken room must not stop the others
                        log.exception("room %s stopped", room.code)
                        del rooms[room.code]
                        continue
                    free = room.posting is None or room.posting.done()
                    if url and room.waiting and free and time.monotonic() >= room.next_post:
                        room.posting = asyncio.create_task(deliver(room, client, url))
                await asyncio.sleep(BEAT)

    @asynccontextmanager
    async def lifespan(_):
        if not url:
            log.warning("THEEK_INGEST_URL is not set: battery reports go nowhere")
        task = asyncio.create_task(run())
        yield
        task.cancel()

    app = FastAPI(title="The hidden world", lifespan=lifespan)
    app.state.rooms = rooms
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in origins] + ["http://localhost:5180"],
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @app.exception_handler(Refusal)
    async def refused(_, r: Refusal):
        status = STATUS.get(r.code, 409)
        return error(status, r.code, r.en, r.hi)

    @app.exception_handler(RequestValidationError)
    async def invalid(_, e: RequestValidationError):
        where = ".".join(str(x) for x in e.errors()[0]["loc"][1:])
        return error(400, "bad_request", f"{where}: {e.errors()[0]['msg']}", "अनुरोध में गलती है।")

    @app.middleware("http")
    async def known_hosts_and_small_bodies_only(request: Request, call_next):
        if re.sub(r":\d+$", "", request.headers.get("host", "").lower()) not in hosts:
            return error(400, "bad_host", "This server has another name.", "इस सर्वर का नाम दूसरा है।")
        size = request.headers.get("content-length")
        if request.method == "POST" and (size is None or "transfer-encoding" in request.headers):
            return error(411, "no_length", "Say first how long this is.", "पहले बताइए कि यह कितना लंबा है।")
        if request.method == "POST" and not (size.isdigit() and int(size) <= MAX_BODY):
            return error(413, "too_large", "This is too much at once.", "यह बहुत बड़ा है।")
        return await call_next(request)

    def room(code: str) -> Room:
        if code not in rooms:
            raise Refusal("no_such_room", "This room does not exist or has ended.", "यह कमरा नहीं है या खत्म हो गया।")
        return rooms[code]

    @app.get("/health")
    async def health():
        return {"ok": True, "rooms": len(rooms), "ingest": bool(url)}

    @app.get("/faults")
    async def faults():
        return [{"id": id} | fault._asdict() for id, fault in FAULTS.items()]

    @app.post("/rooms")
    async def new_room(body: NewRoom):
        old = rooms.get(body.code)
        if old and not hmac.compare_digest(old.token, body.ingest_token):
            raise Refusal("room_taken", "This room already exists.", "यह कमरा पहले से है।")
        if not old:
            if len(rooms) >= MAX_ROOMS:
                raise Refusal("too_many_rooms", "All rooms are in use.", "सारे कमरे भरे हैं।")
            rooms[body.code] = Room(body)
        return {"code": body.code, "ingest": bool(url)}

    @app.post("/rooms/{code}/hands")
    async def hands(code: str, body: Hands):
        room(code).world.hands(body.station, body.act, body.args)
        return {"ok": True}

    @app.post("/rooms/{code}/sabotage")
    async def sabotage(code: str, body: Sabotage):
        return {"faults": sorted(room(code).world.sabotage(body.station, body.fault))}

    @app.post("/rooms/{code}/repair")
    async def repair(code: str, body: Repair):
        return {"repaired": sorted(room(code).world.repair(body.station, body.socket))}

    @app.post("/rooms/{code}/clock")
    async def clock(code: str, body: Clock):
        r = room(code)
        r.speed = body.speed or r.speed
        r.paused = r.paused if body.paused is None else body.paused
        return {"speed": r.speed, "paused": r.paused}

    @app.post("/rooms/{code}/robot")
    async def robot(code: str, body: RobotSet):
        r = room(code)
        r.robot = body
        for one in r.robots.values():
            one.wrong_word = body.wrong_word
        if body.step:
            if not body.on or not body.station:
                raise Refusal("robot_off", "The robot is off or has no station.", "रोबोट बंद है या स्टेशन नहीं बताया।")
            r.world.station(body.station)
            one = r.robots.get(body.station) or Robot(r.world, body.station, body.wrong_word)
            r.robots[body.station] = one
            one.ask(Step(body.step.action, tuple(str(a) for a in body.step.args)))
        return {"on": body.on}

    @app.post("/rooms/{code}/tell")
    async def tell(code: str, body: Tell):
        r = room(code)
        return {"follows": r.world.tell(body.driver, body.kind, body.station, r.robot.obeys)}

    @app.get("/rooms/{code}/truth")
    async def truth(code: str):
        r = room(code)

        async def stream():
            r.viewers += 1
            stations, drivers, heard, v = {}, {}, len(r.said), 0
            r.look()
            try:
                while rooms.get(code) is r:
                    v += 1
                    message = {
                        "v": v,
                        "room": code,
                        "clock": iso(r.world.clock),
                        "speed": r.speed,
                        "paused": r.paused,
                        "ingest": r.ingest,
                        "score": r.world.score | {"km": round(r.world.score["km"], 1)},
                        # Only what changed since the last message; the first one has everything.
                        "stations": [x for id, x in r.stations.items() if stations.get(id) != x],
                        "drivers": [x for id, x in r.drivers.items() if drivers.get(id) != x],
                        "said": r.said[heard:],
                    }
                    stations, drivers, heard = r.stations, r.drivers, len(r.said)
                    yield f"data: {json.dumps(message, ensure_ascii=False)}\n\n"
                    await asyncio.sleep(BEAT)
            finally:
                r.viewers -= 1
                r.last_viewer = time.monotonic()

        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})

    return app
