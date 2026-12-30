import time

from world import World, city


def test_one_station_runs_at_least_2000_times_faster_than_real_time():
    world = World(city(1), 100_001)
    started = time.perf_counter()
    count = 0
    for _ in range(4 * 120):
        world.step(30)
        count += len(world.reports())
        world.drivers()
    speed = 4 * 3600 / (time.perf_counter() - started)
    print(f"\none station: {speed:,.0f} times real time, {count} reports")
    assert count > 10_000
    assert speed > 2000
