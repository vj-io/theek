"""Real brain and ear if they are there, else the stand-ins. The header of every run says which."""

import importlib
import sys
import types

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
try:
    importlib.import_module("theek.words")
    used["words"] = "real"
except ModuleNotFoundError as e:
    if e.name != "theek.words":
        raise
    used["words"] = "stand-in"
    words = types.ModuleType("theek.words")
    for name in ("Said", "catalogue", "say", "phrase", "from_tap", "understand"):
        setattr(words, name, getattr(stand_in, name))
    sys.modules["theek.words"] = words


def pytest_report_header():
    return f"theek.brain: {used['brain']}, theek.words: {used['words']}"
