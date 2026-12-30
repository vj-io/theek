"""A healthy station must not open a case. The full measurement: uv run python tests/world/test_healthy.py"""

import sys
from concurrent.futures import ProcessPoolExecutor

from meter import meters, watch
from world import World, city

DAY = 86400


def healthy(seed: int, stations: int, days: float) -> dict:
    world = World(city(stations), seed)
    eyes = meters(world)
    opened = watch(world, eyes, days * DAY)
    return {
        "cases": len(opened),
        "examples": opened[:3],
        "longest": [round(m.longest) for m in eyes.values()],
        **world.score,
    }


def test_healthy_stations_open_no_case_for_a_day():
    runs = [healthy(100_001, 3, 1), healthy(100_002, 3, 1)]
    for run in runs:
        assert run["cases"] == 0, run
        assert max(run["longest"]) < 420  # far from the ten minutes
        assert run["arrived_ok"] > 3 * 60  # the stations really worked: swaps, queues, empty sockets
        assert run["wasted"] <= 0.02 * run["arrived_ok"]
        assert run["stranded"] == 0


if __name__ == "__main__":
    days = float(sys.argv[1]) if len(sys.argv) > 1 else 3
    with ProcessPoolExecutor() as pool:
        runs = list(pool.map(healthy, range(100_001, 100_011), [5] * 10, [days] * 10))
    longest = sorted(x for run in runs for x in run["longest"])
    print(f"50 stations, {days:g} days: {sum(r['cases'] for r in runs)} cases opened", [r["examples"] for r in runs if r["cases"]])
    print(f"longest shortfall per station: median {longest[25]} s, worst {longest[-1]} s")
    print("visits:", {k: round(sum(r[k] for r in runs)) for k in ("arrived_ok", "wasted", "stranded")})
