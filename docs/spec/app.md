# Spec: the service (`src/theek/`, without `brain/`)

One Python process: FastAPI, the standard library's `sqlite3`, `numpy`, `scipy`, `pyyaml`. One command starts it together with the world: `uv run theek` prints the address and opens the browser (`--no-open`, `--port`, `--world-port`, `--no-world`). A port that is taken is named and nothing starts. Without `--lan` both programs answer only this computer; with it a phone in the same network can open the pages, and a warning is printed. The built web pages are served from `src/theek/static/`.

## Modules
| File | Job |
|---|---|
| `rooms.py` | Rooms, signed tokens (standard `hmac`), limits, expiry |
| `ingest.py` | Check reports, keep the latest per battery in memory, the clock of the room from `ts` |
| `engine.py` | One loop per room, about four times a second: readings, line, open or update cases, ask the brain, run the step, prove, watch, reopen. The only writer of cases |
| `permit.py` | The gate in front of every step: catalogue, `needs`, `max_times`, `forbidden_when`, hazard lock, role. A refused step is recorded as `refused` and never shown to the partner |
| `drivers.py` | Keep, hold or redirect for every inbound driver |
| `words.py` | From taps and free words to claims (spec `voice.md`) |
| `store.py` | SQLite: rooms, cases, trace. Triggers refuse update and delete on `trace` |
| `api.py`, `cli.py` | Calls of `docs/CONTRACTS.md` section 7, start command |

## The agent loop, and where it may act by itself
Observe, believe, choose, check permission, act, observe again. Its tools are the steps of section 5. By itself it may: ask for catalogue steps, compare neighbours, dispatch and cancel a technician, keep, hold and redirect drivers, verify, close by the rule, reopen. Only a person may: lift a hazard, retire a socket, take a case over. A step that brings no change of current within three reports counts as failed. If the partner does not react for five minutes of station time, repeat once, then `HUMAN`. A `RESET` is not repeated: after five minutes the case goes to `HUMAN`. It counts as used from the moment it is handed out, so nothing that happens to the case brings it back. The price: a `RESET` that was withdrawn, because the area went dark, is not offered again, and a technician comes.

## Drivers
For each inbound driver choose keep, hold or redirect to station j, so that in this order: nobody is stranded, few visits are wasted, few extra kilometres are driven. Stock at arrival = full now, plus what will be full by then from working sockets, minus what is already promised. `scipy.optimize.linear_sum_assignment` on expanded slots is enough. A driver is told once and again only if the decision changes and he can still act on it. A held pair is a promise: it counts as taken. The partner sees how many pairs are held; he is never asked to refuse somebody at the counter.

## Security
Every call except `rooms`, `results`, `health` and static files needs a token of the right room and role; compare in constant time. Pydantic models with limits on every field. Body limit 1 MB, 2,000 reports a batch, 30 calls a second for each role and room, 5 free sentences a second, no limit at all for a danger that is tapped, 60 rooms an hour per address, 50 rooms in all, 200 drivers in a room, 2.5 batteries for each socket of a station. Both servers answer only under known host names. Uploaded audio is read as a recording only, never as a playlist. A dock token may report only its own battery in a `table` room. Content-Security-Policy without inline script; no cookies; no third-party request from any page. Reports with a time older than the last one, one more than a minute ahead of the clock of the room, or impossible values are dropped and counted, never raised to the caller as a trace. Logs hold no tokens.

## Must be true, each with a test
1. `src/theek` holds no import of `world`, no world address and no truth in any response.
2. No request from any role can move a case to `watching` or `closed`.
3. After a danger word no partner step other than the stop script is sent until the control room lifts it.
4. A trace row cannot be changed or deleted.
5. A token of room A gives 403 in room B; an expired or altered one 401.
6. 300,000 batteries at one report a minute are taken in on this laptop with one process, and the time from the third missing reading to an open case is under two seconds of wall time at that load. The number goes to `results/load.json`.
