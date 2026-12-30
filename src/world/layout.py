"""An invented city around Gurugram. Names are plain area words, not addresses of real shops."""

import random

NAMES = (
    "Neem Gali", "Purana Talab", "Naya Mandi", "Bada Chowk", "Railway Phatak", "Khel Maidan",
    "Sabzi Mandi", "Kuan Road", "Peepal Mor", "Dak Ghar Gali", "Doodh Dairy", "Bus Adda",
)  # fmt: skip


def city(stations: int = 12, rows: int = 3, per_row: int = 4) -> dict:
    """The first `stations` shops of the city, three to a feeder. city(3) is one shop with its two feeder siblings,
    city(3, 5, 8) the same with 40 sockets each."""
    rng = random.Random("city")
    rack = [list(range(r * per_row + 1, (r + 1) * per_row + 1)) for r in range(rows)]
    shops = []
    for i in range(stations):
        feeder, place = divmod(i, 3)
        # Feeders lie side by side; the shops of one feeder are about three kilometres apart.
        shops.append(
            {
                "id": f"S{i + 1:02d}",
                "name": NAMES[i % len(NAMES)],
                "lat": round(28.43 + 0.027 * place + rng.uniform(-0.004, 0.004), 5),
                "lon": round(76.99 + 0.031 * feeder + rng.uniform(-0.004, 0.004), 5),
                "sockets": rows * per_row,
                "rows": rack,
                "feeder": f"F{feeder + 1}",
            }
        )
    return {"stations": shops}


def table() -> dict:
    """One shop with four sockets in one row and no feeder."""
    shop = {"id": "T1", "name": "Table", "lat": 28.46, "lon": 77.03, "sockets": 4, "rows": [[1, 2, 3, 4]]}
    return {"stations": [shop | {"feeder": None}]}
