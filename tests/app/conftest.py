"""The real brain if it is there, else the stand-in. The header of every run says which."""

import importlib

import stand_in  # tests/app is on the path: pytest puts the folder of a conftest there

BRAIN = ("read", "line", "start", "see", "hear", "transition", "choose", "proof", "proven", "learn", "learn_partner", "top")
used = {}

brain = importlib.import_module("theek.brain")
if all(hasattr(brain, name) for name in BRAIN):
    used["brain"] = "real"
else:
    used["brain"] = "stand-in"
    for name in BRAIN:
        setattr(brain, name, getattr(stand_in, name))


def pytest_report_header():
    return f"theek.brain: {used['brain']}"
