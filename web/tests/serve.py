"""`uv run theek` for the page tests: the real service and the real world. Every test makes a room, so no limit on rooms."""

from theek import cli, rooms

rooms.MAX_ROOMS = rooms.ROOMS_PER_HOUR = 10_000
cli.main()
