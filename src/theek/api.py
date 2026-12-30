"""The HTTP side. A handler checks, then calls the engine once without `await`: that keeps it the only writer."""

import asyncio
import gc
import io
import json
import logging
import os
import re
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from dataclasses import asdict
from functools import cache
from pathlib import Path
from typing import Any, Literal

import numpy as np
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as HttpError

from theek import views
from theek.engine import Engine
from theek.ingest import ingest
from theek.listener import available, listen
from theek.rooms import ONLY_REPORT, ROLES, SAID_PER_SECOND, Room, Rooms
from theek.store import Store
from theek.texts import ERRORS, Refused, reply
from theek.types import Claim, Step
from theek.words import from_tap, understand

MAX_BODY = 1_000_000
MAX_STREAMS = 200  # per room
MAX_AUDIO_S = 10.5
RECORDINGS = "matroska,webm,mov,mp4,ogg,wav"  # a playlist could make this server open what it names
EARS = 4  # sentences of one station that wait for a language model
HERE = Path(__file__).resolve().parent
RESULTS = HERE.parents[1] / "results"
log = logging.getLogger(__name__)
CODES = {401: "bad_token", 403: "not_yours", 404: "not_found", 409: "not_now", 413: "too_large", 429: "too_fast"}


class RoomIn(BaseModel):
    kind: Literal["city", "table"]
    speed: float = Field(1, ge=1, le=60)


class AnswerIn(BaseModel):
    step: str | None = Field(None, max_length=64)  # none is open: he can still press danger or "it is fixed"
    tap: str = Field(max_length=32, pattern=r"^[ -~]*$")  # "²" is a digit for Python, but no number


class SayIn(BaseModel):
    text: str = Field(min_length=1, max_length=300)
    lang: Literal["hi", "en"] = "hi"
    step: str | None = Field(None, max_length=64)  # the step he saw when he began to speak


class TechnicianIn(BaseModel):
    event: Literal["arrived", "done", "cannot"]


class ControlIn(BaseModel):
    event: Literal["take_over", "hand_back", "lift_hazard", "retire_socket"]
    socket: int | None = Field(None, ge=1, le=100)


class Guard:
    """Known host names, body limit and security headers, for every answer including errors and static files.

    A page elsewhere could give its own name the address of this computer and then read our answers as its own.
    """

    def __init__(self, app: Any, headers: list[tuple[bytes, bytes]]):
        self.app, self.headers = app, headers
        self.hosts = {"localhost", "127.0.0.1", "[::1]", *os.environ.get("THEEK_HOST", "").lower().split(",")} - {""}

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        size = 0

        async def limited() -> Any:
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > MAX_BODY:
                raise HTTPException(413)
            return message

        async def guarded(message: Any) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = [*message["headers"], *self.headers]
            await send(message)

        host = dict(scope["headers"]).get(b"host", b"").decode("latin-1").lower()
        known = re.sub(r":\d+$", "", host) in self.hosts
        await (self.app if known else error(400, "bad_host"))(scope, limited, guarded)


def _security(also: str | None) -> list[tuple[bytes, bytes]]:
    """The pages may talk to this server and to the one other address they are given, to nobody else."""
    policy = (
        f"default-src 'self'; connect-src 'self' {also or ''}; img-src 'self' data:; "
        "media-src 'self' blob:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    )
    return [
        (b"content-security-policy", policy.encode()), (b"x-content-type-options", b"nosniff"),
        (b"referrer-policy", b"no-referrer"),
    ]


def error(status: int, code: str) -> JSONResponse:
    en, hi = ERRORS[code]
    return JSONResponse({"error": {"code": code, "message_en": en, "message_hi": hi}}, status)


def tapped(step: Step | None, tap: str) -> Claim:
    if tap == "shelf" and step and step.action == "WHERE":
        return Claim("where")
    return from_tap(tap, step)


async def listen_again(
    engine: Engine, station: str, step_id: str | None, body: SayIn, step: Step | None, rules: list[Claim],
    before: asyncio.Task[None] | None,
) -> None:
    """The second pair of ears. It may only add, and what it adds counts as heard, like every spoken word."""
    if before:  # one call at a time for a station, in the order in which he spoke
        await asyncio.wait([before])
    claims = await asyncio.to_thread(listen, body.text, body.lang, step, rules)
    if claims != rules:
        with suppress(Refused):  # the step is over: then only a danger still counts
            engine.claims(station, claims, step_id, body.text)


def replied(key: str) -> dict[str, str]:
    said = reply(key)
    return {"reply_hi": said.hi, "reply_en": said.en}


def create_app(db: str | Path = "theek.db", world: str | None = None) -> FastAPI:
    """`world` is only handed on to the pages by /api/health. Nothing here may use it."""
    gc.set_threshold(700, 10, 1000)  # with 300,000 batteries a full collection takes half a second
    store = Store(db)
    rooms = Rooms(store)

    @asynccontextmanager
    async def life(_: FastAPI) -> AsyncIterator[None]:
        yield
        for room in rooms.rooms.values():
            for task in [room.task, *(ear for ears in room.ears.values() for ear in ears)]:
                if task:
                    task.cancel()
        store.close()

    app = FastAPI(lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(Guard, headers=_security(world))
    app.state.rooms = rooms

    @app.exception_handler(Refused)
    async def refused(_: Request, e: Refused) -> JSONResponse:
        return error(e.status, e.code)

    @app.exception_handler(HttpError)
    async def http_error(_: Request, e: HttpError) -> JSONResponse:
        return error(e.status_code, CODES.get(e.status_code, "bad_request"))

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, e: RequestValidationError) -> JSONResponse:
        return error(400, "bad_request")

    @app.exception_handler(Exception)
    async def failed(_: Request, e: Exception) -> JSONResponse:
        return error(500, "failed")

    def who(
        request: Request, roles: tuple[str, ...], code: str | None = None, count: bool = True
    ) -> tuple[Room, str]:
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        room, role = rooms.check(token if scheme.lower() == "bearer" else "", roles, code)
        if count:
            room.count(role)
        return room, role

    @app.post("/api/rooms")
    async def make_room(body: RoomIn, request: Request) -> dict[str, Any]:
        room = rooms.create(body.kind, body.speed, request.client.host if request.client else "unknown")
        room.task = asyncio.create_task(room.engine.run())
        stations = [asdict(s.station) for s in room.engine.sites.values()]
        return {
            "code": room.code, "kind": room.kind, "speed": room.speed, "expires": views.iso(rooms.expires(room)),
            "tokens": {role: rooms.token(room.code, role) for role in ROLES}, "layout": {"stations": stations},
        }

    @app.post("/ingest")
    async def reports(request: Request) -> dict[str, int]:
        room, role = who(request, ("ingest", "dock"))
        return ingest(room.engine, await request.body(), dock=role == "dock")

    @app.get("/api/rooms/{code}/live")
    async def live(code: str, request: Request, station: str | None = None, driver: str | None = None) -> Any:
        room, role = who(request, ROLES, code)
        name = station if role == "partner" else driver if role == "driver" else None
        if role == "partner" and name is None and len(room.engine.sites) > 1:
            raise Refused(400, "bad_request")
        if room.streams >= MAX_STREAMS:
            raise Refused(429, "too_fast")
        room.state(role, name)  # an unknown station or driver is an error now, not a broken stream

        async def stream() -> AsyncIterator[str]:
            room.streams += 1
            try:
                sent, at = -1, time.monotonic()
                while rooms.rooms.get(code) is room:
                    if role not in ONLY_REPORT:
                        room.used = time.time()
                    if room.engine.v != sent:
                        try:
                            text = room.state(role, name)
                        except Refused:  # this driver is not on the road any more
                            return
                        sent, at = room.engine.v, time.monotonic()
                        yield f"data: {text}\n\n"
                    elif time.monotonic() - at > 10:
                        at = time.monotonic()
                        yield ": still here\n\n"
                    await asyncio.sleep(0.25)
            finally:
                room.streams -= 1

        return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})

    @app.post("/api/rooms/{code}/partner/{station}/answer")
    async def answer(code: str, station: str, body: AnswerIn, request: Request) -> dict[str, str]:
        room, role = who(request, ("partner",), code, count=False)
        engine = room.engine
        case = engine.site(station).case
        out = case.shown if case and case.shown and case.shown.id == body.step else None
        claim = tapped(out.step if out else None, body.tap)
        if claim.kind != "hazard":
            room.count(role)
        return replied(engine.claims(station, [claim], body.step))

    @app.post("/api/rooms/{code}/partner/{station}/say")
    async def say(code: str, station: str, body: SayIn, request: Request) -> dict[str, Any]:
        room, _ = who(request, ("partner",), code, count=False)
        room.count("say", SAID_PER_SECOND)
        engine = room.engine
        case = engine.site(station).case
        out = case.shown if case else None
        if body.step and (out is None or out.id != body.step):
            out = None
        step, step_id = out.step if out else None, body.step or (out.id if out else None)
        claims = understand(body.text, body.lang, step)
        if available():  # the rules answer now, the model later and about the same step
            ears = room.ears[station]
            if len(ears) < EARS:
                before = ears[-1] if ears else None
                ear = asyncio.create_task(listen_again(engine, station, step_id, body, step, claims, before))
                ears.append(ear)
                ear.add_done_callback(ears.remove)
            else:
                log.warning("too many sentences at once: the rules stand alone for one")
        key = engine.claims(station, claims, step_id, body.text)
        return {"understood": [asdict(c) for c in claims], **replied(key)}

    @app.post("/api/rooms/{code}/partner/{station}/danger")
    async def danger(code: str, station: str, request: Request) -> dict[str, str]:
        """The danger button: pressed, not heard, so there is nothing to ask back, and never too often."""
        room, _ = who(request, ("partner",), code, count=False)
        return replied(room.engine.claims(station, [Claim("hazard")]))

    @app.post("/api/rooms/{code}/partner/{station}/report")
    async def report(code: str, station: str, request: Request) -> dict[str, str]:
        who(request, ("partner",), code)[0].engine.report(station)
        return replied("checking")

    @app.post("/api/rooms/{code}/technician/{case}")
    async def technician(code: str, case: str, body: TechnicianIn, request: Request) -> dict[str, bool]:
        who(request, ("technician",), code)[0].engine.technician(case, body.event)
        return {"ok": True}

    @app.post("/api/rooms/{code}/control/{case}")
    async def control(code: str, case: str, body: ControlIn, request: Request) -> dict[str, bool]:
        who(request, ("control",), code)[0].engine.control(case, body.event, body.socket)
        return {"ok": True}

    @app.post("/api/hear")
    async def hear(request: Request, lang: Literal["hi", "en"] = "hi") -> dict[str, str]:
        who(request, ("partner",))
        audio = await request.body()
        async with listening:
            return await asyncio.to_thread(recognise, audio, lang)

    listening = asyncio.Semaphore(1)

    @app.get("/api/results")
    async def results() -> dict[str, Any]:
        return {f.name: json.loads(f.read_text("utf-8")) for f in sorted(RESULTS.glob("*.json"))}

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {"ok": True, "world": world}

    if (HERE / "static").is_dir():
        app.mount("/", StaticFiles(directory=HERE / "static", html=True))
    return app


@cache
def _recogniser() -> Any:
    """The model is only loaded from this computer, never fetched."""
    try:
        from faster_whisper import WhisperModel

        return WhisperModel("small", device="cpu", compute_type="int8", local_files_only=True)
    except (ImportError, OSError, ValueError, RuntimeError):
        return None


def recognise(audio: bytes, lang: str) -> dict[str, str]:
    """The language comes from the page: left to itself the model writes Hindi in Urdu script."""
    model = _recogniser()
    if model is None:
        raise Refused(501, "no_voice")
    parts, _ = model.transcribe(_samples(audio), language=lang)
    return {"text": " ".join(p.text.strip() for p in parts), "lang": lang}


def _samples(audio: bytes) -> Any:
    """16,000 values a second, as the model wants them. faster-whisper's own reader fails with PyAV 19."""
    import av

    rate, found, length = 16_000, [], 0
    to = av.AudioResampler(format="flt", layout="mono", rate=rate)
    try:
        with av.open(io.BytesIO(audio), options={"format_whitelist": RECORDINGS}) as recording:
            for frame in recording.decode(recording.streams.audio[0]):
                length += frame.samples / frame.sample_rate
                if length > MAX_AUDIO_S:
                    raise Refused(413, "too_large")
                found += [part.to_ndarray()[0] for part in to.resample(frame)]
    except (av.FFmpegError, IndexError) as e:  # not a recording, or one without sound
        raise Refused(400, "bad_request") from e
    if not found:
        raise Refused(400, "bad_request")
    return np.concatenate(found)
