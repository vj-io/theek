# Spec: the world (`src/world/`)

A separate program that owns the truth. Nothing here may be imported by `src/theek`. The person who writes the diagnosis does not read this file.

## Physics, simple but honest
- Supply chain per socket: feeder, main breaker, row breaker, wire, charger, plug, battery. Current flows only when every link is good.
- Battery: 48 V class, 2 kWh, charge rate 25 A up to 80 percent, then falling in a straight line to 2.5 A at 95 percent, zero when full. Voltage from a plain curve of charge plus current times resistance. Temperature follows current and the room (30 to 42 degrees by hour).
- Reports every 30 s of station time per battery, with a random phase, noise of 2 percent on current, one report in 200 lost, delay up to 10 s. A silent battery sends nothing and is otherwise fine. The report never carries the socket.
- 20 to 24 batteries per station, 12 sockets. Queue, charging and shelf: a free socket gets the emptiest waiting battery from the partner after a minute or two; full ones go to the shelf.
- City: 12 stations around Gurugram on 4 feeders, invented names that are plain area words, not real station addresses. Drivers appear at a rate that keeps a healthy city in balance, drive, head for a station, take 1 or 2 full batteries and leave empties. Range left falls with distance. A driver obeys a message with probability `obeys`. A driver with no range left before a full battery is stranded; an arrival at an empty shelf is a wasted visit.

## Faults
Every cause of `docs/CONTRACTS.md` section 4, with your own numbers for how they behave: how often a replug cures a loose plug, whether a tripped breaker trips again because of a bad charger, how hot chargers derate. Add **at least four sealed faults** that are not on the list and that a real shop could have (for example a wire that rats have cut behind a breaker that stands up, a charger that stops after three minutes, sockets whose row in the register is wrong). List them only in `src/world/SEALED.md` and in `GET /faults` with `sealed: true`. Your message to the lead may describe them; the documents in `docs/` may not.

Three mixes for the evaluation, in `src/world/mixes.yaml`: `mixed`, `power` (70 percent feeder, voltage and breaker), `hardware`. Each contains 8 percent sealed faults and 12 percent double faults. They are invented; the file says so.

## The partner robot
Does what a step says after a human delay (20 to 90 s), answers questions with what an honest eye sees, and gives the wrong word with probability `wrong_word`. It may say "theek hai" when nothing was done. It never does something it was not asked to do.

## Interfaces
Section 8 of `docs/CONTRACTS.md`, both as a small FastAPI program (`python -m world`) and as the library named there. At most 50 rooms; a room without a viewer for ten minutes pauses. The library must run at least 2,000 times faster than real time for one station, because the evaluation runs thousands of cases.
