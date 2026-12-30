"""The brain: from battery reports and words to a belief, and from a belief to the next step. Pure functions.

One case, in the order of the calls:
    b = see(start(station), readings, stopped, siblings)
    step = choose(b, line(station, last_three_readings_of_each), history, catalogue).step
    b = transition(b, step), then hear(b, claim, reliability, step) for a word and see(b, readings) for current
    done = proven(proof(affected(b), readings_since, b.places, station.sockets), line_now, suspects(b))
    b = transition(b, Step("CLOSE")); if charging stops again: transition(b, Step("REOPEN")), then see() as above
"""

from theek.brain.belief import (
    AREA,
    Belief,
    Prior,
    Reliability,
    affected,
    first_prior,
    hear,
    hear_outcome,
    learn,
    learn_partner,
    see,
    start,
    suspects,
    top,
    transition,
)
from theek.brain.choice import choose, fixed, part_for
from theek.brain.readings import Place, line, proof, proven, read

__all__ = [
    "AREA",
    "Belief",
    "Place",
    "Prior",
    "Reliability",
    "affected",
    "choose",
    "first_prior",
    "fixed",
    "hear",
    "hear_outcome",
    "learn",
    "learn_partner",
    "line",
    "part_for",
    "proof",
    "proven",
    "read",
    "see",
    "start",
    "suspects",
    "top",
    "transition",
]
