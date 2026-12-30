"""Load test of rule 6: many batteries, one report a minute each, over real HTTP into one server process.

    uv run python tests/app/load.py --out results/load.json        300,000 batteries, about six minutes

The server runs in its own process and holds one room with 10,000 stations. This process plays the batteries: each
reports at its own moment of the minute. Then one charging battery in each of 60 stations loses its current. The time
runs from the moment its third reading without current was due (not when it was sent: a slow server would hide its own
delay) until the case stands in the live stream of that station's partner. Every value is simulated; the machine, the
HTTP and the clock are real. A new run keeps the earlier ones of the file under "earlier_runs", also those that failed.
"""

import argparse
import contextlib
import json
import os
import platform
import random
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

PER_STATION = 30
SOCKETS = 12
BATCH = 500
FAULTS = 60


def serve(batteries: int) -> None:
    import asyncio

    import uvicorn

    from theek.api import create_app
    from theek.types import Station

    app = create_app(db=Path(os.environ["LOAD_DB"]))
    rows = ((1, 2, 3, 4), (5, 6, 7, 8), (9, 10, 11, 12))
    stations = [
        Station(f"L{n}", f"Load {n}", 20 + n % 100 / 50, 77 + n // 100 / 50, SOCKETS, rows, f"F{n // 3}")
        for n in range(batteries // PER_STATION)
    ]
    rooms = app.state.rooms
    room = rooms.create("city", 1, stations=stations)

    async def main() -> None:
        config = uvicorn.Config(app, port=0, log_level="warning", access_log=False, timeout_graceful_shutdown=1)
        server = uvicorn.Server(config)
        running = asyncio.create_task(server.serve())
        while not server.started:
            await asyncio.sleep(0.05)
        room.task = asyncio.create_task(room.engine.run())
        tokens = {r: rooms.token(room.code, r) for r in ("ingest", "partner")}
        port = server.servers[0].sockets[0].getsockname()[1]
        print(json.dumps({"port": port, "code": room.code, "tokens": tokens}), flush=True)
        await running

    with contextlib.suppress(KeyboardInterrupt):  # uvicorn raises it again after a clean stop
        asyncio.run(main())
    engine = room.engine
    print(json.dumps({"batteries": len(engine.batteries), "dropped": dict(engine.dropped),
                      "cases": [c.station for c in engine.cases]}), flush=True)


def percentile(values: list[float], p: float) -> float:
    return sorted(values)[min(len(values) - 1, int(p * len(values)))]


def usage(pid: int) -> tuple[float, float]:
    """CPU seconds and MB of a process."""
    cpu, rss = subprocess.run(["ps", "-o", "time=,rss=", "-p", str(pid)], capture_output=True, text=True).stdout.split()
    seconds = 0.0
    for part in cpu.replace("-", ":").split(":"):
        seconds = seconds * 60 + float(part)
    return seconds, int(rss) / 1024


def measure(batteries: int, every: float, faults: int, db: Path) -> dict:
    r = random.Random(1)
    stations = batteries // PER_STATION
    server = subprocess.Popen(
        [sys.executable, __file__, "--serve", "--batteries", str(batteries)], stdout=subprocess.PIPE, text=True,
        env={**os.environ, "LOAD_DB": str(db)},
    )
    try:
        info = json.loads(server.stdout.readline())
        base = f"http://127.0.0.1:{info['port']}"
        head = {k: {"Authorization": f"Bearer {t}"} for k, t in info["tokens"].items()}
        # 12 of 30 charge, 10 are full, 8 wait on the shelf. Each battery has its own moment.
        order = list(range(stations * PER_STATION))
        r.shuffle(order)
        broken = {s * PER_STATION + r.randrange(SOCKETS) for s in r.sample(range(stations), faults)}
        misses: dict[int, int] = dict.fromkeys(broken, 0)
        due_at: dict[int, float] = {}
        seen_at: dict[int, float] = {}
        connected: list[int] = []
        threads: list[threading.Thread] = []

        def start(work, *args) -> None:
            threads.append(threading.Thread(target=work, args=args, daemon=True))
            threads[-1].start()

        def watch(battery: int) -> None:  # ends with its case, or with the server
            with contextlib.suppress(httpx.TransportError), httpx.Client(base_url=base, timeout=None) as http:
                path = f"/api/rooms/{info['code']}/live?station=L{battery // PER_STATION}"
                with http.stream("GET", path, headers=head["partner"]) as stream:
                    assert stream.status_code == 200, stream.status_code
                    connected.append(battery)
                    for text in stream.iter_lines():
                        if text.startswith("data: ") and json.loads(text[6:])["cases"]:
                            seen_at[battery] = time.perf_counter()
                            return

        def body(chunk: list[int], ts: str, failing: bool) -> bytes:
            rows = []
            for b in chunk:
                place = b % PER_STATION
                amps, soc = (10.0, 0.4) if place < SOCKETS else (0.0, 0.97) if place < 22 else (0.0, 0.3)
                if failing and b in broken:
                    amps = 0.0
                rows.append(f'{{"battery":"B-{b}","station":"L{b // PER_STATION}","ts":"{ts}","current_a":{amps},'
                            f'"voltage_v":51.2,"soc":{soc},"temp_c":31.5,"source":"sim","mains":null}}')
            return ('{"reports":[' + ",".join(rows) + '],"drivers":[]}').encode()

        batches = [order[i : i + BATCH] for i in range(0, len(order), BATCH)]
        gap = every / len(batches)
        speed = 60 / every
        posts, late, busy, accepted, sent = [], [], [], 0, 0
        begin, wall = time.perf_counter(), time.time()
        fail_from = None  # the first full round after every watcher is connected
        cpu0 = (0.0, 0.0)

        def connect() -> None:
            for b in sorted(broken):
                start(watch, b)
                time.sleep(0.05)

        with httpx.Client(base_url=base, timeout=30) as http:
            n = 0
            while len(due_at) < faults or n % len(batches):
                due = begin + n * gap
                time.sleep(max(0.0, due - time.perf_counter()))
                if n == len(batches):
                    cpu0 = (usage(server.pid)[0], time.perf_counter())
                    start(connect)
                if fail_from is None and n > len(batches) and n % len(batches) == 0 and len(connected) == faults:
                    fail_from = n
                chunk, failing = batches[n % len(batches)], fail_from is not None
                now = datetime.fromtimestamp(wall + n * gap * speed, UTC).isoformat()
                data = body(chunk, now, failing)
                t = time.perf_counter()
                for b in broken.intersection(chunk) if failing else ():
                    misses[b] += 1
                    if misses[b] == 3:
                        due_at[b] = due
                answer = http.post("/ingest", content=data, headers=head["ingest"])
                posts.append(time.perf_counter() - t)
                late.append(t - due)
                busy.append(os.getloadavg()[0])
                accepted += answer.json().get("accepted", 0)
                sent += len(chunk)
                n += 1
        took = time.perf_counter() - begin
        end = time.perf_counter() + 10
        while len(seen_at) < faults and time.perf_counter() < end:
            time.sleep(0.05)
        cpu, mb = usage(server.pid)
        share = (cpu - cpu0[0]) / (time.perf_counter() - cpu0[1])
        server.send_signal(signal.SIGINT)
        final = json.loads(server.stdout.readline())
    finally:
        if server.poll() is None:
            server.terminate()
        server.wait(20)
        for thread in threads:  # `connect` is the first, so the list is complete when its turn is over
            thread.join(10)
    delay = [seen_at[b] - due_at[b] for b in seen_at if b in due_at]
    guilty = {f"L{b // PER_STATION}" for b in broken}
    return {
        "batteries": final["batteries"], "stations": stations, "report_every_s": every,
        "reports_per_s": round(sent / took), "seconds": round(took), "sent": sent, "accepted": accepted,
        "faults": faults, "cases_seen": len(delay), "cases_without_fault": len(set(final["cases"]) - guilty),
        "third_reading_to_open_case_s": {
            "p50": round(statistics.median(delay), 3), "p95": round(percentile(delay, 0.95), 3), "max": round(max(delay), 3),
        } if delay else None,
        "post_ms": {"p50": round(1000 * statistics.median(posts)), "p95": round(1000 * percentile(posts, 0.95)),
                    "max": round(1000 * max(posts))},
        "feeder_behind_s_max": {"first_round": round(max(late[: len(batches)]), 2),
                                "later": round(max(late[len(batches) :]), 2)},
        "server_cpu_share_of_one_core": round(share, 2), "server_mb": round(mb), "server_processes": 1,
        "load_average_of_the_machine": {"start": round(busy[0], 1), "max": round(max(busy), 1)},
    }


def machine() -> dict:
    def read(*command: str) -> str:
        return subprocess.run(command, capture_output=True, text=True, cwd=Path(__file__).parent).stdout.strip()

    cpu = read("sysctl", "-n", "machdep.cpu.brand_string") if sys.platform == "darwin" else platform.processor()
    return {
        "machine": f"{cpu}, {os.cpu_count()} threads, {platform.system()} {platform.release()}",
        "python": platform.python_version(),
        "commit": read("git", "rev-parse", "HEAD"), "uncommitted_changes": bool(read("git", "status", "--porcelain", "--", "../../src")),
        "command": "uv run python " + " ".join(["tests/app/load.py", *sys.argv[1:]]),
        "measured": datetime.now(UTC).isoformat(timespec="seconds"),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--serve", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--batteries", type=int, default=300_000)
    p.add_argument("--every", type=float, default=60, help="real seconds between two reports of a battery")
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    if a.serve:
        serve(a.batteries)
    else:
        about = machine()
        with tempfile.TemporaryDirectory() as folder:
            found = {"what": "Simulated batteries, real HTTP, one server process on this machine",
                     **measure(a.batteries, a.every, FAULTS, Path(folder) / "load.db"), **about}
        print(json.dumps(found, indent=1))
        if a.out:
            a.out.parent.mkdir(exist_ok=True)
            if a.out.exists():
                last = json.loads(a.out.read_text())
                found["earlier_runs"] = [*last.pop("earlier_runs", []), last]
            a.out.write_text(json.dumps(found, indent=1) + "\n")
