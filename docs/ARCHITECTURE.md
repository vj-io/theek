# Architecture

How Theek is built and why. The binding interfaces are in [CONTRACTS.md](CONTRACTS.md), the measurements in [EVALUATION.md](EVALUATION.md) and `results/`.

## 1. The whole picture

```mermaid
flowchart LR
  subgraph W["World (port 8020): hidden truth"]
    SHOP["12 stations, chargers, breakers, feeders"]
    HANDS["Hands: the judge, a real plug, or a robot partner"]
  end
  subgraph T["Theek (port 8000): one process"]
    ING["ingest: check, keep the latest"]
    ENG["engine: one loop per room"]
    BR["brain: belief and choice"]
    PER["permit: the gate"]
    DRV["drivers: keep, hold, redirect"]
    ST[("SQLite: cases and trace")]
  end
  REAL["Real laptop on a real charger"]
  P["Partner phone"]
  C["Control room"]
  D["Drivers"]
  TE["Technician"]
  HANDS --> SHOP
  SHOP -- "battery reports only" --> ING
  REAL -- "same report" --> ING
  ING --> ENG
  ENG <--> BR
  ENG --> PER
  ENG --> DRV
  ENG --> ST
  PER --> P
  ENG --> C
  DRV --> D
  PER --> TE
  P -- "tap or words: weak evidence" --> ENG
```

Three decisions shape everything:

1. **The product cannot see the truth.** The simulated shop is a separate program. It sends battery reports, like a fleet would, and nothing else. `src/theek` has no import of it and no address for it, and a test fails if that changes. When Theek names a cause, it has worked it out.
2. **The diagnosis is arithmetic, not a language model.** A model may listen to a free sentence. It never picks a step, never sends one and never closes a case. The same reports give the same decision every time, without a network.
3. **One process, one database file.** A station case is small and a city is a few thousand of them. Section 8 says what changes for a real network. A restart ends the open rooms; the trace in the database stays.

## 2. The agent loop

```mermaid
flowchart TD
  O["Observe: battery reports"] --> B["Believe: probability of every cause, pairs and 'unknown' included"]
  B --> CH["Choose: the step with the lowest expected cost"]
  CH --> G{"Permit: allowed now?"}
  G -- no --> R["Recorded as refused, next best step"]
  R --> CH
  G -- yes --> A["Act: ask, compare neighbours, send a technician, move drivers"]
  A --> M["Measure: did the current of the touched batteries change?"]
  M --> PR{"Every affected socket proven?"}
  PR -- no --> B
  PR -- yes --> WA["Watch for 48 hours"]
  WA -- "charging stops again" --> B
  WA -- "stayed good" --> CL["Closed"]
```

**What it may do alone:** ask the partner for a step of the catalogue, compare stations on the same power line, send and cancel a technician, keep, hold or redirect a driver, verify, start the watch, open a case again.
**What only a person may do:** lift a danger, take a socket out of service, take a case over.
**What nobody may do:** close a case by saying so.

## 3. Belief

Input is one line per battery: charging, weak, none, full, silent. The state is a probability for every cause at every place, for every pair of two causes at once, for "something I do not know" and for "nothing is wrong". For a station of 12 sockets that is about 1,500 combinations, small enough to compute exactly. There is no sampling and no training.

- **Evidence is what a measured action does.** "Push the plug at socket 3" is followed by three reports of the battery there. If its current starts, a loose plug gains, a dead charger loses.
- **Words count as evidence with a known error.** Each partner has a reliability, learned from the times when his word could be compared with the current. A yes or no moves the belief a little and proves nothing.
- **"Unknown" has its own seat.** It wins when no known cause explains the pattern, and the case goes to a technician with the pattern in the brief.
- **Place is learned.** A report does not say which socket a battery is in. The agent asks for a tap, and a measured step confirms it.
- **It learns from proven cases only:** how often each cause occurs, and how often each partner's word was right.

The starting values are in `src/theek/brain/beliefs.yaml` with a reason beside each. They are assumptions. No fault mix of a real network is public.

## 4. Choice

For each allowed step the agent adds up, in minutes of one socket not charging: the time and patience of the partner, the chance that the step repairs something, the sockets that stay dark meanwhile, the drivers on the way, and the price and delay of a technician. It takes the lowest sum. Where stations share a power line, it first waits one minute, because neighbours go dark and come back a little apart. The trace shows the alternatives with their numbers, so a person can disagree with a reason.

## 5. The gate

`src/theek/permit.py` stands between the choice and the partner and does not trust the brain. Whatever is not clearly allowed is refused and recorded.

| Rule | How it is held |
|---|---|
| Only known steps | The catalogue has 17 steps. None opens a cover, touches a wire or bridges anything |
| Smoke question first | No step that touches something goes out before "no" was tapped in this opening of the case |
| Danger stops all | A pressed danger or a hot battery locks the case. Only the control room lifts it |
| A danger that was only heard | Everything stops, and it is asked back once by tap |
| Speech cannot clear a danger | The answer to the smoke question must be a tap |
| An old "no smoke" does not count | It ends after 30 minutes, when a case opens again, and when somebody else had the case |
| One breaker reset per case | A second trip means a technician |
| No breaker in the dark | While the area has no power, no breaker is touched. The choice asks for no other repair either, because none could show a current |

## 6. A case from first sign to close

```mermaid
sequenceDiagram
  participant B as Batteries
  participant T as Theek
  participant P as Partner
  participant D as Drivers
  B->>T: battery 86 had current, now none, three times
  T->>T: opens the case
  T->>D: hold a pair, or go to the next station
  T->>P: Battery 86: tap the number of its socket
  P->>T: 3
  T->>P: Smoke, smell, heat, water? (tap)
  P->>T: No
  T->>P: Push the plug at socket 3
  P->>T: "Theek hai" (it is fine)
  B->>T: battery 86: still no current
  T->>P: Thank you. The current is not flowing yet.
  P->>P: pushes the plug in
  B->>T: battery 86: current, three times
  T->>P: Current is back. All done.
  T->>T: watches for 48 hours, opens again by itself
```

```mermaid
stateDiagram-v2
  [*] --> working: batteries or partner
  working --> waiting_power: area dark
  waiting_power --> working: current returns
  working --> waiting_technician: tools needed, steps used up, or unknown
  waiting_technician --> verifying: technician done
  working --> verifying: current at every affected socket
  verifying --> watching: closing rule met
  verifying --> working: not proven
  watching --> working: charging stops again
  watching --> closed: 48 hours
  working --> hazard: danger
  hazard --> working: control room only
  working --> human: taken over, or no answer
  human --> working: handed back
  human --> watching: closing rule met
  verifying --> hazard: danger
  watching --> hazard: danger
  closed --> [*]
```

**The closing rule.** Every affected socket showed current in three reports in a row since the last step, in a battery with room to charge, and no battery under suspicion is still without current. A full battery draws nothing and therefore proves nothing. The battery must be known to stand in that socket, because its current changed when that socket was touched. Where nobody knows its place, counting can prove it: when all twelve batteries of twelve sockets charge at once, every socket works. A socket that nobody could test is listed as "not proven" and keeps the case open.

## 7. Drivers

A station with three dead sockets is a smaller station, not a closed one. Theek counts what will be full when each driver arrives: full now, plus what the working sockets finish by then, minus pairs already promised. One small integer program then decides for all drivers of the city together, in this order: nobody is stranded, few visits are wasted, few extra kilometres are driven. A driver is told once, and again only if it is worth it.

## 8. Data, load and what changes at network size

| | In this repository | For a real network |
|---|---|---|
| Reports | HTTP in batches of up to 2,000 | The company's own telemetry stream |
| State | In memory, newest report per battery | Same, split by city; a station never needs another city |
| Cases and trace | SQLite, triggers refuse change and deletion of the trace | A server database with the same rule |
| Identity | Signed room links that expire | The company's sign-in |
| Clock | Taken from the reports | Same |

The load test sends one report a minute for 300,000 batteries to one process on one laptop. Its numbers are in `results/load.json`, with the machine beside them.

Reports that are late, impossible or from the future are dropped and counted. If the feed stops, cases stand still instead of guessing: silence is unknown, not a fault.

## 9. Real devices

`tools/laptop_dock.py` reads the laptop's own battery and sends the same report as a swap battery. The page "Make this laptop a socket" does it in Chrome or Edge without installing anything. A browser and a full laptop can tell only that mains power is present, not how many amperes flow. Such a proof is labelled "power measured", never "current measured".

## 10. Speech

Every sentence of the agent exists as a recorded clip in Hindi and English, so the voice works without a network. Incoming speech is optional: a local recogniser turns it into text, fixed rules turn text into one of seven kinds of claim. A language model can listen as a second pair of ears. It may add a danger or read what the rules could not, and may never remove a danger. Taps always work.

## 11. Security

- Every call needs a signed token with room, role and expiry, compared in constant time. A page link carries its token after `#`, so it never reaches a server log.
- Every field has a limit. Bodies, batches, calls per second, open streams and rooms per address are capped.
- The pages load nothing from other hosts. The content security policy allows no inline script. There are no cookies.
- The trace cannot be changed or deleted, by database trigger.
- The simulated world has no login: it is a game board with invented data, and whoever holds a room code may look at it. It does not belong on the open internet beside a real product.
- No personal data: drivers, partners and technicians are invented codes.

## 12. What we would not claim
The shop, the faults and the partners are simulated. The fault mix is invented. A fault that leaves the current normal is not seen. Whether real batteries report often enough for an answer within two minutes depends on the company's telemetry.

Two limits we know from tests: a battery whose clock runs more than two minutes ahead is ignored, so its socket looks empty. And a station of 40 sockets is measured with its normal stock only; with twice as many reporting batteries as sockets, one decision there takes minutes. The product city has 12 sockets a station, where the slowest look took about one second.
