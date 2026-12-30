"""`uv run theek`: start the service, and the simulated world beside it as a separate program.

This is the only file that knows that a world exists. It starts it, stops it, and hands its address to the web pages.
"""

import argparse
import contextlib
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import webbrowser

import uvicorn

from theek.api import HERE, create_app

WORLD_PORT = 8020
EVERYWHERE = "0.0.0.0"  # noqa: S104  only with --lan


def start_world(
    port: int, command: list[str] | None = None, world_port: int = WORLD_PORT, lan: str | None = None
) -> subprocess.Popen[bytes]:
    host = ["--host", EVERYWHERE] if lan else []
    command = command or [sys.executable, "-m", "world", "--port", str(world_port), *host]
    names = ("localhost", "127.0.0.1", *([lan] if lan else []))
    ours = {"THEEK_INGEST_URL": f"http://127.0.0.1:{port}/ingest",
            "THEEK_ORIGIN": ",".join(f"http://{name}:{port}" for name in names)}  # the pages that may call it
    return subprocess.Popen(command, env={**os.environ, **ours})  # noqa: S603


def stop(child: subprocess.Popen[bytes]) -> None:
    child.terminate()
    try:
        child.wait(5)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()


def must_be_free(port: int, option: str) -> None:
    for address in ("127.0.0.1", "::1"):  # a browser takes either for "localhost"
        with contextlib.suppress(OSError), socket.create_connection((address, port), 1):
            sys.exit(f"Port {port} is taken by another program. Stop it, or choose another port with {option}.")


def wait_for(child: subprocess.Popen[bytes], port: int) -> None:
    """The pages need the world from the first press on. If it cannot start, its own message says why."""
    for _ in range(300):
        with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", port), 1):
            return
        if child.poll() is not None:
            break
        time.sleep(0.1)
    sys.exit("The simulated world did not start.")


def lan_address() -> str:
    """The address of this computer in its network. Nothing is sent: UDP only looks up the way out."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
        except OSError:
            sys.exit("--lan: this computer is in no network now.")
        return s.getsockname()[0]


def main() -> None:
    p = argparse.ArgumentParser(description="Theek: from the first sign of a fault to a repair that was measured.")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--no-open", action="store_true", help="do not open the browser")
    p.add_argument("--no-world", action="store_true", help="do not start the simulated world")
    p.add_argument("--world-port", type=int, default=WORLD_PORT)
    p.add_argument("--lan", action="store_true", help="let phones in the same network open the pages")
    a = p.parse_args()
    if not (HERE / "static").is_dir():
        sys.exit("The web pages are not built yet. Run this first: cd web && npm ci && npm run build")
    must_be_free(a.port, "--port")
    if not a.no_world:
        must_be_free(a.world_port, "--world-port")
    lan = lan_address() if a.lan else None
    if lan:  # both programs read it
        os.environ["THEEK_HOST"] = f"{os.environ.get('THEEK_HOST', '')},{lan}"
    address = f"http://{lan or 'localhost'}:{a.port}"
    app = create_app(world=None if a.no_world else f"http://{lan or 'localhost'}:{a.world_port}")
    # uvicorn passes SIGTERM on when it has stopped. By default that ends us before `finally`, and the world stays.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    world = None if a.no_world else start_world(a.port, None, a.world_port, lan)
    print(f"Theek: {address}", flush=True)
    if lan:
        print("Warning: everybody in this network can open rooms. Use --lan only in a network you trust.", flush=True)
    timer = threading.Timer(1.5, webbrowser.open, [address])
    try:
        if world:
            wait_for(world, a.world_port)
        if not a.no_open:
            timer.start()
        uvicorn.run(app, host=EVERYWHERE if lan else "127.0.0.1", port=a.port, log_level="warning", access_log=False,
                    timeout_graceful_shutdown=2)
    finally:
        timer.cancel()  # the port was taken: do not open somebody else's page
        if world:
            stop(world)


if __name__ == "__main__":
    main()
