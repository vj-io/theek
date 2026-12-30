"""Rooms, signed tokens, limits and expiry. Wall-clock time is used here and nowhere in the case logic."""

import asyncio
import base64
import hashlib
import hmac
import json
import secrets
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field

from theek.engine import Engine
from theek.store import Store
from theek.texts import Refused
from theek.types import Station
from theek.views import view

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
ROLES = ("control", "partner", "driver", "technician", "dock", "ingest")
MAX_ROOMS = 50
ROOMS_PER_HOUR = 60  # per address: several people may share one. MAX_ROOMS is what protects the memory
CALLS_PER_SECOND = 30  # per token
SAID_PER_SECOND = 5  # free sentences, the same: reading one costs more than a tap
ONLY_REPORT = ("ingest", "dock")  # programs that nobody may be looking at: they do not keep a room alive
UNUSED_S = 2 * 3600
TOKEN_S = 24 * 3600

# Invented stations on an invented grid. Each feeder supplies three of them.
NAMES = "Neem Peepal Amaltas Gulmohar Jamun Kadamb Palash Sheesham Mahua Chandan Ashok Bargad".split()


@dataclass
class Room:
    code: str
    kind: str
    speed: float
    engine: Engine
    used: float  # when a person last called or watched; reports do not count, or a forgotten room would live for ever
    calls: dict[str, tuple[int, int]] = field(default_factory=dict)  # role, or "say": (second, calls in it)
    streams: int = 0
    ears: defaultdict[str, deque[asyncio.Task[None]]] = field(default_factory=lambda: defaultdict(deque))
    task: asyncio.Task[None] | None = None
    seen: dict[tuple[str, str | None], tuple[int, str]] = field(default_factory=dict)  # view: (v, its JSON)

    def count(self, what: str, limit: int = CALLS_PER_SECOND) -> None:
        now = int(time.time())
        second, calls = self.calls.get(what, (0, 0))
        calls = calls + 1 if second == now else 1
        self.calls[what] = (now, calls)
        if calls > limit:
            raise Refused(429, "too_fast")

    def state(self, role: str, name: str | None) -> str:
        """The state for this role as JSON, made once per version however many people watch."""
        v, text = self.seen.get((role, name), (-1, ""))
        if v != self.engine.v:
            text = json.dumps(view(self.engine, self.code, self.speed, role, name), ensure_ascii=False)
            self.seen[role, name] = (self.engine.v, text)
        return text


def layout(kind: str) -> list[Station]:
    if kind == "table":
        return [Station("T1", "Table", 28.60, 77.20, 4, ((1, 2, 3, 4),), None)]
    rows = ((1, 2, 3, 4), (5, 6, 7, 8), (9, 10, 11, 12))
    return [
        Station(f"S{i + 1:02}", name, 28.56 + 0.025 * (i // 4) + 0.006 * (i % 3), 77.14 + 0.03 * (i % 4), 12, rows,
                f"F{i // 3 + 1}")
        for i, name in enumerate(NAMES)
    ]


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


class Rooms:
    def __init__(self, store: Store):
        self.store = store
        self.key = secrets.token_bytes(32)  # new at every start: a restart ends all rooms, so old tokens end too
        self.rooms: dict[str, Room] = {}
        self.made: dict[str, deque[float]] = {}  # address: times of its new rooms

    def create(self, kind: str, speed: float, address: str = "", stations: list[Station] | None = None) -> Room:
        now = time.time()
        self.sweep(now)
        if address:
            made = self.made.setdefault(address, deque())
            if len(made) >= ROOMS_PER_HOUR:
                raise Refused(429, "too_many_rooms")
            made.append(now)
        if len(self.rooms) >= MAX_ROOMS:
            raise Refused(429, "rooms_full")
        code = ""
        while not code or code in self.rooms:
            code = "".join(secrets.choice(ALPHABET) for _ in range(6))
        self.store.room(code, kind, speed, now)
        room = Room(code, kind, speed, Engine(code, stations or layout(kind), self.store), now)
        self.rooms[code] = room
        return room

    def sweep(self, now: float) -> None:
        for code in [c for c, r in self.rooms.items() if now - r.used > UNUSED_S]:
            room = self.rooms.pop(code)
            if room.task:
                room.task.cancel()
        for address, made in list(self.made.items()):
            while made and now - made[0] > 3600:
                made.popleft()
            if not made:
                del self.made[address]

    def expires(self, room: Room) -> float:
        return room.used + UNUSED_S

    def token(self, code: str, role: str, expires: float | None = None) -> str:
        body = _b64(json.dumps([code, role, int(expires or time.time() + TOKEN_S)]).encode())
        return f"{body}.{self._sign(body)}"

    def _sign(self, body: str) -> str:
        return _b64(hmac.digest(self.key, body.encode(), hashlib.sha256))

    def check(self, token: str, roles: tuple[str, ...], code: str | None = None) -> tuple[Room, str]:
        """The room and role of a token: 401 if it is not ours or too old, 403 for another room or role.

        The caller counts the call. A danger is never counted: it must not be refused because others press too.
        """
        body, _, sign = token.partition(".")
        if not hmac.compare_digest(sign.encode(), self._sign(body).encode()):
            raise Refused(401, "bad_token")
        room_code, role, expires = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        now = time.time()
        if now >= expires:
            raise Refused(401, "bad_token")
        if role not in roles or code not in (None, room_code):
            raise Refused(403, "not_yours")
        self.sweep(now)
        room = self.rooms.get(room_code)
        if room is None:
            raise Refused(404, "no_room")
        if role not in ONLY_REPORT:
            room.used = now
        return room, role
