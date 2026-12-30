"""Make this laptop a socket: read its own battery once a second and send it to a Theek table room.

    python3 tools/laptop_dock.py --selftest            show what this laptop reports; pull the plug and watch
    python3 tools/laptop_dock.py LINK                  LINK is the dock link shown on the page "This laptop is a socket"

Standard library only. macOS (ioreg) and Linux (/sys/class/power_supply). Nothing but the battery is read,
and it is sent only to the address in LINK.
"""

import argparse
import json
import plistlib
import subprocess
import sys
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


def signed(n: int) -> int:
    """macOS reports a negative current as a 64-bit unsigned number in some versions."""
    return n - 2**64 if n >= 2**63 else n


def read_mac() -> dict:
    out = subprocess.run(["/usr/sbin/ioreg", "-rn", "AppleSmartBattery", "-a"], capture_output=True, check=True).stdout
    if not out.strip():
        raise SystemExit("This computer has no battery.")
    b = plistlib.loads(out)[0]
    return {
        "mains": bool(b["ExternalConnected"]),
        "current_a": signed(b["InstantAmperage"]) / 1000,
        "voltage_v": b["Voltage"] / 1000,
        "soc": min(1.0, b["AppleRawCurrentCapacity"] / b["AppleRawMaxCapacity"]),
        "temp_c": round(b["Temperature"] / 10 - 273.15, 1) if b["Temperature"] > 2000 else None,
    }


def read_linux(root: Path = Path("/sys/class/power_supply")) -> dict:
    def get(d: Path, name: str) -> str | None:
        return (d / name).read_text().strip() if (d / name).exists() else None

    supplies = list(root.iterdir()) if root.exists() else []
    batteries = [d for d in supplies if get(d, "type") == "Battery" and get(d, "scope") != "Device"]
    if not batteries:
        raise SystemExit("This computer has no battery.")
    b = batteries[0]
    volts = int(get(b, "voltage_now") or 0) / 1e6
    amps = get(b, "current_now")
    if amps is None and get(b, "power_now") and volts:
        amps = int(get(b, "power_now") or 0) / volts
    sign = -1 if get(b, "status") == "Discharging" else 1
    return {
        "mains": any(get(d, "online") == "1" for d in supplies if get(d, "type") in ("Mains", "USB")),
        "current_a": None if amps is None else sign * abs(float(amps)) / 1e6,
        "voltage_v": volts or None,
        "soc": int(get(b, "capacity") or 0) / 100,
        "temp_c": None,
    }


def read() -> dict:
    if sys.platform == "darwin":
        return read_mac()
    if sys.platform.startswith("linux"):
        return read_linux()
    raise SystemExit("Only macOS and Linux. On Windows open the dock page in Chrome or Edge instead.")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("link", nargs="?")
    p.add_argument("--selftest", action="store_true")
    p.add_argument("--seconds", type=float, default=0, help="stop after this time; 0 runs until Ctrl-C")
    a = p.parse_args()
    if not a.link and not a.selftest:
        p.error("give the dock link, or --selftest")
    url = headers = station = battery = None
    if a.link:
        parts = urlsplit(a.link)  # http://host/#/dock?station=S&battery=B-1&token=...
        q = parse_qs(parts.fragment.partition("?")[2])
        station, battery, token = (q[k][0] for k in ("station", "battery", "token"))
        url = f"{parts.scheme}://{parts.netloc}/ingest"
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    start, last = time.monotonic(), None
    while not a.seconds or time.monotonic() - start < a.seconds:
        r = read()
        now = datetime.now(UTC).isoformat(timespec="milliseconds")
        if r["mains"] != last:
            word = "present" if r["mains"] else "GONE"
            print(f"{now}  mains {word}  {r['current_a']} A  charge {r['soc']:.0%}", flush=True)
            last = r["mains"]
        if url:
            report = {"battery": battery, "station": station, "ts": now, "source": "laptop", **r}
            req = urllib.request.Request(url, json.dumps({"reports": [report], "drivers": []}).encode(), headers)  # noqa: S310
            try:
                urllib.request.urlopen(req, timeout=3).close()  # noqa: S310
            except OSError as e:
                print(f"{now}  not sent: {e}", file=sys.stderr, flush=True)
        time.sleep(1)


if __name__ == "__main__":
    main()
