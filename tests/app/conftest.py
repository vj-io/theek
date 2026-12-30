"""The real brain if it is there, else the stand-in. The header of every run says which."""

import importlib
import os

import stand_in  # tests/app is on the path: pytest puts the folder of a conftest there

BRAIN = ("read", "line", "start", "see", "hear", "transition", "choose", "proof", "proven", "learn", "learn_partner", "top")
used = {}
for name in ("THEEK_LLM_KEY", "THEEK_LLM"):  # no test here asks a real model
    os.environ.pop(name, None)

brain = importlib.import_module("theek.brain")
if all(hasattr(brain, name) for name in BRAIN):
    used["brain"] = "real"
else:
    used["brain"] = "stand-in"
    for name in BRAIN:
        setattr(brain, name, getattr(stand_in, name))


def pytest_report_header():
    return f"theek.brain: {used['brain']}"
