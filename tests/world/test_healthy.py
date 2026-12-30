"""A healthy station must not open a case. The full measurement:

uv run python tests/world/test_healthy.py        50 stations of 12 sockets, 3 days
uv run python tests/world/test_healthy.py 5 8    the same with 40 sockets in 5 rows
"""

import sys
from concurrent.futures import ProcessPoolExecutor

from meter import meters, watch

from world import World, city

DAY = 86400


def healthy(seed: int, stations: int, days: float, rows: int = 3, per_row: int = 4) -> dict:
    world = World(city(stations, rows, per_row), seed)
    eyes = meters(world)
    opened = watch(world, eyes, days * DAY)
    return {
        "cases": len(opened),
        "examples": opened[:3],
        "longest": [round(m.longest) for m in eyes.values()],
        **world.score,
    }


def test_healthy_stations_open_no_case_for_a_day():
    run = healthy(100_001, 3, 1)
    assert run["cases"] == 0, run
    assert max(run["longest"]) < 420  # far from the ten minutes
    assert run["arrived_ok"] > 3 * 60  # the stations really worked
    assert run["wasted"] == run["stranded"] == 0


def test_a_station_of_40_sockets_stays_healthy_too():
    run = healthy(100_003, 3, 0.25, rows=5, per_row=8)
    assert run["cases"] == 0, run
    assert run["arrived_ok"] > 3 * 50 and run["wasted"] == run["stranded"] == 0


def test_a_repaired_station_with_a_long_queue_opens_no_new_case():
    world = World(city(3, 5, 8), 100_004)
    world.sabotage("S01", "SEALED_METER")
    world.step(3 * 3600)
    world.repair("S01")
    world.step(300)
    world.reports()
    st = world.stations["S01"]
    assert sum(b.socket is None and b.soc < 0.95 for b in st.batteries.values()) > 10  # the queue is there
    assert watch(world, meters(world), 6 * 3600) == []


if __name__ == "__main__":
    rows, per_row = (int(x) for x in sys.argv[1:3]) if len(sys.argv) > 2 else (3, 4)
    days = 3
    with ProcessPoolExecutor() as pool:
        runs = list(pool.map(healthy, range(100_001, 100_011), [5] * 10, [days] * 10, [rows] * 10, [per_row] * 10))
    longest = sorted(x for run in runs for x in run["longest"])
    print(
        f"50 stations, {rows * per_row} sockets each, {days} days: {sum(r['cases'] for r in runs)} cases opened",
        [r["examples"] for r in runs if r["cases"]],
    )
    print(f"longest shortfall per station: median {longest[25]} s, worst {longest[-1]} s")
    print("visits:", {k: round(sum(r[k] for r in runs)) for k in ("arrived_ok", "wasted", "stranded")})
