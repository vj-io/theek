# Theek

**"ठीक है" (theek hai, "it is fine") is not a measurement.**

Theek takes a battery-swap station from the first sign of a fault to a repair that has been *measured*. The batteries report the fault, a shopkeeper is guided through one safe step at a time, and nobody can close the case by saying that it works. Only current can.

HackSmart 2.0, statement 3: *Station Back in Service*.

![The partner says "theek hai", the needle stays at zero and the case stays open](docs/images/the-lie.png)

[Open it in the browser](https://theek-0427.onrender.com) · [Film, 92 seconds](https://youtu.be/0rJwLLdjjw8) · [Slides](docs/slides/theek-pitch.pdf) · [How it was measured](docs/EVALUATION.md) · [Architecture](docs/ARCHITECTURE.md) · [Requirements](docs/PRD.md)

## Try it

**Without installing anything:** https://theek-0427.onrender.com. It is a small free server that sleeps when nobody uses it, so the first page can take about a minute. Everybody gets a shop of their own.

**On your own computer:** you need [uv](https://docs.astral.sh/uv/) and a browser. No Node, no account, no key. After the first install it works without a network.

```bash
git clone https://github.com/vj-io/theek && cd theek && uv run theek
```

The browser opens on http://localhost:8000. Here or there, press **Break a station**, then:

1. Drop the main lever. Nobody calls: the batteries open the case.
2. When the phone asks you to help, do nothing and press **"Theek hai"**. Watch the needle.
3. Do what the phone asks: say that nothing smokes, lift the lever. The needle swings up, and that closes the case.

Then pull a plug, hide a fault from the drawer, or two at once, or one that Theek was never told about.

Want a real phone beside it? `uv run theek --lan` opens the same pages to your own network and shows a code to scan. Use it only in a network you trust.

**Your laptop can be a socket.** Open the same page in Google Chrome or Edge on a laptop, press **Make this laptop a socket**, and pull your charger out. A real battery goes through the same code.

## What it does

| The statement asks | Theek |
|---|---|
| Work out what is likely wrong | Batteries that had current and lost it open the case. It keeps a probability for every cause, for two causes at once and for "something I do not know", and compares stations on the same power line |
| Guide the partner through safe checks | One step at a time, in Hindi and English, spoken and written, from a fixed list of 17. It reads the result from the batteries, not from the answer |
| Bring in a technician when needed | When tools are needed, when nothing fits, or while safe steps go on. The brief names the likely part and what was tried. If the station recovers first, the visit is cancelled |
| Limit the impact on drivers | Three dead sockets make a smaller station, not a dead one. Every driver on the way is kept, held a pair, or sent elsewhere before arriving |
| Confirm that the station works | Current at every affected socket, in a battery with room to charge, three reports in a row. Then it is watched for 48 hours and opens again by itself |

**Safety is code, not a prompt.** No step opens a cover, touches a wire or resets a breaker twice. The question about smoke and smell comes first and must be answered by tap. A danger stops everything until a person in the control room lifts it.

**The decisions use no language model.** They are arithmetic, the same every time, and work without a network. A model is optional and only listens: it may hear a danger that the rules missed, and it can never clear one or close a case.

## Does it work?

Everything here is **simulated**. The stations, the partner and the faults are invented; they are not Battery Smart data. The test world and the diagnosis were written by different authors, the product cannot see the world's truth (a test enforces it), and the rule for the comparison was committed before the run.

**One difference only.** Same faults, same inference, same order of steps. One agent believes what the partner says about a step, the other reads the battery's current.

| One partner answer in ten is wrong | Partner's word | Measured current | Difference (95 % interval) |
|---|---|---|---|
| Right cause found, mixed faults | 56 % | **68 %** | +13 points (9 to 17) |
| Right cause found, mostly power faults | 68 % | **77 %** | +8 points (5 to 11) |
| Right cause found, mostly hardware faults | 54 % | **66 %** | +12 points (8 to 15) |
| Closed while a socket was still dead, mixed faults | 20 % | **2 %** | −17 points (−21 to −14) |
| Closed while a socket was still dead, mostly power faults | 12 % | **1 %** | −10 points (−13 to −8) |
| Closed while a socket was still dead, mostly hardware faults | 24 % | **2 %** | −22 points (−26 to −18) |

500 simulated cases for each fault mix; numbers are rounded one by one. The current is better in all three mixes and at every error rate we tried, from 0 to 30 percent. Was the word only badly tuned? A third agent is told how reliable this partner really is, which no shop knows. Against that one the gain is still 8, 7 and 9 points.

The full product also chooses its own steps and sends a technician meanwhile. With mixed faults it lost 335 (after the fix 337) socket-minutes per case, a paper checklist 455, a technician every time 535.

**Where it is weak**

- **Our own test caught a safety gap.** The product sent 13 steps, in 10 of 1,474 cases, on a "no smoke" from before a technician's visit, and 6 more in 4 of 294 cases of a station with 40 sockets. That broke our rule. It is repaired, and all these cases run again gave 0. Both results are published.
- **One case in three ends with the wrong cause.** With mixed faults Theek is right in 68 (after the fix 69) percent. The case still closes on current only.
- **It takes longer to be sure:** 26 minutes to the right cause. The paper checklist names one after 3.2 minutes and is right in 39 percent.
- **It rarely says "I do not know".** At the end of 120 cases with a fault that it was never told about, it said so in 4. In the others it named the known cause that fitted best.
- **About 2 in 100 cases were still closed while a socket was dead.** With a technician every time it was none.

**Drivers.** 100 simulated power cuts of three hours on a whole line. Trips to a station that could not help, per power cut: 11 if nobody is told, 6 if everybody is sent elsewhere, 0.8 with Theek. Theek kept as many swaps at the stations as telling nobody (36), and sending everybody away kept 11. Extra distance fell from 31 km to 14 km. When only one station fails, the gain is small: 2.3 wasted trips without a word, 0.2 with Theek, and sending everybody away does as well on trips (0.1) but keeps 3 swaps instead of 12.

**Hearing danger.** On 252 typed sentences that the rules had never seen, the rules alone missed 14 of 96 dangers, about one in seven, and raised 31 false alarms in 156 harmless sentences. With a language model listening beside them it was 0 missed and 34 false alarms. That is why the question about smoke is answered by tap only, and why the danger button is always on the screen. Typed text, not recorded speech.

**Size.** 300,000 simulated batteries at 10,000 stations, one report a minute each, sent over real HTTP into one process on one laptop. The case stood on the partner's page 0.3 seconds (median) and 0.45 seconds (worst of 60 faults) after the third report without current was due. The process used a third of one core and 541 MB.

Raw rows, commands and hashes: [`results/`](results). The rule, who wrote what, and every change: [docs/EVALUATION.md](docs/EVALUATION.md).

## How it is built

```
battery reports ─► ingest ─► belief ─► choice ─► gate ─► one step for the partner
      ▲                                                          │
      └───────────── current shows what the step did ◄───────────┘
```

- `src/theek`: the product. FastAPI, numpy, scipy, SQLite. One process.
- `src/world`: the simulated city, a separate program with its own port. It sends battery reports and nothing else.
- `web`: React and TypeScript, no map tiles, no font server, no third-party request.
- `tools`: the evaluation, the laptop reader, the phrase recorder.

[docs/CONTRACTS.md](docs/CONTRACTS.md) holds the interfaces. [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) holds the reasons, and what changes at the size of a real network.

```bash
uv run pytest            # 1,023 tests
cd web && npm ci && npm test   # 84 page tests against the real service
```

Optional: `uv sync --extra voice` recognises speech on this computer. `THEEK_LLM_KEY` lets a language model listen as a second pair of ears; then the spoken sentence and the open question leave the computer, and nothing else.

## Limits

- The fault mix, repair times and partner errors are our assumptions. No such figure is public.
- A battery that reports a normal current hides a fault from us. A silent battery is unknown, not broken.
- After a power cut the case closes when every socket has shown current at the same time. If fewer batteries want charge than there are sockets, the station works again but the case can stay open for hours.
- A browser says whether mains power is there, not how many amperes. Such a proof is labelled "power measured".
- The Hindi sentences were written and recorded by machine and still need a native speaker.
- Whether real batteries report often enough for an answer within two minutes is the first question of a pilot.

## First step of a pilot

Read only, four weeks, one city: replay the batteries' reports beside the tickets that exist, and count how many were closed while a socket was still dead.

## Licence

[MIT](LICENSE). Parts by others keep their own licence: [THIRD-PARTY.md](THIRD-PARTY.md).
