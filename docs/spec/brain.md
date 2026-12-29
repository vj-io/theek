# Spec: the brain (`src/theek/brain/`)

Pure functions and small dataclasses. No clock, no database, no network, no import from `world`. Everything takes time and data as arguments, so that a test and the evaluation use the same code as the product.

## Inputs you may use
`docs/CONTRACTS.md`, section 1 (layout), 3, 4, 5 and 6. You must not open `src/world/` or `docs/spec/world.md`: the evaluation is honest only if the beliefs are written without seeing the truth's tables. Write your probabilities from reasoning, put them in `beliefs.yaml` with a short reason each, and accept that they are wrong in places.

## Belief
- Hypotheses: every single cause of section 4 for this station, every compatible pair, `NONE`, `UNKNOWN`. Exact enumeration with numpy; about 1,500 states for 12 sockets.
- **Socket of a battery** is not known at first. Hold a map battery to socket with its source: `told` (a tap) or `measured` (its current changed when that socket was touched). Before a battery's socket is known, its reading still speaks about station-wide and count-level causes: use the counts (how many draw out of how many want), do not guess a place.
- **Waiting batteries.** A station holds more batteries than sockets. `none` on a battery whose socket is unknown may mean that it stands on the shelf. A battery that was charging and stopped is much stronger evidence than one that never charged. With a single row there is no row breaker.
- Evidence from current: the likelihood of each reading given whether the path to that battery is intact, with an error rate. `full` and `silent` carry no weight. `UNKNOWN` gives every reading a flat likelihood, so that it wins only when nothing else fits.
- Evidence from words: likelihood mixed with the partner's error rate. That rate is a Beta belief per station, updated only when a measurement later shows whether he was right.
- Steps change the world: `transition(belief, step)`. A replug cures a loose plug with some probability, a reset cures a trip or it trips again, moving a battery changes the map. Then readings update it.
- Sibling stations on the same feeder: many dark at once speaks for `GRID_CUT`, normal ones speak against it.

## Choice
Expected cost in minutes of lost charging: `minutes of the step x sockets not working`, plus a visit (`visit_minutes`, `visit_cost` in `beliefs.yaml`), plus a small effort price per request to the partner. The value of a belief is the expected cost of the best plain sequence of repairs sorted by probability over cost, followed by a technician. A check is worth its cost if the expected value after it is lower. This is the decision-theoretic troubleshooting of Heckerman, Breese and Rommelse (1995); say so in the code.
Return every option with its cost, not only the winner. Rules above the arithmetic: `SMELL_HEAT` before the first touch; never a step whose `needs`, `max_times` or `forbidden_when` fails; a measured step beats a spoken one at equal cost; `DISPATCH` in parallel as soon as its expected saving exceeds the visit; `UNKNOWN` above one half means `DISPATCH` with "unknown" in the brief.

## Functions
```python
read(report, now, rate) -> Reading                     # section 3
line(layout_station, readings) -> Line                 # section 3, with the shortfall
start(layout_station, prior) -> Belief
see(belief, readings, stopped, siblings) -> Belief      # stopped: batteries that fell from charging to none or weak
hear(belief, claim, reliability) -> Belief
transition(belief, step) -> Belief
choose(belief, line, history, catalogue, costs) -> Choice(step, options, why_en, why_hi)
proof(affected, readings_since, socket_map) -> list[Proof]; proven(...) -> bool
learn(prior, verified_cause) -> Prior; learn_partner(reliability, was_right) -> Reliability
top(belief, n) -> [(cause, p)]
```

The shared types are in `src/theek/types.py`; import them, do not redefine them.

## Must be true, each with a test that fails if the rule is removed
1. A station whose batteries are all full never has a shortfall, and a full battery never proves a socket.
2. No sequence of words alone, however long, makes `proven` true.
3. With perfect readings and no errors every single cause and at least 90 percent of the sampled pairs end with the right cause on top after the brain's own steps.
4. A pattern that no known cause explains raises `UNKNOWN`; it does not raise a random known cause above 0.8.
5. A breaker is reset at most once per case; after a second trip the step is `DISPATCH`.
6. Belief sums to one, never holds a negative, and does not depend on the order in which the same readings arrive.
7. One full choice for a 12-socket station takes under 50 milliseconds.
