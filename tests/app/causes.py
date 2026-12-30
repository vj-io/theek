"""Every known cause once, over the real parts: the world on 8020 drives the service on 8000, over HTTP only.

    uv run python web/tests/serve.py --no-open      (or `uv run theek`: sixty rooms an hour, so a few runs)
    uv run python tests/app/causes.py [--seed 1] [--only PLUG_LOOSE] [--say]

One city room per cause, all at the same time. The partner is the world's own, honest and obedient. A technician comes
when his time is over, repairs in the world and taps "arrived" and "done". Nothing here decides anything.
"""

import argparse
import json
import threading
import time
from datetime import datetime

import httpx

STATION, CAUSES = "S05", ["GRID_CUT", "LOW_VOLTAGE", "MAIN_TRIP", "ROW_TRIP", "PLUG_LOOSE", "CHARGER_STUCK",
                          "CHARGER_HOT", "CHARGER_DEAD", "BATTERY_LOCKED", "SILENT"]
HEALTHY_S, CAP_S = 600, 8 * 3600  # station time


class Room:
    def __init__(self, http, world, cause, seed, speed):
        self.http, self.world, self.cause = http, world, cause
        made = http.post("/api/rooms", json={"kind": "city", "speed": speed}).raise_for_status().json()
        self.code, self.tokens, self.state, self.truth, self.said = made["code"], made["tokens"], None, {}, {}
        world.post("/rooms", json={"code": self.code, "ingest_token": self.tokens["ingest"], "seed": seed,
                                   "speed": speed, "layout": made["layout"]}).raise_for_status()
        self.over = False
        self.ears = [threading.Thread(target=listen, daemon=True) for listen in (self._live, self._truth)]
        for ear in self.ears:
            ear.start()

    def leave(self):
        """Both streams end before the program does: a thread that still prints then makes Python abort."""
        self.over = True
        for ear in self.ears:
            ear.join(30)  # a quiet stream says something every ten seconds

    def _states(self, client, path, **headers):
        with client.stream("GET", path, headers=headers, timeout=None) as r:
            r.raise_for_status()
            for text in r.iter_lines():
                if self.over:
                    return
                if text.startswith("data: "):
                    yield json.loads(text[6:])

    def _live(self):
        head = {"Authorization": f"Bearer {self.tokens['control']}"}
        for state in self._states(self.http, f"/api/rooms/{self.code}/live", **head):
            self.state = state

    def _truth(self):
        for state in self._states(self.world, f"/rooms/{self.code}/truth"):
            for s in state.get("stations") or ():
                self.truth[s["id"]] = s
            self.said |= {s["n"]: s for s in state.get("said") or ()}

    def tap(self, role, path, body):
        head = {"Authorization": f"Bearer {self.tokens[role]}"}
        return self.http.post(f"/api/rooms/{self.code}/{path}", json=body, headers=head).status_code

    def do(self, path, **body):
        self.world.post(f"/rooms/{self.code}/{path}", json=body).raise_for_status()

    @property
    def now(self):
        return datetime.fromisoformat(self.state["clock"]).timestamp() if self.state and self.state["clock"] else 0.0

    @property
    def case(self):
        return next((c for c in self.state["cases"] if c["station"] == STATION), None)

    def play(self) -> dict:
        while not self.now:
            time.sleep(0.1)
        began = self.now
        while self.now < began + HEALTHY_S:
            time.sleep(0.1)
        early = len(self.state["cases"])
        broke = self.now
        self.do("sabotage", station=STATION, fault=self.cause)
        given, open_, steps, taps, heard, opened, told = {}, None, [], [], set(), None, False
        while self.now < broke + CAP_S:
            time.sleep(0.05)
            case, told = self.case, told or bool(self.truth[STATION]["faults"])
            if not case:
                if self.now > broke + 3600 and self.cause == "SILENT":
                    break
                continue
            opened = opened or self.now
            if case["state"] in ("watching", "human", "hazard"):
                break
            step, visit = case["step"], case["technician"]
            if step and step["id"] != open_ and step["asked_at"]:
                open_ = step["id"]
                given[":".join([step["action"], *step["args"]])] = open_
                steps.append((round((self.now - opened) / 60, 1), ":".join([step["action"], *step["args"]])))
                self.do("robot", on=True, wrong_word=0, obeys=1, station=STATION,
                        step={"action": step["action"], "args": step["args"]})
            for n in sorted(self.said.keys() - heard):
                heard.add(n)
                claim, to = self.said[n]["claim"], given.get(self.said[n]["step"])
                tap = str(claim["socket"] or "shelf") if claim["kind"] == "where" else claim["value"] if claim["kind"] == "answer" else claim["kind"]
                taps.append(self.tap("partner", f"partner/{STATION}/answer", {"step": to, "tap": tap}))
            if visit and visit["state"] == "sent" and visit["eta_min"] == 0:
                steps.append((round((self.now - opened) / 60, 1), f"technician ({visit['part']}) repairs"))
                self.tap("technician", f"technician/{case['id']}", {"event": "arrived"})
                self.do("repair", station=STATION)
                self.tap("technician", f"technician/{case['id']}", {"event": "done"})
                while self.case["technician"]["state"] == "sent":
                    time.sleep(0.05)
        case = self.case
        return {
            "cause": self.cause, "cases_before": early, "in_the_world": told, "end": case["state"] if case else "no case",
            "technician": case["technician"]["state"] if case and case["technician"] else None,
            "opened_after_min": round((opened - broke) / 60, 1) if opened else None,
            "minutes": round((self.now - opened) / 60, 1) if opened else None,
            "top": [(b["cause"], round(b["p"], 2)) for b in case["belief"][:3]] if case else [],
            "steps": steps, "taps_refused": len([t for t in taps if t != 200]), "taps": len(taps),
            "failed": sum("agent failed" in r["text_en"] for c in self.state["cases"] for r in c["trace"]),
            "still_broken": self.truth[STATION]["faults"], "proof": case["proof"] if case else [],
            "trace": [(r["ts"][11:19], r["kind"], r["text_en"]) for r in case["trace"]] if case else [],
        }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--service", default="http://127.0.0.1:8000")
    p.add_argument("--world", default="http://127.0.0.1:8020")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--speed", type=float, default=60)
    p.add_argument("--only", action="append")
    p.add_argument("--say", action="store_true", help="print the whole trace of every case")
    a = p.parse_args()
    limits = httpx.Limits(max_connections=200)
    with httpx.Client(base_url=a.service, timeout=20, limits=limits) as http, \
            httpx.Client(base_url=a.world, timeout=20, limits=limits) as world:
        known = [f["id"] for f in world.get("/faults").json() if not f["sealed"]]
        assert sorted(known) == sorted(CAUSES), known
        found = {}

        def one(cause):
            room = Room(http, world, cause, a.seed, a.speed)
            try:
                found[cause] = room.play()
            finally:
                room.leave()

        games = [threading.Thread(target=one, args=(c,)) for c in a.only or CAUSES]
        for g in games:
            g.start()
        for g in games:
            g.join()
        for cause in a.only or CAUSES:
            r = found[cause]
            trace = r.pop("trace")
            print(json.dumps(r, ensure_ascii=False) + "\n", end="")  # one write: the rooms run side by side
            if a.say:
                print("\n".join(f"    {at} {kind:9} {text}" for at, kind, text in trace))


if __name__ == "__main__":
    main()
