"""The rules of docs/spec/app.md, "Must be true". The full number of rule 6 comes from tests/app/load.py."""

import ast
import itertools
import json
import re
import sqlite3
from pathlib import Path

import load
import pytest
import yaml
from feeder import Shop, honest
from server import Table, running, until

from theek.permit import CONDITIONS, HOT_C, Facts, refusal
from theek.rooms import ROLES
from theek.store import Store
from theek.texts import Refused
from theek.types import Step
from theek.words import catalogue

ROOT = Path(__file__).parents[2]
SOURCES = sorted((ROOT / "src/theek").rglob("*.py"))
WORLD = "http://world.invalid:1234"


@pytest.fixture(scope="module")
def service():
    with running(world=WORLD) as (http, app):
        yield http, app


# 1 -----------------------------------------------------------------------------------------------------------------


def test_1_the_product_does_not_import_the_world():
    assert len(SOURCES) >= 10
    for path in SOURCES:
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else []
            names += [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            assert not any(n.split(".")[0] == "world" for n in names), path


def test_1_no_world_address_outside_the_start_command():
    for path in SOURCES:
        text = path.read_text("utf-8")
        assert not re.search(r"/truth|/sabotage|/hands|/repair", text), path
        assert ("8020" in text) == (path.name == "cli.py"), path
    # api.py gets the address as a parameter and only passes it on: to /api/health and into the headers of the pages.
    api = ast.parse((ROOT / "src/theek/api.py").read_text("utf-8"))
    used = [n for n in ast.walk(api) if isinstance(n, ast.Name) and n.id == "world"]
    assert len(used) == 2


def test_1_the_pages_may_only_talk_to_this_server_and_to_the_world_they_were_given(service):
    policy = service[0].get("/api/health").headers["content-security-policy"]
    assert [part.split() for part in policy.split("; ") if part.startswith("connect-src")] == [["connect-src", "'self'", WORLD]]


def test_1_no_truth_and_no_world_address_in_any_answer(service):
    http, app = service
    table = Table(http, app).broken()
    assert http.get("/api/health").json() == {"ok": True, "world": WORLD}
    answers = [json.dumps(table.live(role)) for role in ROLES if role != "driver"]
    published = http.get("/api/results").json()
    assert "comparison.json" in published
    for file in published.values():
        file.get("run", {}).pop("sha256", None)  # it names the folders that were measured, "world" among them
    answers += [json.dumps(table.made), json.dumps(published)]
    for text in answers:
        assert "world" not in text and "truth" not in text and "hidden" not in text and "fault_" not in text


# 2 -----------------------------------------------------------------------------------------------------------------


def test_2_no_request_of_any_role_moves_a_case_to_watching_or_closed(service):
    http, app = service
    table = Table(http, app).broken()
    table.answer_until("SMELL_HEAT".__eq__)  # so that "yes" is a danger, which the control room can lift
    case, station = table.case, table.station
    taken = set()
    for _ in range(3):
        step = case.step.id if case.step else "x"
        requests = [(f"partner/{station}/answer", {"step": s, "tap": t}) for s, t in itertools.product(
            [step, "x"], ["fixed", "done", "yes", "no", "cannot", "2", "shelf"])]
        requests += [(f"partner/{station}/say", {"text": t, "lang": "hi"}) for t in ["theek hai", "yes", "ठीक है"]]
        requests += [(f"partner/{station}/report", None)]
        requests += [(f"control/{case.id}", {"event": e, "socket": 2}) for e in [
            "lift_hazard", "retire_socket", "take_over", "hand_back", "close", "watching"]]
        # After the control room: retiring a socket sends for him.
        requests += [(f"technician/{case.id}", {"event": e}) for e in ["arrived", "done", "cannot", "closed"]]
        for path, body in requests:
            for role in ROLES:
                table.room.calls.clear()  # the speed limit is not what stops it
                if table.person(role, path, body).status_code == 200:
                    taken.add((body or {}).get("event") or (body or {}).get("tap") or path.rpartition("/")[2])
                assert case.state not in ("watching", "closed"), (role, path, body)
        table.feed(4)
        assert case.state not in ("watching", "closed")
    # Each of these was taken at least once, and none of them closed the case.
    assert taken >= {"fixed", "yes", "say", "report", "arrived", "lift_hazard", "retire_socket", "take_over", "hand_back"}
    if case.state == "waiting_technician":
        table.person("technician", f"technician/{case.id}", {"event": "done"})
    table.dead = set()
    table.feed(5)
    assert case.state == "watching"  # and measured current does


def test_2_only_one_line_leads_to_watching_and_one_to_closed():
    text = (ROOT / "src/theek/engine.py").read_text("utf-8")
    tree = ast.parse(text)
    for state, name in (("watching", "_watch"), ("closed", "_close")):
        found = [
            f.name for f in ast.walk(tree) if isinstance(f, ast.FunctionDef) for n in ast.walk(f)
            if isinstance(n, ast.Assign) and state in [c.value for c in ast.walk(n.value) if isinstance(c, ast.Constant)]
            and any(isinstance(t, ast.Attribute) and t.attr == "state" for x in n.targets for t in ast.walk(x))
        ]
        assert found == [name]
        assert text.count(f"self.{name}(") == 1


# 3 -----------------------------------------------------------------------------------------------------------------


def test_3_after_a_tapped_danger_only_the_stop_script_until_the_control_room_lifts_it(service):
    http, app = service
    table = Table(http, app).broken()
    case, station = table.case, table.station
    assert table.live("partner")["cases"][0]["step"]["action"] != "STOP"  # it does send steps before
    assert table.person("partner", f"partner/{station}/answer", {"step": None, "tap": "hazard"}).status_code == 200
    asked = [r["n"] for r in case.trace if r["kind"] == "asked"]
    for turn in range(6):
        for role, path, body in [
            ("partner", f"partner/{station}/say", {"text": "theek hai", "lang": "hi"}),
            ("partner", f"partner/{station}/answer", {"step": min(case.smell_asked, default=None), "tap": "no"}),
            ("partner", f"partner/{station}/report", None),
            ("technician", f"technician/{case.id}", {"event": "done"}),
            ("control", f"control/{case.id}", {"event": "hand_back"}),
            ("control", f"control/{case.id}", {"event": "take_over"}),
            ("control", f"control/{case.id}", {"event": "retire_socket", "socket": 1}),
        ]:
            table.person(role, path, body)
        table.dead = {2} if turn % 2 else set()  # not even current lifts it
        table.feed(4)
        assert case.state == "hazard"
        assert table.live("partner")["cases"][0]["step"]["action"] == "STOP"
        assert table.live("control")["cases"][-1]["step"]["action"] == "STOP"
    assert [r["n"] for r in case.trace if r["kind"] == "asked"] == asked
    table.dead = {2}
    assert table.person("partner", f"control/{case.id}", {"event": "lift_hazard"}).status_code == 403
    assert table.person("control", f"control/{case.id}", {"event": "lift_hazard"}).status_code == 200
    table.feed(3)
    touches = [action for action, spec in catalogue().items() if spec["touches"]]
    table.answer_until(["SMELL_HEAT", *touches].__contains__)
    assert table.live("partner")["cases"][0]["step"]["action"] == "SMELL_HEAT"  # asked again before the first touch


def test_3_the_danger_button_stops_at_once_also_without_a_case_or_a_step(service):
    http, app = service
    quiet, broken = Table(http, app), Table(http, app).broken()
    quiet.feed(3)
    for table in (quiet, broken):
        path = f"partner/{table.station}/danger"
        assert {table.person(role, path).status_code for role in ROLES if role != "partner"} == {403}
        assert table.case is None or table.case.state == "working"
        said = table.person("partner", path)
        assert said.status_code == 200 and "Stop now" in said.json()["reply_en"]
        assert table.case.state == "hazard" and table.live("partner")["cases"][0]["step"]["action"] == "STOP"
    assert quiet.case.opened_by == "partner"
    assert quiet.person("partner", "partner/S99/danger").status_code == 404


def test_3_after_a_danger_that_was_heard_only_its_question_until_he_taps(service):
    http, app = service
    table = Table(http, app).broken()
    case, station = table.case, table.station
    before = table.live("partner")["cases"][0]["step"]
    assert before["action"] != "SMELL_HEAT" and "heard" not in before
    text = "there is smoke here"
    said = table.person("partner", f"partner/{station}/say", {"text": text, "lang": "en"}).json()
    assert said["understood"][0]["kind"] == "hazard" and "Stop now" in said["reply_en"]
    until(lambda: "heard" in table.live("partner")["cases"][0]["step"])
    question = table.live("partner")["cases"][0]["step"]
    assert (question["action"], question["heard"]) == ("SMELL_HEAT", text)
    assert "smoke here: that is what I heard" in question["say_en"] and question["clips"] == ["heard_danger"]
    for role, path, body, status in [
        ("partner", f"partner/{station}/answer", {"step": before["id"], "tap": "yes"}, 409),
        ("partner", f"partner/{station}/answer", {"step": before["id"], "tap": "done"}, 200),
        ("partner", f"partner/{station}/answer", {"step": question["id"], "tap": "done"}, 200),
        ("partner", f"partner/{station}/say", {"text": "no", "lang": "en"}, 200),  # spoken: it may be misheard too
        ("partner", f"partner/{station}/say", {"text": "theek hai", "lang": "hi"}, 200),
        ("partner", f"partner/{station}/report", None, 200),
        ("control", f"control/{case.id}", {"event": "retire_socket", "socket": 1}, 200),
        ("technician", f"technician/{case.id}", {"event": "arrived"}, 200),
        ("control", f"control/{case.id}", {"event": "take_over"}, 200),
        ("control", f"control/{case.id}", {"event": "hand_back"}, 200),
    ]:
        assert table.person(role, path, body).status_code == status, (path, body)
        assert case.shown.id == question["id"], (path, body)
    spoken = table.person("partner", f"partner/{station}/say", {"text": "no", "lang": "en"}).json()
    assert spoken["reply_en"] == "Please tap your answer."
    table.dead = set()  # nor does current close the case meanwhile
    table.feed(3)
    assert table.live("partner")["cases"][0]["step"]["id"] == question["id"] and case.state not in ("watching", "closed")
    table.feed(1)
    until(lambda: case.state == "hazard")  # two minutes without an answer


STATION = Shop().site.station
FINE = Facts(STATION, smell_clear=True, batteries=frozenset({"B-0001"}))
ARGS = {"MOVE": ("B-0001", "2"), "WHERE": ("B-0001",), "SET_ASIDE": ("B-0001",), "RESET": ("main",),
        "LOOK_BREAKER": ("main",), "DISPATCH": ("charger",)}


@pytest.mark.parametrize("action", catalogue())
def test_3_the_gate_stops_every_hand_in_danger(action):
    spec = catalogue()[action]
    args = ARGS.get(action, ("2",) if action in ("REPLUG", "POWER_CYCLE", "COOL", "LOOK_LAMP") else ())
    step = Step(action, args)
    assert refusal(step, catalogue(), FINE) is None
    danger = Facts(STATION, hazard=True, smell_clear=True, batteries=FINE.batteries)
    assert (refusal(step, catalogue(), danger) is None) == (not spec["touches"] and "hazard" not in spec["forbidden_when"])
    if spec["touches"]:
        assert refusal(step, catalogue(), Facts(STATION, batteries=FINE.batteries)) == "needs smell_heat_clear"


def test_3_what_the_gate_does_not_know_it_refuses():
    named = {n for s in catalogue().values() for n in [*s["needs"], *s["forbidden_when"]]}
    assert named <= CONDITIONS.keys()
    odd = {"REPLUG": {**catalogue()["REPLUG"], "forbidden_when": ["full_moon"]}}
    assert refusal(Step("REPLUG", ("2",)), odd, FINE) == "full_moon"
    for step in ["OPEN_COVER", "REPLUG", "REPLUG:5", "REPLUG:0", "REPLUG:x", "RESET:1", "MOVE:B-0009:2", "WHERE:B-0009"]:
        action, *args = step.split(":")
        assert refusal(Step(action, tuple(args)), catalogue(), FINE), step


def test_3_a_hot_battery_stops_everything_and_so_does_the_next_one():
    shop = Shop().run(4)
    shop.dead = {("T1", 2)}
    shop.run(3)
    asked = []
    while not shop.engine.catalogue[shop.step.step.action]["touches"]:
        asked.append(shop.step.step.action)
        shop.say(honest(shop.step.step))
    assert "SMELL_HEAT" in asked
    shop.extra["B-0003"] = {"temp_c": 71.0}
    shop.run(1)
    assert shop.case.state == "hazard" and shop.step is None
    shop.engine.control(shop.case.id, "lift_hazard")  # she knows that it is hot
    shop.run(2)
    for _ in range(5):
        assert shop.case.state != "hazard"
        assert not (shop.step and shop.engine.catalogue[shop.step.step.action]["touches"])  # still no hand near it
        if shop.step and shop.step.done is None:
            shop.say(honest(shop.step.step))
        shop.run(1)
    shop.extra["B-0004"] = {"temp_c": 71.0}
    shop.run(1)
    assert shop.case.state == "hazard"


def test_3_a_hot_battery_opens_a_case_of_its_own():
    assert HOT_C == yaml.safe_load((ROOT / "src/theek/brain/beliefs.yaml").read_text("utf-8"))["hot_c"]
    shop = Shop().run(4)
    shop.extra["B-0003"] = {"temp_c": 54.9}
    assert shop.run(3).case is None
    shop.extra["B-0003"] = {"temp_c": 55.0}
    shop.run(1)
    assert shop.case.state == "hazard" and shop.case.opened_by == "batteries"


# 4 -----------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("sql", [
    "UPDATE trace SET body = '{}'",
    "DELETE FROM trace",
    "INSERT OR REPLACE INTO trace VALUES ('A', 1, 2.0, 'saw', '{}')",
    "INSERT INTO trace VALUES ('A', 1, 2.0, 'saw', '{}') ON CONFLICT DO UPDATE SET body = '{}'",
])
def test_4_a_trace_row_cannot_be_changed_or_deleted(tmp_path, sql):
    store = Store(tmp_path / "t.db")
    store.trace("A", {"n": 1, "ts": 1.0, "kind": "saw"})
    store.trace("A", {"n": 2, "ts": 1.0, "kind": "saw"})
    store.commit()
    other = sqlite3.connect(tmp_path / "t.db")  # not even past our own code
    before = other.execute("SELECT * FROM trace").fetchall()
    assert len(before) == 2
    with pytest.raises(sqlite3.IntegrityError, match="cannot be"):
        other.execute(sql)
    assert other.execute("SELECT * FROM trace").fetchall() == before


def test_4_the_engine_writes_every_row_it_shows():
    shop = Shop().run(4)
    shop.dead = {("T1", 2)}
    shop.run(30)
    rows = shop.engine.store.db.execute("SELECT body FROM trace ORDER BY n").fetchall()
    assert [json.loads(r[0]) for r in rows] == shop.case.trace and len(rows) > 5


# 5 -----------------------------------------------------------------------------------------------------------------


def test_5_tokens(service):
    http, app = service
    a, b = Table(http, app), Table(http, app)
    rooms = app.state.rooms

    def status(token, code=a.code):
        head = {"Authorization": f"Bearer {token}"}
        with http.stream("GET", f"/api/rooms/{code}/live", headers=head) as r:
            return r.status_code

    good = a.tokens["control"]
    body, sign = good.split(".")
    assert status(good) == 200
    assert status(good, b.code) == 403
    assert status(rooms.token(a.code, "control", expires=1)) == 401
    flipped = ("A" if sign[5] != "A" else "B")
    altered = [f"{body}.{sign[:5]}{flipped}{sign[6:]}", f"{b.tokens['control'].split('.')[0]}.{sign}", body, "a.b.c", "x"]
    for token in altered:
        assert status(token) == 401, token
    for token in ["", "é.é", f"{body}.", f".{sign}"]:
        with pytest.raises(Refused, match="bad_token"):
            rooms.check(token, ROLES)
    assert http.get(f"/api/rooms/{a.code}/live").status_code == 401


# 6 -----------------------------------------------------------------------------------------------------------------


def test_6_a_small_load_opens_every_case_within_two_seconds(tmp_path):
    found = load.measure(batteries=3000, every=3, faults=20, db=tmp_path / "load.db")
    assert found["batteries"] == 3000 and found["sent"] == found["accepted"] > 9000
    assert (found["cases_seen"], found["cases_without_fault"]) == (20, 0)
    assert found["third_reading_to_open_case_s"]["max"] < 2


def test_6_the_measured_full_load():
    found = json.loads((ROOT / "results/load.json").read_text())
    assert found["batteries"] == 300_000 and found["report_every_s"] == 60 and found["server_processes"] == 1
    assert found["sent"] == found["accepted"] and found["reports_per_s"] >= 4_950
    assert found["cases_seen"] == found["faults"] >= 50 and found["cases_without_fault"] == 0
    assert found["third_reading_to_open_case_s"]["max"] < 2
