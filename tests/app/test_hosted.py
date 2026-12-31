"""The version for a host with one port: product and world answer behind one address, and the shop's reports arrive."""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

HOSTED = Path(__file__).parents[2] / "tools/hosted.py"


def test_one_address_serves_both_and_the_batteries_report(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    url = f"http://localhost:{port}"
    env = {k: v for k, v in os.environ.items() if k != "RENDER_EXTERNAL_URL"} | {"PORT": str(port)}
    child = subprocess.Popen([sys.executable, str(HOSTED)], env=env, cwd=tmp_path)
    try:
        with httpx.Client(base_url=url, trust_env=False, timeout=5) as c:
            for _ in range(150):
                try:
                    health = c.get("/api/health").json()
                    break
                except httpx.TransportError:
                    time.sleep(0.2)
            assert health == {"ok": True, "world": f"{url}/world"}
            assert c.get("/").headers["content-type"].startswith("text/html")
            for door in ("/api/health", "/world/health"):
                assert c.get(door, headers={"Host": "evil.example"}).status_code == 400
            room = c.post("/api/rooms", json={"kind": "city", "speed": 60}).json()
            shop = {"code": room["code"], "ingest_token": room["tokens"]["ingest"], "seed": 86, "speed": 60}
            assert c.post("/world/rooms", json=shop | {"layout": room["layout"]}).status_code == 200
            with c.stream("GET", f"/world/rooms/{room['code']}/truth") as truth:
                heard = (json.loads(x[5:])["ingest"] for x in truth.iter_lines() if x.startswith("data:"))
                assert any(state == "ok" for state, _ in zip(heard, range(40), strict=False))
    finally:
        child.terminate()
        child.wait(10)
