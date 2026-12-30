"""`uv run theek` for the page tests: the real service and the real world. Every test makes a room, so no limit on rooms.

THEEK_PORT and THEEK_WORLD_PORT move both to other ports.
"""

import os
import sys

from theek import cli, rooms

rooms.MAX_ROOMS = rooms.ROOMS_PER_HOUR = 10_000
WORLD = "import runpy, world.server; world.server.MAX_ROOMS = 10_000; runpy.run_module('world', run_name='__main__')"
start_world = cli.start_world
cli.start_world = lambda port, _, world_port, lan: start_world(
    port, [sys.executable, "-c", WORLD, "--port", str(world_port)], world_port, lan
)
os.environ["THEEK_HOST"] = "theek.test"  # a second name, as a phone in the network has one for this computer
sys.argv += ["--port", os.environ.get("THEEK_PORT", "8000"), "--world-port", os.environ.get("THEEK_WORLD_PORT", "8020")]
cli.main()
