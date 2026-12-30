"""The real service on a free port, in a thread of the test process."""

import json
import threading
import time
from contextlib import contextmanager
from datetime import UTC, datetime

import httpx
import uvicorn
from feeder import T0, honest

from theek.api import create_app


@contextmanager
def running(**kw):
    box = {}

    def serve():  # the app is made in the thread that runs it, as in cli.py
        box["app"] = create_app(db=":memory:", **kw)
        box["server"] = uvicorn.Server(uvicorn.Config(box["app"], port=0, log_level="error", timeout_graceful_shutdown=1))
        box["server"].run()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        until(lambda: "server" in box and box["server"].started)
        port = box["server"].servers[0].sockets[0].getsockname()[1]
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=10) as http:
            yield http, box["app"]
    finally:  # no thread may live longer than the test
        if "server" in box:
            box["server"].should_exit = True
        thread.join(10)


def until(true, seconds=10.0):
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end, "waited too long"
        time.sleep(0.02)


class Table:
    """A table room and its four batteries, over HTTP only."""

    def __init__(self, http, app, kind="table"):
        self.http = http
        made = http.post("/api/rooms", json={"kind": kind, "speed": 1})
        assert made.status_code == 200, made.text
        self.made = made.json()
        self.code, self.tokens = self.made["code"], self.made["tokens"]
        self.room = app.state.rooms.rooms[self.code]  # only to look, never to change
        self.engine = self.room.engine
        self.station = self.made["layout"]["stations"][0]["id"]
        self.t, self.dead = T0, set()

    def post(self, role, path, body=None, **kw):
        head = {"Authorization": f"Bearer {self.tokens[role]}"}
        return self.http.post(path, json=body, headers=head, **kw)

    def person(self, role, path, body=None):
        return self.post(role, f"/api/rooms/{self.code}/{path}", body)

    def feed(self, rounds=1):
        for _ in range(rounds):
            self.t += 30
            ts = datetime.fromtimestamp(self.t, UTC).isoformat()
            reports = [
                {"battery": f"B-{n:04}", "station": self.station, "ts": ts, "current_a": 0 if n in self.dead else 10,
                 "voltage_v": 52, "soc": 0.4, "temp_c": 30, "source": "sim", "mains": None} for n in (1, 2, 3, 4)
            ]
            answer = self.post("ingest", "/ingest", {"reports": reports, "drivers": []})
            assert answer.json() == {"accepted": 4, "dropped": 0}, answer.text
            v = self.engine.v
            until(lambda v=v: self.engine.v > v)

    def broken(self):
        self.feed(3)
        self.dead = {2}
        self.feed(3)
        until(lambda: self.case is not None)
        return self

    def answer_until(self, wanted):
        """He answers every question as it is, until the open step is one that is wanted."""
        while not wanted(self.case.step.step.action):
            open_ = self.case.step
            claim = honest(open_.step)
            tap = str(claim.socket) if claim.kind == "where" else claim.value
            assert self.person("partner", f"partner/{self.station}/answer", {"step": open_.id, "tap": tap}).status_code == 200
            self.feed(1)
            until(lambda old=open_: self.case.step not in (None, old))
        return self.case.step

    @property
    def case(self):
        return self.engine.sites[self.station].case

    def live(self, role, **params):
        """The first whole state of a new connection."""
        with self.stream(role, **params) as r:
            assert r.status_code == 200, r.read()
            return next(states(r))

    def stream(self, role, **params):
        head = {"Authorization": f"Bearer {self.tokens[role]}"}
        return self.http.stream("GET", f"/api/rooms/{self.code}/live", params=params, headers=head)


def states(response):
    for text in response.iter_lines():
        if text.startswith("data: "):
            yield json.loads(text[6:])
