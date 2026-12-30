import contextlib
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from feeder import T0, Shop
from server import Table, running, states, until

from theek import api, cli, views
from theek import rooms as rooms_module
from theek.cli import start_world, stop, wait_for
from theek.drivers import Driver
from theek.rooms import ALPHABET, ROLES, Rooms
from theek.store import Store
from theek.texts import ERRORS, OWN, REPLIES, TRACE, Refused, reply
from theek.types import Claim


@pytest.fixture(scope="module")
def service():
    with running() as (http, app):
        yield http, app


@pytest.fixture(autouse=True)
def fresh_limits(service):
    service[1].state.rooms.made.clear()


# Rooms and limits ------------------------------------------------------------------------------------------------------


def test_a_room_is_what_the_contract_says(service):
    table = Table(*service, kind="city")
    made = table.made
    assert len(made["code"]) == 6 and set(made["code"]) <= set(ALPHABET)
    assert set(made["tokens"]) == set(ROLES)
    stations = made["layout"]["stations"]
    assert len(stations) == 12 and len({s["feeder"] for s in stations}) == 4
    assert stations[0]["rows"] == [[1, 2, 3, 4], [5, 6, 7, 8], [9, 10, 11, 12]] and stations[0]["sockets"] == 12


def test_sixty_rooms_an_hour_for_one_address_and_fifty_in_all(monkeypatch):
    rooms = Rooms(Store(":memory:"))
    for _ in range(60):
        rooms.create("table", 1, "1.2.3.4")
        if len(rooms.rooms) > 10:
            rooms.rooms.popitem()  # as if it had ended
    with pytest.raises(Refused, match="too_many_rooms"):
        rooms.create("table", 1, "1.2.3.4")
    for n in range(40):
        rooms.create("table", 1, f"10.0.0.{n}")
    with pytest.raises(Refused, match="rooms_full"):
        rooms.create("table", 1, "9.9.9.9")
    now = time.time()
    monkeypatch.setattr(rooms_module.time, "time", lambda: now + 7201)
    rooms.create("table", 1, "1.2.3.4")  # unused rooms are gone after two hours
    assert len(rooms.rooms) == 1


def test_a_room_with_a_viewer_stays_and_reports_alone_do_not_keep_it(monkeypatch):
    rooms = Rooms(Store(":memory:"))
    seen, forgotten = rooms.create("table", 1), rooms.create("table", 1)
    token = rooms.token(forgotten.code, "ingest")
    now = time.time()
    monkeypatch.setattr(rooms_module.time, "time", lambda: now + 7100)
    rooms.check(token, ("ingest",))
    seen.used = now + 7100  # as the live stream of a person does it
    monkeypatch.setattr(rooms_module.time, "time", lambda: now + 7300)
    rooms.sweep(now + 7300)
    assert list(rooms.rooms) == [seen.code]


def test_errors_have_the_shape_of_the_contract(service, monkeypatch):
    monkeypatch.setattr(api, "_recogniser", lambda: None)  # as on a computer without the extra `voice`
    http, _ = service
    table = Table(*service)
    for answer, status in [
        (http.post("/api/rooms", json={"kind": "castle"}), 400),
        (http.post("/api/rooms", content=b"{"), 400),
        (http.post("/ingest", json={}), 401),
        (table.person("driver", "partner/T1/report"), 403),
        (table.person("partner", "partner/T9/report"), 404),
        (table.person("control", "control/none", {"event": "take_over"}), 404),
        (http.get("/api/nothing"), 404),
        (table.person("partner", "partner/T1/answer", {"step": "x", "tap": "yes"}), 409),
        (table.post("partner", "/api/hear"), 501),
    ]:
        assert answer.status_code == status, answer.text
        assert set(answer.json()["error"]) == {"code", "message_en", "message_hi"}


def test_thirty_calls_a_second(service):
    table = Table(*service)
    until(lambda: time.time() % 1 < 0.1)
    found = Counter(table.person("technician", "technician/none", {"event": "done"}).status_code for _ in range(60))
    assert found[429] >= 1 and found[404] >= 30


def test_security_headers_on_every_answer(service):
    http, _ = service
    for path in ("/api/health", "/api/nothing"):
        head = http.get(path).headers
        assert "default-src 'self'" in head["content-security-policy"] and "unsafe" not in head["content-security-policy"]
        assert "set-cookie" not in head and head["referrer-policy"] == "no-referrer"
    odd = http.get("/api/health", headers={"Host": "a;script-src *"}).headers["content-security-policy"]
    assert "script-src *" not in odd


# Reports ---------------------------------------------------------------------------------------------------------------


def report(n=1, **kw):
    return {"battery": f"B-{n:04}", "station": "T1", "ts": "2027-01-01T10:00:00+05:30", "current_a": 10.0,
            "voltage_v": 52.0, "soc": 0.4, "temp_c": 30.0, "source": "sim", "mains": None} | kw


def test_a_bad_report_is_dropped_and_the_good_ones_stay(service):
    table = Table(*service)
    bad = [report(2, soc=1.4), report(3, current_a=9999), report(4, ts="yesterday"), report(5, ts="2027-01-01T10:00:00"),
           report(6, battery="<b>"), {"x": 1}, 7, None, report(7, station="S99")]
    got = table.post("ingest", "/ingest", {"reports": [report(), *bad], "drivers": []}).json()
    assert got == {"accepted": 1, "dropped": len(bad)}
    assert list(table.engine.batteries) == ["B-0001"]


@pytest.mark.parametrize("body", [
    b"[]", b"{", b'{"reports": 5}', b"null", b'{"reports": [{"soc": NaN}]}', b"\xff\xfe", b"[" * 5000,
])
def test_nonsense_is_a_400_without_a_trace(service, body):
    table = Table(*service)
    head = {"Authorization": f"Bearer {table.tokens['ingest']}"}
    answer = service[0].post("/ingest", content=body, headers=head)
    assert answer.status_code == 400 and "Traceback" not in answer.text


def test_too_much_is_a_413(service):
    table = Table(*service)
    assert table.post("ingest", "/ingest", {"reports": [report()] * 2000}).status_code == 200
    assert table.post("ingest", "/ingest", {"reports": [report()] * 2001}).status_code == 413
    head = {"Authorization": f"Bearer {table.tokens['ingest']}"}
    assert service[0].post("/ingest", content=b" " * 1_000_001, headers=head).status_code == 413
    parts = (b" " * 100_000 for _ in range(11))  # no Content-Length to look at
    assert service[0].post("/ingest", content=parts, headers=head).status_code == 413


def test_a_dock_speaks_for_one_real_battery_in_a_table_room(service):
    table, city = Table(*service), Table(*service, kind="city")
    own = report(battery="LAP-1", source="laptop", mains=True)
    table.feed(1)

    def send(room, **change):
        return room.post("dock", "/ingest", {"reports": [own | change], "drivers": []}).status_code

    assert send(table) == 200
    assert send(table, source="sim") == 403
    assert send(table, battery="B-0001") == 403
    assert send(table, mains=None) == 403
    assert send(city, station="S01") == 403
    two = {"reports": [own, own | {"battery": "LAP-2"}]}
    assert table.post("dock", "/ingest", two).status_code == 403
    driver = {"driver": "D1", "ts": own["ts"], "lat": 1, "lon": 1, "heading": "T1", "range_km": 1, "eta_min": 1, "needs": 1}
    assert table.post("dock", "/ingest", {"reports": [], "drivers": [driver]}).status_code == 403


def test_drivers_in_one_post_do_not_remove_those_of_another(service):
    """The judge's own driver comes from the page with the room's ingest token, beside the drivers of the world."""
    city = Table(*service, kind="city")
    city.feed(1)

    def post(name, range_km, at=0):
        d = {"driver": name, "ts": datetime.fromtimestamp(city.t + at, UTC).isoformat(), "lat": 28.56, "lon": 77.14,
             "heading": "S01", "range_km": range_km, "eta_min": 5, "needs": 2}
        return city.post("ingest", "/ingest", {"reports": [], "drivers": [d]}).json()

    assert post("D-001", 9) == post("D-901", 9) == {"accepted": 1, "dropped": 0}
    city.feed(1)
    assert [d["id"] for d in city.live("control")["drivers"]] == ["D-001", "D-901"]
    assert post("D-901", 3, at=1)["accepted"] == 1
    city.feed(1)
    assert [d["range_km"] for d in city.live("control")["drivers"]] == [9, 3]


# Live stream -----------------------------------------------------------------------------------------------------------

MARKS = {"RELIABILITY", "DECIDED", "ASKED", "HEARD", "BELIEF", "PART", "DRIVER-A", "DRIVER-B"}
SEES = {"control": MARKS, "technician": {"BELIEF", "PART", "ASKED", "HEARD"}, "partner": {"HEARD"}, "driver": {"DRIVER-A"},
        "dock": {"HEARD"}, "ingest": set()}
WHOLE = {"v", "room", "clock", "speed", "stations", "cases", "drivers", "learned", "score"}
CASE = {"id", "station", "opened", "state", "opened_by", "affected", "belief", "unknown_p", "step", "trace", "proof",
        "retired", "technician", "line", "reliability"}
ROW = {"n", "ts", "kind", "text_en", "text_hi", "belief", "options"}


@pytest.mark.parametrize("role", ROLES)
def test_no_field_reaches_the_wrong_role(role, monkeypatch):
    """Every sensitive place holds a marked value; each role sees exactly the ones in SEES, all in one shape."""
    shop = Shop("table" if role == "dock" else "city").run(4)
    home = next(iter(shop.engine.sites))
    shop.dead = {(home, 2)}
    shop.run(3)
    engine, case = shop.engine, shop.case
    monkeypatch.setattr(views, "reliability", lambda site: "RELIABILITY")
    monkeypatch.setattr(views, "top", lambda belief, n: [("BELIEF", 0.5)])
    monkeypatch.setattr(views, "cause_words", lambda cause: (cause, cause))
    case.technician = {"state": "sent", "part": "PART", "sent": engine.clock}
    engine.drivers.known = {
        n: Driver(n, engine.clock, 28.6, 77.2, "S02", 9.0, 5.0, 1) for n in ("DRIVER-A", "DRIVER-B")
    }
    for kind in ("decided", "refused", "heard", "asked"):
        mark = "DECIDED" if kind == "refused" else kind.upper()
        case.trace.append({**case.trace[0], "kind": kind, "text_en": mark, "text_hi": mark,
                           "belief": [{"cause": "BELIEF", "p": 0.5}], "options": [{"action": "DECIDED"}]})
    name = {"partner": home, "driver": "DRIVER-A"}.get(role)
    text = json.dumps(views.view(engine, "ROOM", 1, role, name))
    assert {m for m in MARKS if m in text} == SEES[role]
    state = json.loads(text)
    assert WHOLE <= set(state) <= WHOLE | {"dropped"}
    for case in state["cases"]:
        assert set(case) == CASE and all(ROW <= set(row) <= ROW | {"claim"} for row in case["trace"])
    if role in ("partner", "dock"):
        assert [s["id"] for s in state["stations"]] == [home] and len(state["cases"]) == 1
    if role in ("driver", "ingest"):
        assert not state["stations"] and not state["cases"]


def test_a_stream_sends_whole_states_with_rising_v_and_a_new_connection_starts_whole(service):
    table = Table(*service)
    table.feed(1)
    got = []
    seen = threading.Event()

    def watch():
        with contextlib.suppress(httpx.TransportError), table.stream("control") as r:
            for state in states(r):
                got.append((time.monotonic(), state))
                if len(got) == 6:
                    seen.set()
                    return

    thread = threading.Thread(target=watch, daemon=True)
    thread.start()
    until(lambda: got)
    for _ in range(12):
        table.feed(1)
        if seen.is_set():
            break
    assert seen.wait(5)
    thread.join(5)
    versions = [s["v"] for _, s in got]
    assert versions == sorted(set(versions))
    assert all(s["stations"][0]["line"]["drawing"] == 4 for _, s in got)
    assert got[-1][0] - got[0][0] >= 5 * 0.24  # at most four a second
    again = table.live("control")
    assert again["v"] >= versions[-1] and again["stations"] and again["clock"] >= got[-1][1]["clock"]
    until(lambda: table.room.streams == 0)


def test_partner_and_driver_must_say_who_they_are(service):
    city = Table(*service, kind="city")
    with city.stream("partner") as r:
        assert r.status_code == 400
    with city.stream("partner", station="S99") as r:
        assert r.status_code == 404
    with city.stream("driver", driver="D9") as r:
        assert r.status_code == 404
    assert [s["id"] for s in city.live("partner", station="S03")["stations"]] == ["S03"]


def test_two_people_answer_at_once(service):
    table = Table(*service).broken()
    step = table.case.step.id
    found = []
    start = threading.Barrier(8)

    def press():
        start.wait()
        found.append(table.person("partner", "partner/T1/answer", {"step": step, "tap": "no"}).status_code)

    threads = [threading.Thread(target=press) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert Counter(found) == {200: 1, 409: 7}
    assert sum(r["kind"] == "heard" for r in table.case.trace) == 1


# Start command and texts -------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("stubborn", [False, True])
def test_the_world_is_started_with_our_address_and_stopped(tmp_path, stubborn):
    note = tmp_path / "note"
    code = f"import os, signal, time, pathlib; {'signal.signal(signal.SIGTERM, signal.SIG_IGN);' if stubborn else ''}" \
           f"pathlib.Path({str(note)!r}).write_text(os.environ['THEEK_INGEST_URL'] + ' ' + os.environ['THEEK_ORIGIN']); time.sleep(60)"
    child = start_world(4321, [sys.executable, "-c", code])
    until(lambda: note.exists() and note.read_text())
    assert note.read_text() == "http://127.0.0.1:4321/ingest http://localhost:4321,http://127.0.0.1:4321"
    assert child.poll() is None
    stop(child)
    assert child.poll() is not None


def test_the_pages_wait_until_the_world_answers():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    late = f"import socket, time; time.sleep(1); s = socket.create_server(('127.0.0.1', {port})); time.sleep(60)"
    child = start_world(4321, [sys.executable, "-c", late])
    try:
        began = time.monotonic()
        wait_for(child, port)
        assert time.monotonic() - began > 0.9 and child.poll() is None
    finally:
        stop(child)
    with pytest.raises(SystemExit, match="did not start"):
        wait_for(start_world(4321, [sys.executable, "-c", "raise SystemExit(1)"]), port)


def test_without_built_pages_the_start_command_says_what_to_run(tmp_path, monkeypatch):
    started = []
    monkeypatch.setattr(cli, "HERE", tmp_path)
    monkeypatch.setattr(cli, "start_world", started.append)
    monkeypatch.setattr(sys, "argv", ["theek", "--no-open"])
    with pytest.raises(SystemExit, match="cd web && npm ci && npm run build"):
        cli.main()
    assert not started


def test_every_text_exists_in_both_languages():
    said = [reply(key, station="Neem") for key in (*REPLIES, *OWN, "danger", "checking", "human")]
    pairs = [*ERRORS.values(), *TRACE.values(), *((s.en, s.hi) for s in said)]
    assert len(pairs) > 50
    for en, hi in pairs:
        assert en.isascii() or en.startswith("“")  # his word stands in these marks
        assert any("\u0900" <= c <= "\u097f" for c in hi)


def test_the_hazard_works_before_any_report():
    shop = Shop()
    assert shop.engine.claims("T1", [Claim("hazard")]) == "danger"
    assert shop.case.state == "hazard" and shop.t == T0


@pytest.mark.parametrize("sign", [signal.SIGINT, signal.SIGTERM])
def test_one_command_starts_both_and_a_stop_leaves_nothing_behind(tmp_path, sign):
    """The world is a stand-in here: a program of the same name in the folder where the command runs."""
    (tmp_path / "world").mkdir()
    (tmp_path / "world/__init__.py").touch()
    (tmp_path / "world/__main__.py").write_text(
        "import os, pathlib, socket, sys, time\npathlib.Path('pid').write_text(f'{os.getpid()} {sys.argv[1:]}')\n"
        "s = socket.create_server(('127.0.0.1', int(sys.argv[2])))\ntime.sleep(60)")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        with socket.socket() as other:
            other.bind(("127.0.0.1", 0))
            world = other.getsockname()[1]
    (tmp_path / "static").mkdir()  # as if the pages were built
    run = "import conftest, pathlib, theek.cli; theek.cli.HERE = pathlib.Path(); theek.cli.main()"
    main = subprocess.Popen([sys.executable, "-c", run, "--no-open", "--port", str(port), "--world-port", str(world)], cwd=tmp_path,
                            env={**os.environ, "PYTHONPATH": str(Path(__file__).parent)})
    try:
        def health():
            try:
                return httpx.get(f"http://127.0.0.1:{port}/api/health").json()
            except httpx.TransportError:
                return None

        until(health, 30)
        assert health() == {"ok": True, "world": f"http://localhost:{world}"}
        until(lambda: (tmp_path / "pid").exists() and (tmp_path / "pid").read_text())
        pid, argument = (tmp_path / "pid").read_text().split(" ", 1)
        assert argument == f"['--port', '{world}']"
        os.kill(int(pid), 0)  # it is there
        main.send_signal(sign)
        main.wait(15)
        with pytest.raises(ProcessLookupError):
            os.kill(int(pid), 0)
    finally:
        main.kill()
        main.wait()
