"""The service beside the real world program: its reports, over HTTP, instead of the feeder of these tests.

Only what a browser may ask of the world is used here (docs/CONTRACTS.md, section 8). A fault that took every socket
down is proven only when every socket is in use again. That can last hours, so these tests end when current is back;
`causes.py` waits for the end of each case.
"""

import contextlib
import queue
import socket
import sys
import threading

import httpx
import pytest
from server import Table, running, states, until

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
                room.truth = f"{world.base_url}/rooms/{room.code}/truth"
                until(lambda: room.engine.clock, 30)
                first = room.engine.clock
                until(lambda: room.engine.clock > first + 90, 30)  # by now every battery has reported
                yield room, lambda path, **body: world.post(f"/rooms/{room.code}/{path}", json=body).raise_for_status()
        finally:
            stop(child)


def answers(world):
    try:
        return world.get("/faults").status_code == 200
    except httpx.TransportError:
        return False


def test_a_fault_of_the_world_opens_a_case_and_its_repair_is_seen(city):
    room, world = city
    sites = room.engine.sites
    began = room.engine.clock
    until(lambda: room.engine.clock > began + 300, 30)
    assert not room.engine.cases  # five healthy minutes
    assert room.engine.dropped["impossible"] == 0 and room.engine.drivers.known
    world("sabotage", station="S05", fault="MAIN_TRIP")
    until(lambda: sites["S05"].case and sites["S05"].dark, 30)  # it opens before the last battery has reported
    case = sites["S05"].case
    assert case.opened_by == "batteries"
    room.person("partner", "partner/S05/say", {"text": "theek hai", "lang": "hi"})
    assert case.state not in ("watching", "closed")
    world("repair", station="S05")
    until(lambda: sites["S05"].line.drawing and not sites["S05"].line.shortfall, 30)
    assert (case.state == "watching") == all(p.ok for p in case.proof)


def test_when_the_power_of_the_area_returns_nobody_is_sent_to_a_breaker(city):
    room, world = city
    dark = [s for s in room.engine.sites.values() if s.station.feeder == "F2"]
    world("sabotage", station="S05", fault="GRID_CUT")
    until(lambda: all(s.case and s.dark and s.case.compared for s in dark), 40)
    cases = [s.case for s in dark]
    assert len(cases) == 3 and not any(c.technician for c in cases)
    world("sabotage", station="S05", fault="NONE")
    until(lambda: not any(s.dark for s in dark), 60)
    back = room.engine.clock
    until(lambda: room.engine.clock > back + 600, 30)
    assert not any(row["kind"] == "asked" and "RESET" in row["text_en"] for c in cases for row in c.trace)


@pytest.mark.parametrize("fault", ["PLUG_LOOSE", "MAIN_TRIP"])
def test_the_simulated_partner_does_the_steps_until_current_flows_again(city, fault):
    """As the stage page does it: the open step goes to the world's partner, and what he says is tapped back."""
    room, world = city
    site, heard, over = room.engine.sites["S05"], queue.Queue(), threading.Event()

    def listen():
        with contextlib.suppress(httpx.TransportError), httpx.stream("GET", room.truth, timeout=None) as r:
            for state in states(r):  # several a second, so it sees soon that the test is over
                if over.is_set():
                    return
                for said in state.get("said") or ():
                    heard.put(said)

    thread = threading.Thread(target=listen, daemon=True)
    thread.start()
    world("sabotage", station="S05", fault=fault)
    until(lambda: site.case, 30)
    case, given, answered = site.case, {}, []

    def turn():
        out = case.step
        if out and out.done is None and given.get(str(out.step)) != out.id:
            given[str(out.step)] = out.id
            step = {"action": out.step.action, "args": list(out.step.args)}
            world("robot", on=True, wrong_word=0, obeys=1, station="S05", step=step)
        while not heard.empty():
            said = heard.get()
            claim, mine = said["claim"], given[said["step"]]
            tap = str(claim["socket"]) if claim["kind"] == "where" else claim["value"] if claim["kind"] == "answer" else claim["kind"]
            answered.append(room.person("partner", "partner/S05/answer", {"step": mine, "tap": tap}).status_code)
        return any(row["text_en"].startswith("Current flows after") for row in case.trace)

    try:
        until(turn, 60)
    except AssertionError:
        raise AssertionError(case.state, answered, [row["text_en"] for row in case.trace]) from None
    finally:
        over.set()
        thread.join(10)
    assert not thread.is_alive()
    # 409: the current was measured before he said "done", so that step was over.
    assert len(answered) > 1 and answered[0] == 200 and set(answered) <= {200, 409}
    assert case.technician is None
