"""The program over real sockets: the world on a free port, and a stand-in for the product on another."""

import json
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest
import uvicorn

from world import FAULTS, city, table
from world import server as program

TOKEN = "ingest.token-1"


class Product:
    """Takes posts as the product does and remembers them."""

    def __init__(self):
        self.posts, self.status = [], 200
        product = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                product.posts.append((self.path, dict(self.headers), body, product.status))
                self.send_response(product.status)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.http.server_port}/ingest"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def taken(self) -> list[dict]:
        return [r for _, _, body, status in self.posts if status == 200 for r in body["reports"]]


@contextmanager
def running():
    server = uvicorn.Server(uvicorn.Config(program.create_app(), port=0, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=10) as client:
        client.app = server.config.app
        yield client
    server.should_exit = True
    thread.join(10)


@pytest.fixture
def product():
    it = Product()
    yield it
    it.http.shutdown()


@pytest.fixture
def world(product, monkeypatch):
    monkeypatch.setenv("THEEK_INGEST_URL", product.url)
    monkeypatch.delenv("THEEK_ORIGIN", raising=False)
    with running() as client:
        yield client


def body(code="ABCDEF", layout=None, **more) -> dict:
    return {"code": code, "ingest_token": TOKEN, "seed": 7, "speed": 60, "layout": layout or city(2)} | more


def truth(world, code="ABCDEF", messages=1, until=None) -> list[dict]:
    got = []
    with world.stream("GET", f"/rooms/{code}/truth") as stream:
        assert stream.headers["content-type"].startswith("text/event-stream")
        for line in stream.iter_lines():
            if line.startswith("data: "):
                got.append(json.loads(line[6:]))
                if until(got[-1]) if until else len(got) >= messages:
                    return got
                assert len(got) < 80, "waited twenty seconds"
    raise AssertionError("the stream ended")


def test_reports_go_to_the_address_of_the_environment_in_the_shape_of_the_contract(world, product):
    assert world.post("/rooms", json=body()).json() == {"code": "ABCDEF", "ingest": True}
    world.post("/rooms/ABCDEF/sabotage", json={"station": "S01", "fault": "SEALED_METER"})
    time.sleep(2)
    assert len(product.posts) >= 3
    for path, headers, sent, _ in product.posts:
        assert path == "/ingest" and headers["Authorization"] == f"Bearer {TOKEN}"
        assert set(sent) == {"reports", "drivers"} and len(sent["reports"]) + len(sent["drivers"]) <= 2000
        assert not any(word in json.dumps(sent) for word in ("SEALED", "METER", "socket", "hidden", "fault"))
    r = product.taken()[0]
    assert set(r) == {"battery", "station", "ts", "current_a", "voltage_v", "soc", "temp_c", "source", "mains"}
    assert r["source"] == "sim" and r["mains"] is None
    assert abs(datetime.fromisoformat(r["ts"]).timestamp() - time.time()) < 400


def test_a_room_that_names_another_address_is_refused(world, product):
    shop = city(1)["stations"][0]
    for bad in (
        body(ingest_url="http://evil.example/x"),
        body(layout={"stations": [shop | {"url": "http://evil.example"}]}),
        body(ingest_token="x\r\nHost: evil.example"),
        body(code="abc"),
        body(speed=600),
        body(layout={"stations": [shop | {"rows": [[1, 2]]}]}),
        body(layout={"stations": [shop, shop]}),
    ):
        answer = world.post("/rooms", json=bad)
        assert answer.status_code == 400 and answer.json()["error"]["message_hi"], bad
    assert world.get("/health").json()["rooms"] == 0


def test_no_address_no_post(product, monkeypatch):
    monkeypatch.delenv("THEEK_INGEST_URL", raising=False)
    with running() as world:
        assert world.post("/rooms", json=body()).json()["ingest"] is False
        time.sleep(0.8)
    assert product.posts == []


def test_reports_wait_while_the_product_is_away(world, product):
    product.status = 503
    world.post("/rooms", json=body())
    time.sleep(1)
    product.status = 200
    time.sleep(3)
    first = min(datetime.fromisoformat(r["ts"]).timestamp() for *_, sent, _ in product.posts for r in sent["reports"])
    taken = product.taken()
    assert min(datetime.fromisoformat(r["ts"]).timestamp() for r in taken) == first
    assert len({(r["battery"], r["ts"]) for r in taken}) == len(taken)  # nothing twice


def test_truth_starts_whole_then_only_changes_at_most_four_a_second(world):
    world.post("/rooms", json=body(speed=1))
    started = time.monotonic()
    whole, *rest = truth(world, messages=9)
    assert time.monotonic() - started >= 8 * 0.25
    assert [m["v"] for m in [whole, *rest]] == list(range(1, 10))
    assert [s["id"] for s in whole["stations"]] == ["S01", "S02"] and len(whole["drivers"]) > 10
    st = whole["stations"][0]
    assert len(st["sockets"]) == 12 and len(st["rows"]) == 3 and st["lights"] is True and st["faults"] == []
    assert {"socket", "row", "battery", "plug", "charger", "lamp"} <= set(st["sockets"][0])
    size = [len(json.dumps(m)) for m in (whole, *rest)]
    assert sum(size[1:]) / 8 < size[0] / 4


def test_hands_sabotage_repair_and_clock(world):
    world.post("/rooms", json=body(speed=10))
    assert world.post("/rooms/ABCDEF/clock", json={"paused": True}).json() == {"speed": 10, "paused": True}
    before = truth(world, messages=2)
    assert before[0]["clock"] == before[1]["clock"]
    hidden = world.post("/rooms/ABCDEF/sabotage", json={"station": "S01", "fault": "ROW_TRIP:2"})
    assert hidden.json() == {"faults": ["ROW_TRIP:2"]}
    st = truth(world)[0]["stations"][0]
    assert st["faults"][0] | {"title_hi": ""} == {
        "id": "ROW_TRIP:2", "hidden": True, "scope": "row", "title_en": "Row breaker has tripped", "title_hi": "", "sealed": False
    }  # fmt: skip
    assert [s["lamp"] for s in st["sockets"]] == [True] * 4 + [False] * 4 + [True] * 4
    up = {"station": "S01", "act": "lever", "args": {"which": 2, "up": True}}
    assert world.post("/rooms/ABCDEF/hands", json=up).json() == {"ok": True}
    again = world.post("/rooms/ABCDEF/hands", json=up)
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_up"
    world.post("/rooms/ABCDEF/sabotage", json={"station": "S01", "fault": "CHARGER_DEAD:3"})
    fixed = world.post("/rooms/ABCDEF/repair", json={"station": "S01", "socket": 3})
    assert fixed.json() == {"repaired": ["CHARGER_DEAD:3"]}
    assert world.post("/rooms/ABCDEF/sabotage", json={"station": "S01", "fault": "FIRE"}).status_code == 400
    assert world.post("/rooms/ABCDEF/hands", json=up | {"station": "S77"}).status_code == 404
    assert world.post("/rooms/ZZZZZZ/hands", json=up).status_code == 404


def test_faults_are_listed(world):
    listed = world.get("/faults").json()
    assert {f["id"] for f in listed} == set(FAULTS)
    assert all(set(f) == {"id", "title_en", "title_hi", "scope", "sealed"} for f in listed)


def test_robot_takes_a_step_and_his_word_comes_with_the_truth(world):
    world.post("/rooms", json=body())
    step = {"id": 5, "action": "LOOK_LIGHTS", "args": [], "say_en": "Do the lights work?"}
    off = world.post("/rooms/ABCDEF/robot", json={"on": False, "station": "S01", "step": step})
    assert off.status_code == 409
    world.post("/rooms/ABCDEF/robot", json={"on": True, "wrong_word": 0, "obeys": 1, "station": "S01", "step": step})
    said = truth(world, until=lambda m: m["said"])[-1]["said"][0]
    assert said["station"] == "S01" and said["step"] == "LOOK_LIGHTS" and said["claim"]["value"] == "yes"


def test_a_driver_can_be_told(world):
    world.post("/rooms", json=body())
    world.post("/rooms/ABCDEF/clock", json={"paused": True})
    inside = world.app.state.rooms["ABCDEF"].world
    inside.step(3600)
    d = next(d for d in truth(world)[0]["drivers"] if d["heading"])
    other = "S02" if d["heading"] == "S01" else "S01"
    answer = world.post("/rooms/ABCDEF/tell", json={"driver": d["id"], "kind": "redirect", "station": other})
    assert answer.json() == {"follows": True}


def test_rooms_are_limited_kept_and_let_go(world, monkeypatch):
    monkeypatch.setattr(program, "MAX_ROOMS", 2)
    small = table()
    assert world.post("/rooms", json=body("AAAAAA", small)).status_code == 200
    assert world.post("/rooms", json=body("AAAAAA", small)).status_code == 200  # the page was loaded again
    assert world.post("/rooms", json=body("AAAAAA", small, ingest_token="other")).status_code == 409
    assert world.post("/rooms", json=body("BBBBBB", small)).status_code == 200
    assert world.post("/rooms", json=body("CCCCCC", small)).status_code == 429

    room = world.app.state.rooms["AAAAAA"]
    monkeypatch.setattr(program, "PAUSE_AFTER", 0)
    time.sleep(0.6)
    asleep = room.world.clock
    time.sleep(0.6)
    assert room.world.clock == asleep  # nobody looks
    messages = truth(world, "AAAAAA", messages=6)
    assert messages[-1]["clock"] > messages[0]["clock"]  # it goes on for a viewer
    time.sleep(1)
    assert room.viewers == 0
    monkeypatch.setattr(program, "DROP_AFTER", 0)
    time.sleep(0.6)
    assert world.get("/health").json()["rooms"] == 0


def test_only_the_product_and_the_dev_server_may_call_from_a_browser(world, monkeypatch):
    def allowed(client, origin):
        return client.get("/health", headers={"Origin": origin}).headers.get("access-control-allow-origin")

    for origin in ("http://localhost:8000", "http://127.0.0.1:8000", "http://localhost:5180"):
        assert allowed(world, origin) == origin
    assert allowed(world, "http://evil.example") is None
    monkeypatch.setenv("THEEK_ORIGIN", "https://theek.example")
    with running() as other:
        assert allowed(other, "https://theek.example") and not allowed(other, "http://localhost:8000")


def test_huge_bodies_are_refused(world):
    assert world.post("/rooms", content=b"x" * 300_000).status_code == 413
