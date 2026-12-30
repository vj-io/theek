# Contracts between the parts

This file is the only place where the parts agree. Change it first, then the code, and tell the owner of the other side.

```
 world (port 8020)                    theek (port 8000)                       browser
 hidden truth, hands, drivers  --->   POST /ingest  (battery reports)
        ^                             detect -> diagnose -> choose -> prove
        |                             SQLite, live stream              --->   partner, driver, technician, control
        +------------------------------------------------------------------   stage page: the judge's hands
 real laptop or phone          --->   POST /ingest  (same shape)
```
The browser talks to both. **The two servers never talk about truth:** the world only posts reports to the product, and the product has no address for the world.

## 1. Room
A room is one demo or one city: its own stations, clock, cases and links. Code: six characters from `ABCDEFGHJKMNPQRSTUVWXYZ23456789`. A room that no person has called or watched for two hours disappears, also when a dock still reports. At most 50 rooms, and at most 60 new ones an hour from one address. Rooms live in memory: a restart of the product ends all rooms and all links.

`POST /api/rooms {kind: "city"|"table", speed: 1..60}` returns
`{code, kind, speed, expires, tokens: {control, partner, driver, technician, dock, ingest}, layout}`.
Tokens are signed, carry room, role and expiry (24 hours), and travel in the `Authorization: Bearer` header; a page link carries its token after `#`. The browser then calls the world: `POST {WORLD}/rooms {code, ingest_token, seed, speed, layout, full}` (`full`, off if missing: every socket of the first shop starts with a battery that wants charge; only the stage uses it, never a measurement). The world posts only to the address in its own setting `THEEK_INGEST_URL`.

**Layout** (what a company's asset register would know, no truth in it):
`{stations: [{id, name, lat, lon, sockets: 12, rows: [[1,2,3,4],[5,6,7,8],[9,10,11,12]], feeder: "F2"}]}`. A `table` room has one station with four sockets, one row, no feeder.
`feeder` groups stations supplied by the same power line. City rooms have 12 stations on 4 feeders.

## 2. Battery report (`POST /ingest`, not under `/api`, ingest or dock token)
`{reports: [{battery, station, ts, current_a, voltage_v, soc, temp_c, source, mains}], drivers: [{driver, ts, lat, lon, heading, range_km, eta_min, needs}]}` with at most 2,000 entries in each list; returns `{accepted, dropped}`. Either list may be empty; drivers of one post do not remove drivers of another (the stage page adds the judge's own drivers this way).

| Field | Meaning |
|---|---|
| `battery` | Code printed on the battery, `B-0147`. The last two digits are what people say aloud |
| `station` | Station whose area the battery is in, or null on the road |
| `ts` | Station time, ISO 8601 with zone. The product takes its clock from the `sim` reports: the newest one, but at most 60 seconds ahead of the second newest battery, so no single battery can move it. A report of a real device counts as measured when it arrives |
| `current_a` | Positive: charging. Null when the source cannot measure it (browser dock) |
| `soc` | 0 to 1 |
| `source` | `sim`, `laptop` or `browser` |
| `mains` | Mains power present: true or false from a laptop or browser dock, null from a swap battery |

A report never says which socket the battery is in. The one exception is a real device in a table room (dock token, one device per post): it is a socket itself, and the digits at the end of its `battery` are the number of the socket. An entry that is late, impossible, or more than 60 seconds ahead of the clock is dropped and counted; it never stops the good ones. In a room with a single swap battery nobody can say whose clock is wrong, so there a jump of more than an hour is believed when it comes ten times in a row. A station knows at most 2.5 batteries for each socket, a room at most 200 drivers; what is more is dropped and counted too. A swap battery reports every 30 seconds of station time, a dock every second. `drivers` is what a driver app would know: position, range left, the station he heads for, how many batteries he needs (1 or 2).

## 3. What the product derives
**Reading** of one battery: `charging` (at least 60 percent of what this charge level should draw), `weak` (10 to 60), `none` (under 10), `full` (charge 0.95 or more: says nothing), `silent` (three reports missed: unknown).
Expected current by charge level: full rate up to 0.80, then falling in a straight line to 10 percent of the rate at 0.95. The full rate is not in the register: the product takes 10 A until the batteries of the room have shown their own, and it never learns less than 7 A (an assumption, `RATE_MIN_A` in `engine.py`, to be calibrated with real batteries): where all draw less than that, all are weak.
**Basis.** Every reading says what it rests on: `current` or `mains`. A swap battery is always `current`. A real laptop or phone (`source` laptop or browser) is read by `mains`: true means `charging`, false means `none`, at every charge level, because mains present proves the whole path from the wall to the device. If it also reports a positive current, the basis is `current`. Screens name the basis: "power measured" is not "current measured", and the trace and the replies say the same.

**Station line:** `{working, sockets, wanting, drawing, full, held, silent}`. `wanting` counts batteries that report, have room to charge and were not set aside; `drawing` those that charge. **Shortfall** = min(sockets minus silent, wanting) minus drawing: silence is unknown, never a fault.
**Two ways to open a case.** (a) *Stopped*: a battery that was charging, is below full and has not left the station shows `none` or `weak` in three reports in a row. (b) *Idle*: the shortfall is above zero for ten minutes (fifteen in a station of more than 24 sockets, where filling takes longer). Way (b) is slow on purpose: a partner needs a minute or two to put the next battery in, and a free socket is not a fault. A battery with `none` may simply be waiting on the shelf, so a single `none` is never proof of a broken socket.

## 4. Causes the product knows
`GRID_CUT`, `LOW_VOLTAGE`, `MAIN_TRIP`, `ROW_TRIP(row)`, `PLUG_LOOSE(socket)`, `CHARGER_STUCK(socket)`, `CHARGER_HOT(socket)`, `CHARGER_DEAD(socket)`, `BATTERY_LOCKED(battery)`, `SILENT` (radio only), `UNKNOWN`, `NONE`. Written as `"PLUG_LOOSE:4"`; two at once as `"PLUG_LOOSE:4+ROW_TRIP:2"`.

## 5. Steps the agent can take
| Step | Who | What it does | How the result is known |
|---|---|---|---|
| `SMELL_HEAT` | partner | Smoke, smell, swelling, heat, water? Always before the first touch | his word |
| `LOOK_LIGHTS` | partner | Do the room lights work? | his word |
| `LOOK_BREAKER:main` or `LOOK_BREAKER:2` (a row's number) | partner | Is the lever down? | his word |
| `LOOK_LAMP:socket` | partner | Is the charger's lamp on? | his word |
| `WHERE:battery` | partner | Tap the socket this battery is in | his tap, confirmed by the next measured step |
| `REPLUG:socket` | partner | Pull the plug, push it in firmly | current |
| `POWER_CYCLE:socket` | partner | Charger off, count to ten, on | current |
| `COOL:socket` | partner | Free the air around it, wait ten minutes | current |
| `MOVE:battery:socket` | partner | Put this battery into that socket | current of that battery |
| `RESET:main` or `RESET:2` | partner | Lever up, once only | current |
| `SET_ASIDE:battery` | partner | Take this battery out of use | nothing left to charge there |
| `NEIGHBOURS` | agent | Are stations on the same feeder dark too? | their batteries |
| `WAIT_POWER` | agent | The area has no power: tell people, watch, act when it returns | current |
| `DISPATCH:part` | agent | Send a technician with a brief | technician taps arrived and done, then current |
| `CANCEL_DISPATCH` | agent | Recovered before he came | current |
| `KEEP`, `HOLD`, `REDIRECT` | agent | One decision per inbound driver | drivers |
| `VERIFY`, `CLOSE`, `REOPEN` | agent | The closing rule | current |
| `HUMAN` | agent | Hand the case to the control room | a person |

`KEEP`, `HOLD`, `REDIRECT`, `CLOSE` and `REOPEN` are not in the catalogue, because the gate never has to let them through: the first three are decisions of `drivers.py`, the last two tell the brain what the closing rule found. In danger the partner's step has the action `STOP`: the stop script, without an answer to tap.

Fields of a step in the catalogue: `id, who, minutes, max_times, touches, needs, forbidden_when, evidence, say_hi, say_en, tap (list of answers)`.

## 6. Case
**Danger, heard or tapped.** A danger that is tapped, or measured as a hot battery (55 °C or more), puts the case into `hazard`; only the control room lifts it. A danger that was only *heard* stops everything at once too, but speech is misheard, so the next step is `SMELL_HEAT` again (whatever `max_times` says) with the words that were heard. A tapped "no" goes on; a tapped "yes", or no answer for two minutes of station time, is `hazard`. No other step is sent in between.
**Speech may raise a danger, it never clears one.** `SMELL_HEAT` is answered by tap only: when he says "no, nothing", the reply is the phrase `say_tap_please`, and the step stays open. Words about his body or the gear that the rules cannot read also count as a heard danger: asking back costs one tap.

**Opening again.** A case that was proven and stops charging within the 48 hours is the same case: it keeps its causes and counts the cure that did not last against the simple cause. A breaker is asked for once in a case, whatever happens to the case and to the request. Everything else may be asked again, and the smoke question must be: an old "no" is worth nothing. It is worth nothing either after a technician was there, after the control room hands the case back, or after 30 minutes. When a proven repair has not lasted twice, a technician is sent and stays sent, also while the current flows: a fault that comes and goes needs somebody with tools. Until the technician arrives, the partner is asked for nothing more. He can report his work while the case is only watched, and then it is proven once more.

**Stations next door.** Stations on one power line go dark and come back a little apart. After such a change, and when the batteries open a case, the agent waits one minute of station time before it compares again or decides on a new step. A danger, the proof by current and the withdrawal of a breaker step in the dark never wait for this.

States: `working`, `waiting_power`, `waiting_technician`, `verifying`, `watching`, `closed`, `hazard`, `human`. A case enters `watching` only through the closing rule and becomes `closed` 48 hours of station time later.

**Closing rule** (`proven` in `src/theek/brain/readings.py`). Every affected socket has shown `charging` in three reports in a row since the last step, by a battery whose place was confirmed by a measured step (a tapped place alone does not count) or by counting: batteries that came back together, or more batteries charging at once than the other sockets can hold. None of the batteries under suspicion is still without current; a battery that stopped and still stands in a socket is one of them. And no open way (a) or (b) is left. The station line for this is made from the last three readings of each battery, and the line with the smallest shortfall since the last step counts, taken over ten minutes (fifteen above 24 sockets), because drivers always leave some socket free for a moment. A socket nobody can test, because no battery has room to charge, is listed as "not proven" and keeps the case open. A socket whose charger is dead may be taken out of service by the control room or left for the technician; the station is then re-rated and the case stays with the technician. No person's word is an input. If somebody only called and no battery ever stopped, the case closes when every battery that charges has shown it in three reports since then and nobody is left without. The rule also counts while a person has the case (`human`).

Case JSON: `{id, station, opened, state, opened_by: "batteries"|"partner", affected: [socket], belief: [{cause, p}], unknown_p, step: Step|null, trace: [Trace], proof: [{socket, battery, reports, needed, ok, basis}], retired: [socket], technician: {state: "sent"|"arrived"|"done"|"cannot"|"cancelled", part, brief, brief_hi, eta_min}|null, line, reliability}`
`affected` are the sockets known to be down or out of service, so it is empty while no place is known. `proof` lists every socket that must be proven, and that is every socket of the station as long as nobody knows where a fallen battery stands.
Step: `{id, action, args, say_hi, say_en, clips: [name], heard?: text, tap: [{id, hi, en}], asked_at, waits_for: "word"|"current", seconds_left}`
A step's `id` is new each time it is asked. `proof` starts again only for the sockets that the last step touched.
`clips` are names without a language; the file is `voice/{hi|en}/{name}.m4a`, played in order.
Trace: `{n, ts, kind: "saw"|"asked"|"heard"|"measured"|"decided"|"refused"|"sent"|"closed"|"reopened", text_en, text_hi, belief: [{cause, p}], options: [{action, cost_min, chosen}], claim?: Claim}` (`claim` on `heard`)

## 7. Product API (all under `/api`, JSON)
| Call | Role | Does |
|---|---|---|
| `POST /rooms` | anyone, rate limited | Section 1 |
| `GET /rooms/{code}/live` | any role | Server-sent events, read with `fetch` because of the token. A partner adds `?station=`, a driver `?driver=`. Each message is the whole state this role may see, at most four a second, with `v` counting up |
| `POST /rooms/{code}/partner/{station}/answer` `{step, tap}` | partner | Answer or "done" for the open step; `step` is its `id`, or null when none is open. Returns `{reply_hi, reply_en}`. For `WHERE`, `tap` is the socket number or `shelf`; for `SMELL_HEAT`, "yes" is a danger. The taps `fixed`, `cannot` and `done` are always accepted, with or without an open step: `fixed` is recorded, answered with what the batteries show, and leaves the open question open |
| `POST /rooms/{code}/partner/{station}/danger` | partner | The danger button: `hazard` at once, also without a case or a step, and never refused as too often. The same holds for a danger tapped as an answer |
| `POST /rooms/{code}/partner/{station}/say` `{text, lang, step?}` | partner | Free words, at most 300 characters; `step` is the one he saw when he began to speak; returns `{understood: [Claim], reply_hi, reply_en}`. The rules answer at once. If a language model is configured it hears every sentence too, may add a danger or an answer where the rules said `unknown`, and may never remove a danger |
| `POST /rooms/{code}/partner/{station}/report` | partner | "Something is wrong", no details needed |
| `POST /rooms/{code}/technician/{case}` `{event: "arrived"\|"done"\|"cannot"}` | technician | 409 before the first report of the room, as for control |
| `POST /rooms/{code}/control/{case}` `{event: "take_over"\|"hand_back"\|"lift_hazard"\|"retire_socket", socket?}` | control | |
| `POST /hear?lang=` (`hi` or `en`) audio, at most 10 s, 1 MB | partner | `{text, lang}` or 501 when no recogniser is installed |
| `GET /results` | anyone | `{file name: content}` for the files in `results/` |
| `GET /health` | anyone | `{ok, world}`: `world` is the browser's address of the demo world, or null. Only the pages use it; no logic of the product does |

State for control: `{v, room, clock, speed, stations: [{id, name, lat, lon, feeder, line, status: "ok"|"smaller"|"down"|"dark"|"hazard", case?}], cases: [Case], drivers: [{id, lat, lon, heading, range_km, eta_min, needs, decision: {kind, station, reason_hi, reason_en}}], learned: {mix: [{cause, n}], partners: [{station, right, asked}]}, score: {arrived_ok, wasted, stranded}, dropped: {reason: n}}`.
Every role gets this one shape (`dropped` is only for control), and what it may not see is empty or null. Partner sees his station, its line, his step and the short trace. Driver sees his own decision. Technician sees his briefs. The dock of a table room sees what the partner there sees.

`battery` in a claim is what was said, the last two digits; the service matches it to a battery of this station.
Claim: `{kind: "answer"|"done"|"cannot"|"fixed"|"hazard"|"where"|"unknown", value, socket?, battery?, confidence}`.
Limits: 30 calls a second for each role and room, 5 for `say`. Both servers answer only under the names localhost, 127.0.0.1, [::1] and those in `THEEK_HOST` (a list with commas, for a public address); any other name gets 400.
Errors: `{error: {code, message_en, message_hi}}` with 400, 401, 403, 404, 409 (step already answered, or not possible now), 413, 429, 500, 501 (no recogniser).

## 8. World API (port 8020, browser and tests only)
| Call | Does |
|---|---|
| `POST /rooms` | Section 1. Body as given there |
| `GET /rooms/{code}/truth` | Server-sent events for the stage page: `{v, room, clock, speed, paused, ingest, score, stations, drivers, said}`. The first message is whole, later ones carry only stations and drivers that changed. Shapes: `station_truth` and `driver_truth` in `src/world/server.py` |
| `POST /rooms/{code}/hands` `{station, act, args}` | What a person does in the shop. `act`: `unplug {socket}`, `plug {socket}`, `move_battery {battery, socket\|"shelf"}` (onto a taken socket: the two change places), `lever {which: "main"\|row, up}`, `charger_switch {socket, on}`, `clear_air {socket}`, `take_out {battery}`, `close_socket {socket}` (taped off until repaired). What cannot be done gets 409 with the error shape of section 7. A POST without a length gets 411 |
| `POST /rooms/{code}/sabotage` `{station, fault}` | `fault` from `GET /faults`: the known causes in section 4 plus "sealed" ones that the product was never told about |
| `POST /rooms/{code}/repair` `{station, socket?}` | What a technician's visit repairs |
| `POST /rooms/{code}/clock` `{speed, paused}` | |
| `POST /rooms/{code}/robot` `{on, wrong_word: 0..1, obeys: 0..1, station?, step?: {action, args}}` | A simulated partner who does the steps, for films and tests. He receives the step from the browser, not from the product; his answer comes in the truth stream as `said`, and the browser taps it into the product |
| `POST /rooms/{code}/tell` `{driver, kind: "keep"\|"hold"\|"redirect", station}` | The stage page passes on what Theek told a driver; returns `{follows}` |
| `GET /faults` | `[{id, title_en, title_hi, scope: "station"\|"row"\|"socket"\|"battery"\|"area", sealed}]` |

`world` can also be used as a library by tests and by the evaluation: `World(layout, seed)`, `.step(seconds)`, `.reports()`, `.drivers()`, `.sabotage(station, fault)`, `.hands(station, act, args)`, `.look(station, what, args) -> bool` (what an honest eye sees), `.truth(station) -> set[str]`, `.where(station, battery)`, `.repair(station, socket)`, `.tell(...)`, `.score`, and `Robot`, `draw(mix, seed)`, `city(n, rows, per_row)`, `table()`, `FAULTS`.

The world has no login: it is a game board, and whoever knows a room's code may look at its truth. Nothing in it is data of a real person or station.
