"""Theek and its simulated world behind one public address, for a host that opens only one port.

    PORT=8300 uv run python tools/hosted.py

Both run in this one process. The product still never imports the world: only this file knows them both, as the command
line does on a laptop. The world lies under /world and posts its battery reports to the product's own door.
"""

import os
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import uvicorn
from starlette.applications import Starlette
from starlette.routing import Mount

import world.server
from theek.api import create_app

PORT = int(os.environ.get("PORT", "10000"))
URL = os.environ.get("RENDER_EXTERNAL_URL", f"http://localhost:{PORT}")  # set by Render
os.environ["THEEK_HOST"] = urlsplit(URL).hostname or ""
os.environ["THEEK_INGEST_URL"] = f"http://127.0.0.1:{PORT}/ingest"
world.server.DROP_AFTER = 600  # a shop that nobody watches runs on for ten minutes, not two hours: a free host is small
product, shop = create_app(world=f"{URL}/world"), world.server.create_app()


@asynccontextmanager
async def life(_):
    async with product.router.lifespan_context(product), shop.router.lifespan_context(shop):
        yield


app = Starlette(routes=[Mount("/world", shop), Mount("/", product)], lifespan=life)

if __name__ == "__main__":
    # The host's proxy names the visitor. A forged name only escapes the limit of rooms per hour, not that of all rooms.
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="warning", proxy_headers=True,  # noqa: S104
                forwarded_allow_ips="*")
