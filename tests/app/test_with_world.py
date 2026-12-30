"""The service beside the real world program: its reports, over HTTP, instead of the feeder of these tests.

Only what a browser may ask of the world is used here (docs/CONTRACTS.md, section 8).
"""

import socket
import sys

import httpx
import pytest
from server import Table, running, until

from theek.cli import start_world, stop


@pytest.fixture
def city():
    with running() as (http, app):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        child = start_world(http.base_url.port, [sys.executable, "-m", "world", "--port", str(port)])
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=10) as world:
                until(lambda: answers(world), 30)
                room = Table(http, app, "city")
                made = world.post("/rooms", json={
                    "code": room.code, "ingest_token": room.tokens["ingest"], "seed": 7, "speed": 60,
                    "layout": room.made["layout"]})
                assert made.status_code == 200, made.text
                yield room, lambda path, **body: world.post(f"/rooms/{room.code}/{path}", json=body).raise_for_status()
        finally:
            stop(child)


def answers(world):
    try:
        return world.get("/faults").status_code == 200
    except httpx.TransportError:
        return False


def test_a_fault_of_the_world_opens_a_case_and_its_repair_closes_it(city):
    room, world = city
    sites = room.engine.sites
    until(lambda: all(s.line.drawing for s in sites.values()), 30)
    began = room.engine.clock
    until(lambda: room.engine.clock > began + 300, 30)
    assert not room.engine.cases  # five healthy minutes
    assert room.engine.dropped["impossible"] == 0 and room.engine.drivers.known
    world("sabotage", station="S05", fault="MAIN_TRIP")
    until(lambda: sites["S05"].case, 30)
    case = sites["S05"].case
    assert case.opened_by == "batteries" and sites["S05"].dark
    room.person("partner", "partner/S05/say", {"text": "theek hai", "lang": "hi"})
    assert case.state not in ("watching", "closed")
    world("repair", station="S05")
    until(lambda: case.state == "watching", 30)
    assert case.proof and all(p.ok for p in case.proof)
