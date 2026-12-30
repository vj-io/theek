"""python -m world --port 8020"""

import argparse

import uvicorn

from world.server import create_app

parser = argparse.ArgumentParser(prog="world", description="The hidden world of Theek")
parser.add_argument("--host", default="127.0.0.1")
parser.add_argument("--port", type=int, default=8020)
args = parser.parse_args()
uvicorn.run(create_app(), host=args.host, port=args.port)
