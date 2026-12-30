"""`uv run theek`: start the service, and the simulated world beside it as a separate program.

This is the only file that knows that a world exists. It starts it, stops it, and hands its address to the web pages.
"""

import argparse
import os
import signal
import subprocess
import sys
import threading
import webbrowser

import uvicorn

from theek.api import HERE, create_app

WORLD_PORT = 8020


def start_world(port: int, command: list[str] | None = None) -> subprocess.Popen[bytes]:
    command = command or [sys.executable, "-m", "world", "--port", str(WORLD_PORT)]
    ours = {"THEEK_INGEST_URL": f"http://127.0.0.1:{port}/ingest",
            "THEEK_ORIGIN": f"http://localhost:{port},http://127.0.0.1:{port}"}  # the pages that may call it
    return subprocess.Popen(command, env={**os.environ, **ours})  # noqa: S603


def stop(child: subprocess.Popen[bytes]) -> None:
    child.terminate()
    try:
        child.wait(5)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()


def main() -> None:
    p = argparse.ArgumentParser(description="Theek: from the first sign of a fault to a repair that was measured.")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--no-open", action="store_true", help="do not open the browser")
    p.add_argument("--no-world", action="store_true", help="do not start the simulated world")
    a = p.parse_args()
    if not (HERE / "static").is_dir():
        sys.exit("The web pages are not built yet. Run this first: cd web && npm ci && npm run build")
    address = f"http://localhost:{a.port}"
    app = create_app(world=None if a.no_world else f"http://localhost:{WORLD_PORT}")
    # uvicorn passes SIGTERM on when it has stopped. By default that ends us before `finally`, and the world stays.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    world = None if a.no_world else start_world(a.port)
    print(f"Theek: {address}", flush=True)
    timer = threading.Timer(1.5, webbrowser.open, [address])
    if not a.no_open:
        timer.start()
    try:
        uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning", access_log=False,
                    timeout_graceful_shutdown=2)
    finally:
        timer.cancel()  # the port was taken: do not open somebody else's page
        if world:
            stop(world)


if __name__ == "__main__":
    main()
