"""What the independent review found, one part for each number of its list. Each test failed before its fix."""

import asyncio
import re
import socket
import sys
import time
import wave
from dataclasses import replace
from functools import partial

import httpx
import pytest
from feeder import Shop
from server import Table, running
from test_engine import DONE, FIXED, NO, broken_socket, script

from theek import api, cli
from theek.api import create_app as theek_app
from theek.brain.belief import B
from theek.drivers import Driver, minutes_to_full
from theek.rooms import ROLES, Rooms
from theek.store import Store
from theek.texts import CURES, PART_HI, Refused, cause_words, reply, trace
from theek.types import Claim, Report, Step
from theek.views import brief, view
from theek.words import catalogue
from world.server import create_app as world_app

MAIN = Step("RESET", ("main",))


def asked(case, step="push its lever up"):
    return sum(r["kind"] == "asked" and step in r["text_en"] for r in case.trace)


# 1 One breaker reset per case -----------------------------------------------------------------------------------------


def danger(shop, script):
    shop.engine.claims("S01", [Claim("hazard")])
    shop.run(1)
    shop.engine.control(shop.case.id, "lift_hazard")


def take_over(shop, script):
    shop.engine.control(shop.case.id, "take_over")
    shop.run(1)
    shop.engine.control(shop.case.id, "hand_back")


def cannot(shop, script):
    shop.say(Claim("cannot"))


def technician(shop, script):
    shop.engine.control(shop.case.id, "retire_socket", 1)  # this sends for him while the question is open
    shop.engine.technician(shop.case.id, "arrived")
    shop.engine.technician(shop.case.id, "done")


def opened_again(shop, script):
    danger(shop, script)
    script("VERIFY")
    shop.dark = set()
    shop.run(4)
    assert shop.case.state == "watching"
    shop.dark = {"S01"}


def dark_area(shop, script):
    script("WAIT_POWER")
    shop.dark = {"S01", "S02", "S03"}
    shop.run(4)
    assert shop.step is None  # withdrawn
    shop.dark = {"S01"}
    shop.run(4)


@pytest.mark.parametrize("way", [danger, take_over, cannot, technician, opened_again, dark_area])
def test_1_a_breaker_is_handed_out_once_per_case_whatever_happens_to_the_question(monkeypatch, way):
    script(monkeypatch, "SMELL_HEAT", "RESET:main")
    shop = Shop("city").run(4)
    shop.dark = {"S01"}
    shop.run(5)
    shop.say(NO)
    case = shop.case
    assert shop.step.step == MAIN  # he may have lifted the lever by now, and nobody knows
    way(shop, partial(script, monkeypatch))
    script(monkeypatch, "SMELL_HEAT", "RESET:main")
    shop.run(12)
    if shop.step:
        shop.say(NO)
    shop.run(12)
    assert shop.case is case and asked(case) == 1
    assert "RESET:main (tripped_again)" in str([r["text_en"] for r in case.trace if r["kind"] == "refused"])


def test_1_his_word_about_a_lever_is_judged_by_a_reset_that_was_done_not_by_one_that_was_asked_for(monkeypatch):
    script(monkeypatch, "SMELL_HEAT", "LOOK_BREAKER:main", "RESET:main", "VERIFY")
    shop = broken_socket()
    shop.say(NO)
    shop.say(NO)
    assert shop.step.step == MAIN
    shop.say(Claim("cannot"))
    shop.dead.clear()
    shop.run(4)
    assert shop.case.state == "watching" and shop.site.judged == 0


# 6 Nobody at a rack with a hot battery --------------------------------------------------------------------------------


@pytest.mark.parametrize("step", ["RESET:main", "COOL:2"])
def test_6_nobody_is_sent_to_a_rack_with_a_hot_battery(monkeypatch, step):
    script(monkeypatch, "SMELL_HEAT", step)
    shop = Shop().run(4)
    shop.dead.add(("T1", 2))
    shop.extra["B-0003"] = {"temp_c": 55.0}
    shop.run(3)
    assert shop.case.state == "hazard"
    shop.engine.control(shop.case.id, "lift_hazard")  # too early: it is still hot
    shop.run(1)
    shop.say(NO)
    assert shop.step is None and f"{step} (hot_battery)" in str(shop.case.trace)


# 7 A breaker is asked for once ----------------------------------------------------------------------------------------


def test_7_five_silent_minutes_after_a_breaker_step_a_person_takes_over(monkeypatch):
    script(monkeypatch, "SMELL_HEAT", "RESET:main")
    shop = broken_socket()
    shop.say(NO)
    assert shop.step.step == MAIN
    shop.run(9)
    assert shop.case.state == "working" and shop.step.step == MAIN
    shop.run(1)
    assert shop.case.state == "human" and shop.step is None and asked(shop.case) == 1
    assert "only once" in shop.case.trace[-1]["text_en"]


# 2 One battery cannot push the clock of the room ----------------------------------------------------------------------


def one(shop, ahead, battery="B-0099", **kw):
    return shop.engine.take([Report(battery, "T1", shop.t + ahead, 0.4, 0.0, 52.0, 30.0, **kw)])


@pytest.mark.parametrize("ahead", [121, 1800, 7200, 10 * 365 * 86400])
def test_2_a_report_from_the_future_is_dropped_and_delays_no_case(ahead):
    shop = Shop().run(10)
    shop.shelf["B-0099"], shop.soc["B-0099"] = "T1", 0.4
    shop.run(1)
    assert one(shop, ahead) == 0 and shop.engine.dropped == {"jump": 1}
    shop.dead.add(("T1", 2))
    shop.run(3)
    assert shop.case is not None and shop.engine.dropped == {"jump": 1}  # its own next report was taken too


def test_2_a_minute_ahead_is_taken_and_more_is_not():
    shop = Shop().run(2)
    assert one(shop, 120) == 1  # the clock follows for a minute, and the report may be a minute ahead of it
    assert shop.engine.clock == shop.t + 60
    assert one(shop, 121, "B-0098") == 1  # now two say that it is so late
    assert shop.engine.clock == shop.t + 121


@pytest.mark.parametrize("ahead", [30, 60, 90, 120, 700])
def test_2_a_clock_that_is_always_fast_hides_no_fault(ahead):
    shop = Shop()
    shop.shelf["B-0099"], shop.soc["B-0099"] = "T1", 0.4
    real = shop.reports
    shop.reports = lambda: [replace(r, ts=r.ts + ahead * (r.battery == "B-0099")) for r in real()]
    shop.run(10)
    assert shop.case is None and shop.site.line.silent == 0
    shop.dead = {("T1", n) for n in (1, 2, 3, 4)}
    shop.run(3)
    assert shop.case.opened_by == "batteries" and len(shop.case.stopped) == 4


@pytest.mark.parametrize("ahead", [45, 60, 90, 120])
def test_2_a_clock_that_is_a_little_fast_opens_no_false_case_and_does_not_hinder_the_proof(ahead):
    """Beside its reports those of all others looked old, so eleven good sockets counted as idle."""
    shop = Shop("city")
    real = shop.reports
    shop.reports = lambda: [replace(r, ts=r.ts + ahead * (r.battery == "B-0002")) for r in real()]
    for n in range(8):
        shop.shelf[f"W-{n}"], shop.soc[f"W-{n}"] = "S01", 0.4
    shop.run(40)
    assert shop.site.line.drawing == 12 and shop.case is None
    shop.dark = {"S01"}
    shop.run(8)
    shop.dark = set()
    shop.run(8)
    assert shop.case.state == "watching"


@pytest.mark.parametrize("alone", [True, False])
def test_2_the_very_first_report_may_be_from_the_future(alone):
    shop = Shop()
    if alone:
        one(shop, 10 * 365 * 86400)
    else:
        real = shop.reports
        shop.reports = lambda: [Report("B-0099", "T1", shop.t + 10 * 365 * 86400, 0.4, 10.0), *real()]
        shop.run(1)
        shop.reports = real
    shop.run(10)
    shop.dead.add(("T1", 2))
    shop.run(3)
    assert shop.case is not None and shop.engine.dropped["late"] == 0


def test_2_after_a_gap_all_batteries_jump_together_and_nothing_is_lost():
    shop = Shop().run(4)
    shop.t += 5 * 3600
    shop.run(1)
    assert shop.engine.clock == shop.t and not shop.engine.dropped
    shop.t += 5 * 3600  # and if each one posts for itself, only the first of them has to say it twice
    shop.t += 30
    assert [shop.engine.take([r]) for r in shop.reports()] == [0, 1, 1, 1]
    assert shop.engine.clock == shop.t


def test_2_a_long_batch_in_order_is_old_news_but_not_late():
    shop, batch = Shop().run(4), []
    for _ in range(100):
        shop.t += 30
        batch += shop.reports()
    assert shop.engine.take(batch) == 400 and shop.engine.clock == shop.t


def test_2_no_battery_closes_a_watch_alone():
    shop = broken_socket()
    shop.dead.clear()
    shop.run(3)
    case, start = shop.case, shop.engine.clock
    assert case.state == "watching"
    for n in range(1, 100):
        one(shop, n * 3590)
        shop.engine.tick()
    assert case.state == "watching" and shop.engine.clock <= start + 60


def test_2_a_room_with_one_battery_goes_by_its_clock_and_a_jump_must_repeat_itself():
    shop = Shop()
    assert one(shop, 0) == one(shop, 3000) == 1 and shop.engine.clock == shop.t + 3000
    assert [one(shop, 9000 + n) for n in range(12)] == [0] * 10 + [1, 1]
    assert shop.engine.clock == shop.t + 9011


# 3 One room cannot block the others -----------------------------------------------------------------------------------


def test_3_a_station_knows_two_and_a_half_batteries_for_each_socket():
    shop = Shop("city").run(2)
    more = [Report(f"C-{n}", "S01", shop.t, 0.4, 4.0, 52.0, 30.0) for n in range(100)]
    assert shop.engine.take(more) == 18 and len(shop.site.batteries) == 30
    assert shop.engine.dropped["too_many"] == 82
    guest = Report("B-0013", "S01", shop.t + 30, 0.4, 10.0, 52.0, 30.0)  # known at the next station
    assert shop.engine.take([guest]) == 0
    shop.extra["B-0001"] = {"station": None}  # one leaves
    shop.run(1)
    assert shop.engine.take([replace(guest, ts=shop.t + 1)]) == 1 and "B-0013" in shop.site.batteries


# 14 The full rate -----------------------------------------------------------------------------------------------------


def test_14_a_room_where_all_draw_little_does_not_take_that_for_the_full_rate():
    shop = Shop()
    shop.extra = {b: {"current_a": 3.0} for b in shop.place.values()}
    shop.run(25)
    assert shop.engine.rate == 7.0
    assert shop.site.line.drawing == 0 and shop.case is not None  # all of them are weak
    other = Shop()
    other.extra = {b: {"current_a": 8.0} for b in other.place.values()}
    assert other.run(1).engine.rate == 8.0  # but a slower charger is learned


# 9 Before the first report --------------------------------------------------------------------------------------------


def test_9_before_the_first_report_control_and_technician_must_wait_and_nothing_breaks_later():
    shop = Shop()
    shop.engine.report("T1")
    case = shop.case
    with pytest.raises(Refused) as e:
        shop.engine.control(case.id, "retire_socket", 2)
    assert e.value.status == 409
    case.technician = {"state": "sent", "part": "plug", "sent": 0}  # as if somebody had been sent
    for event in ("arrived", "done"):
        with pytest.raises(Refused, match="not_now"):
            shop.engine.technician(case.id, event)
    case.technician = None
    shop.run(4)
    assert {view(shop.engine, "X", 1, role, None)["v"] for role in ROLES if role != "driver"} == {shop.engine.v}


# 10 A nearly full laptop ----------------------------------------------------------------------------------------------


def test_10_a_nearly_full_laptop_is_no_stock_and_does_not_stop_the_drivers():
    shop = Shop().run(1)
    laptop = Report("LAP-3", "T1", 5.0, 0.98, 0.4, 12.0, None, "laptop", True)
    assert shop.engine.take([laptop]) == 1
    drivers = shop.engine.drivers
    drivers.take([Driver("d", shop.t, 28.65, 77.2, "T1", 30.0, 60.0, 1)], 10)
    shop.engine.tick()
    assert drivers.known["d"].decision is not None
    assert len(drivers._stock(shop.site, shop.engine.now)) == 4  # the four batteries, not the laptop
    assert minutes_to_full(1.0, 0.35) == pytest.approx(0)


# 12 Only under known names, 13 only with a length ---------------------------------------------------------------------


def ask(app, host, method="GET", path="/health", **kw):
    async def call():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as http:
            return await http.request(method, path, headers={"host": host} | kw.pop("headers", {}), **kw)

    return asyncio.run(call())


@pytest.mark.parametrize(("make", "path"), [(partial(theek_app, db=":memory:"), "/api/health"), (world_app, "/health")])
def test_12_both_servers_answer_only_under_known_names(monkeypatch, make, path):
    monkeypatch.setenv("THEEK_HOST", "Theek.example")
    monkeypatch.setenv("THEEK_INGEST_URL", "")
    app = make()
    for host in ("localhost", "localhost:8000", "127.0.0.1:8020", "[::1]:8000", "[::1]", "theek.example", "THEEK.example:443"):
        assert ask(app, host, path=path).status_code == 200, host
    for host in ("evil.example", "evil.example:8000", "localhost.evil.example", "", "::1", "127.0.0.1.evil.example:80"):
        answer = ask(app, host, path=path)
        assert (answer.status_code, answer.json()["error"]["code"]) == (400, "bad_host"), host
    monkeypatch.delenv("THEEK_HOST")
    assert ask(make(), "theek.example", path=path).status_code == 400 and ask(make(), "", path=path).status_code == 400


def test_13_the_world_takes_no_post_without_a_length(monkeypatch):
    monkeypatch.setenv("THEEK_INGEST_URL", "")

    async def parts():
        yield b" " * 300_000

    answer = ask(world_app(), "localhost", "POST", "/rooms", content=parts())
    assert (answer.status_code, answer.json()["error"]["code"]) == (411, "no_length")
    both = {"content-length": "2", "transfer-encoding": "chunked"}
    assert ask(world_app(), "localhost", "POST", "/rooms", content=b"{}", headers=both).status_code == 411
    assert ask(world_app(), "localhost", "POST", "/rooms/ABCDEF/clock").status_code == 400  # empty, with a length of 0


# 5 The danger button, 18 free sentences, 20 a forgotten room, and "²" ---------------------------------------------------


@pytest.fixture(scope="module")
def service():
    with running() as (http, app):
        yield http, app


def full(room, what="partner"):
    room.calls[what] = (int(time.time()), 10**6)  # the others have used up this second


def test_5_a_danger_is_never_refused_for_being_too_often(service, monkeypatch):
    monkeypatch.setattr("theek.rooms.time.time", lambda now=time.time(): now)  # one long second
    for path, body in (("danger", None), ("answer", {"step": None, "tap": "hazard"})):
        table = Table(*service)
        full(table.room)
        assert table.person("partner", "partner/T1/report").status_code == 429
        answers = [table.person("partner", f"partner/T1/{path}", body).status_code for _ in range(40)]
        assert set(answers) == {200} and table.case.state == "hazard"


def test_18_free_sentences_have_their_own_limit(service, monkeypatch):
    monkeypatch.setattr("theek.rooms.time.time", lambda now=time.time(): now)
    table = Table(*service)
    found = [table.person("partner", "partner/T1/say", {"text": "namaste"}).status_code for _ in range(7)]
    assert found == [200] * 5 + [429] * 2
    assert table.person("partner", "partner/T1/report").status_code == 200  # the buttons still work


def test_20_a_forgotten_room_ends_although_a_dock_reports_and_its_page_is_open(monkeypatch):
    clock = [time.time()]
    monkeypatch.setattr("theek.rooms.time.time", lambda: clock[0])
    rooms = Rooms(Store(":memory:"))
    room = rooms.create("table", 1)
    room.streams = 1  # the page of the dock
    dock, person = (rooms.token(room.code, role) for role in ("dock", "partner"))
    for _ in range(30):
        clock[0] += 60
        rooms.check(dock, ("dock",))
    rooms.check(person, ("partner",))
    clock[0] += 7190
    rooms.check(dock, ("dock",))
    assert rooms.rooms
    clock[0] += 20
    with pytest.raises(Refused, match="no_room"):
        rooms.check(dock, ("dock",))


@pytest.mark.parametrize("tap", ["²", "①", "٣"])
def test_a_tap_that_only_looks_like_a_number_is_a_400(service, tap):
    table = Table(*service)
    assert table.person("partner", "partner/T1/answer", {"step": None, "tap": tap}).status_code == 400


# 19 A port that is taken, 21 --lan ------------------------------------------------------------------------------------


@pytest.fixture
def start(monkeypatch, tmp_path):
    """The start command, with everything recorded that would leave this process."""
    (tmp_path / "static").mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("THEEK_HOST", "")
    seen = {}
    monkeypatch.setattr(cli, "HERE", tmp_path)
    monkeypatch.setattr(cli, "stop", lambda child: None)
    monkeypatch.setattr(cli.signal, "signal", lambda *_: None)
    monkeypatch.setattr(cli.subprocess, "Popen", lambda command, env: seen.update(world=command[2:], env=env))
    monkeypatch.setattr(cli.uvicorn, "run", lambda app, **kw: seen.update(app=app, host=kw["host"], port=kw["port"]))

    def run(*options):
        monkeypatch.setattr(sys, "argv", ["theek", "--no-open", *options])
        cli.main()
        return seen

    return run


@pytest.mark.parametrize("option", ["--port", "--world-port"])
@pytest.mark.parametrize("address", ["127.0.0.1", "::1"])
def test_19_a_port_that_is_taken_is_named_and_nothing_starts(start, option, address):
    with socket.create_server((address, 0), family=socket.AF_INET6 if ":" in address else socket.AF_INET) as other:
        port = str(other.getsockname()[1])
        with pytest.raises(SystemExit, match=f"Port {port} is taken by another program.*{option}"):
            start("--port", "1", "--world-port", "2", option, port)


def test_21_by_default_only_this_computer_is_answered(start):
    seen = start("--port", "1", "--world-port", "2")
    assert seen["host"] == "127.0.0.1" and seen["world"] == ["world", "--port", "2"]
    assert seen["env"]["THEEK_ORIGIN"] == "http://localhost:1,http://127.0.0.1:1"
    assert ask(seen["app"], "192.168.1.7:1", path="/api/health").status_code == 400


def test_21_with_lan_a_phone_can_open_both(start, monkeypatch, capsys):
    monkeypatch.setattr(cli, "lan_address", lambda: "192.168.1.7")
    monkeypatch.setenv("THEEK_HOST", "theek.example")
    seen = start("--port", "1", "--world-port", "2", "--lan")
    assert seen["host"] == "0.0.0.0" and seen["world"] == ["world", "--port", "2", "--host", "0.0.0.0"]  # noqa: S104
    assert seen["env"]["THEEK_ORIGIN"] == "http://localhost:1,http://127.0.0.1:1,http://192.168.1.7:1"
    for name in ("192.168.1.7:1", "theek.example"):
        answer = ask(seen["app"], name, path="/api/health")
        assert answer.json() == {"ok": True, "world": "http://192.168.1.7:2"}
        assert "connect-src 'self' http://192.168.1.7:2;" in answer.headers["content-security-policy"]
        assert ask(world_app(), name).status_code == 200
    said = capsys.readouterr().out
    assert "Theek: http://192.168.1.7:1\n" in said and said.count("Warning") == 1


# 8 Mains is not current -----------------------------------------------------------------------------------------------


def closing_words(shop):
    assert shop.case.state == "watching"
    closed = next(r["text_en"] for r in shop.case.trace if r["kind"] == "closed")
    assert shop.engine.claims("T1", [FIXED]).startswith("all_well")
    return closed, reply(shop.engine.claims("T1", [FIXED]))


def test_8_where_only_mains_was_seen_nobody_says_current():
    shop = Shop()

    def second(n, mains):
        for _ in range(n):
            shop.t += 1
            shop.engine.take([Report("LAP-1", "T1", shop.t, soc=0.5, source="laptop", mains=mains)])
            shop.engine.tick()

    second(5, True)
    second(5, False)
    if shop.step.step.action == "SMELL_HEAT":
        shop.say(NO)
        second(1, False)
    shop.say(DONE)
    second(60, True)
    closed, said = closing_words(shop)
    assert closed.startswith("Power is measured") and said.en.startswith("Power is measured")
    assert "करंट" not in said.hi and said.clips == ()  # no clip says it, so the page shows it
    assert any(r["text_en"].startswith("Power is measured now") for r in shop.case.trace)
    assert not re.search(r"[A-Z]{4,}[_:]", str([r["text_en"] for r in shop.case.trace if r["kind"] == "measured"]))


def test_8_where_current_was_measured_it_says_so():
    shop = Shop().run(4)
    shop.dark = {"T1"}
    shop.run(6)
    shop.dark = set()
    closed, said = closing_words(shop.run(8))
    assert closed.startswith("Current is measured") and "current" in said.en and said.clips == ("case_closed",)


# 15 The trace does not grow by repetition -----------------------------------------------------------------------------


def test_15_the_same_word_is_written_once_a_minute_but_each_answer_and_each_danger_is_kept():
    shop = Shop().run(4)
    shop.engine.report("T1")
    for _ in range(2):  # faster than the engine looks
        shop.engine.claims("T1", [Claim("hazard")], heard="smoke")
        shop.engine.claims("T1", [NO], shop.step.id)
    heard = [r["claim"]["kind"] for r in shop.case.trace if r["kind"] == "heard" and "claim" in r]
    assert heard == ["hazard", "answer", "hazard", "answer"]  # two dangers, and what he tapped to each
    shop.engine.tick()
    n = len(shop.case.trace)
    for _ in range(50):
        shop.say(FIXED, step=None)
        shop.say(Claim("cannot"), step=None)
        shop.engine.report("T1")
    assert len(shop.case.trace) == n + 3
    shop.t += 90
    shop.say(FIXED, step=None)
    assert len(shop.case.trace) == n + 3  # station time has not moved: only reports move it
    shop.engine.clock += 61
    shop.say(FIXED, step=None)
    assert len(shop.case.trace) == n + 4


# 22 The brief of the technician, 23 one battery -----------------------------------------------------------------------


def test_22_the_brief_has_no_codes_and_its_hindi_no_english_word():
    shop = broken_socket()
    case = shop.case
    case.trace[-1]["belief"] = [
        {"cause": "CHARGER_DEAD:2+BATTERY_LOCKED:B-0705", "p": 0.61}, {"cause": "ROW_TRIP:1", "p": 0.2}]
    case.history.failed = [
        Step("REPLUG", ("9",)), Step("REPLUG", ("2",)), Step("POWER_CYCLE", ("2",)), Step("COOL", ("2",)),
        Step("MOVE", ("B-0705", "2")), Step("RESET", ("main",))]
    case.technician = {"state": "sent", "part": "charger", "sent": shop.engine.clock}
    en, hi = brief(case)
    assert "charger dead, socket 2 + battery locked, battery 0705 (61%); row breaker down, row 1 (20%)" in en
    assert "चार्जर खराब है, सॉकेट 2 + बैटरी लॉक है, बैटरी 0705 (61%)" in hi
    assert "battery 0705 moved to socket 2; breaker lifted, main switch" in en and "socket 9" not in en
    assert "बैटरी 0705 सॉकेट 2 में लगाई; ब्रेकर उठाया, मेन स्विच" in hi and "साथ लाएँ: चार्जर" in hi
    assert not re.search("[A-Za-z]", hi) and not re.search("[A-Z]{2}|_|:[0-9]", en)
    assert "No current yet" not in en  # nobody knows yet which battery stands where
    case.out = {2}
    assert "No current yet at socket: 2." in brief(case)[0]


def test_22_every_cause_step_and_part_has_words_in_both_languages():
    for kind in B["name"]:
        assert not re.search("[A-Za-z]", cause_words(f"{kind}:2")[1])
    proving = {a for a, s in catalogue().items() if s["who"] == "partner" and s["evidence"] == "current"} - {"SET_ASIDE"}
    assert set(CURES) == proving  # a battery set aside is never counted as a try that failed
    assert set(B["part"].values()) <= set(PART_HI)


def test_23_one_battery_is_not_batteries():
    assert trace("opened_stopped", n=1, batteries="02") == (
        "One battery stopped charging: 02.", "एक बैटरी में करंट रुक गया: 02।")
    assert trace("opened_stopped", n=2, batteries="02, 03")[0] == "2 batteries stopped charging: 02, 03."
    assert trace("opened_idle", n=1)[0].startswith("One socket has stayed")


# 16 What is uploaded as a recording -----------------------------------------------------------------------------------


def test_16_a_playlist_is_no_recording_and_nothing_it_names_is_opened(tmp_path, monkeypatch):
    pytest.importorskip("av")
    monkeypatch.chdir(tmp_path)
    sound = tmp_path / "secret.wav"
    with wave.open(str(sound), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16_000)
        w.writeframes(b"\1\2" * 16_000)
    assert len(api._samples(sound.read_bytes())) > 15_000  # as a recording it is read
    with socket.create_server(("127.0.0.1", 0)) as other:
        other.settimeout(0.3)
        there = f"http://127.0.0.1:{other.getsockname()[1]}/a"
        for playlist in ("ffconcat version 1.0\nfile 'secret.wav'\n", f"ffconcat version 1.0\nfile '{there}.wav'\n",
                         f"#EXTM3U\n#EXT-X-TARGETDURATION:5\n#EXTINF:5,\n{there}.ts\n#EXT-X-ENDLIST\n"):
            with pytest.raises(Refused, match="bad_request"):
                api._samples(playlist.encode())
        with pytest.raises(TimeoutError):
            other.accept()
