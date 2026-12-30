# Spec: the web pages (`web/`, built into `src/theek/static/`)

Vite, React, TypeScript strict, plain CSS with custom properties. No map tiles, no font server, no third-party request: everything must work without a network. Libraries: `react`, `react-dom`, one small QR encoder. Nothing else without a reason.

## The idea of the design
The subject is an Indian electrical switchboard and the meter on its door. Three things from that world carry the design:
1. **The needle.** A panel meter: white face, black ticks, one thin needle. It shows how much of the current that should flow does flow. It is the one bold element. When somebody says "theek hai", his words arrive as a bubble, and the needle does not move. When current returns, it swings up and the case closes. No other element may compete with it.
2. **Phase colours.** Indian wiring calls the three phases red, yellow and blue. The rack's three rows carry these colours, on the wire, on the breaker and on the row label. Colour therefore means *which row*, never good or bad. Good and bad are said by fill, motion and words, so nobody needs to tell red from green.
3. **The danger plate.** Every transformer in India has the red and white "खतरा" plate. The danger state takes over the whole phone in that form, and nothing else in the product uses solid red.

Not wanted: dark dashboards with one neon accent, cream paper with serif headlines, rounded cards with soft grey shadows, labels in small capitals above every heading, decorative gradients, numbers in a monospaced face, arrows glued to button labels.

## Tokens
| Name | Value | Use |
|---|---|---|
| `--enamel` | `#D9DEDB` | Page ground: the grey-green enamel of a switch cabinet |
| `--face` | `#FBFCFA` | Meter face, phone screen, plates |
| `--ink` | `#16211D` | Text, needle, ticks |
| `--ink-2` | `#4C5A54` | Second text (5.3:1 on enamel, 7.0:1 on face) |
| `--edge` | `#6E7B75` | Edges of things that mean something, such as an empty socket (3.2:1 on enamel) |
| `--line` | `#9AA6A0` | Quiet division lines only |
| `--phase-r` `--phase-y` `--phase-b` | `#C8281E` `#E2A900` `#1F55C4` | Rows 1, 2, 3. Yellow is too light alone: always with an ink edge |
| `--flow` | `#0B7A4B` | Only for measured current: the filled part of the meter's scale and "proven". As text only on face, or at 22 px and larger |
| `--danger` | `#C40D0D` on white | Danger plate only |
Edges are 1.5 px lines, corners 3 px, no shadow except one hard 2 px edge under things that can be pressed (a switch rocker). Buttons look and behave like rocker switches: they tilt when pressed.

Type: **Anek Devanagari** (Ek Type, OFL), one file that holds both scripts, variable in weight (400 to 800) and width (75 to 125), in `web/public/fonts/`. Wide and heavy for the one sentence that matters on a page, normal width for the rest, narrow for tables. Sizes 15, 18, 22, 30, 44, 72. Partner's phone: the instruction is at least 30 px and the buttons at least 64 px high. Tabular figures. Hindi first on the partner's phone, English below it in the second colour; a switch swaps the order.

Motion: flowing current is a slow dash moving along the wire (stops with `prefers-reduced-motion`, then a filled bar says the same). The needle has the small overshoot of a real one. Everything else changes at once.

## Pages (hash routes, tokens after `#`)

### 1. `/` Start
One sentence, one meter, two doors.
```
 "ठीक है" is not a measurement.                          [ meter, needle at zero ]
 A battery swap station went dark. The shopkeeper says "it is fine".
 Theek asks the batteries.
 [ Break a station ]      [ Make this laptop a socket ]
 How it was measured
```
The page plays the idea once: the needle stands at 12, falls to 0, the bubble arrives, the needle stays (with reduced motion: the end at once). "Break a station" makes a city room and opens the stage. Below the fold: how it works in four lines with small drawings, what is simulated and what is real, links to results and repository.

### 2. `/stage` The judge's table (desktop, 1280 px and wider; stacks below)
```
+-----------------------------+----------------+------------------------------+
| THE SHOP (only you see it)  |  the needle    | PARTNER'S PHONE              |
| breakers, wires, 12 sockets |  9 of 12       | same component as page 3,    |
| batteries, shelf, lamp      |                | without its small needle:    |
| your hands: drag a battery, |  Theek thinks: | there is one on the table    |
| press a plug, tilt a lever  |  cause, 77%    |                              |
+-----------------------------+----------------+------------------------------+
| WHAT THEEK KNOWS (it never sees the shop): causes with probability,         |
| proof per socket, the trace, the options, technician, drivers told          |
+-----------------------------------------------------------------------------+
```
A drawer "Hide a fault" holds the faults, known and sealed; it says "Theek was never told about these". A line on top always says: simulated station, invented faults. Speed: 1, 10, 30 times, pause. The clock belongs to the room: the page shows it, and sets it when somebody presses a control. One exception: while a question waits for a judge who has touched the page, the speed falls to 1 by itself, and returns after the answer. A guided start (five steps, skippable, one big line and one small line each) leads to the first lie in under 60 seconds: 1 drop the main lever, 2 the batteries notice, 3 say "theek hai" without touching anything, 4 do what the phone asks, 5 the current closes the case. Until step 5 the page hides what the guide does not need. In the place where his word stood, the closed case says "Closed by the current". The first shop starts with a battery that wants charge in every socket, and the scale of the needle keeps still while his word hangs over it. From 1800 x 950 px start and stage are 1.25 times as large.
A button "Let a robot partner do it" plays the steps for people who only watch; the slider beside it sets how often he is wrong.

### 3. `/partner` Phone
Status line (the needle, 4 pairs ready), then one instruction with its drawing (plug, lever, battery to socket), a speaker button (plays by itself after the first touch), the answers, and at the bottom always: "it is fine", "I cannot", "danger". A microphone when `/hear` answers. After each step: "looking at the batteries" with the small needle, then what it saw. "Theek hai" without current: the bubble stays on the screen, the needle stays down, the next step follows. No list of past steps, no jargon, no blame.

### 4. `/map` Drivers
Own drawing: roads are not needed; stations at their true relative places, joined by their feeder lines, drivers as small three-wheelers with a range ring. A judge picks a driver, lowers his range, or drops a new one anywhere and sees the decision and its reason at once. A strip counts arrived well, wasted, stranded, and next to it what would have happened without messages (from the world's ghost run if it exists, otherwise leave it out).

### 5. `/control` Control room
Cases in order of need, not of time. One case open: trace as a readable log, options with minutes, proof table, buttons: take over, hand back, lift danger, take a socket out of service. Learned fault mix and partner reliability, each with its count.

### 6. `/dock` This device is a socket
Asks for nothing but a socket number. Shows the mains state and charge level as big as the page allows. Pull the plug: the case opens by itself. If the browser is Brave, Firefox, Safari or runs on a computer without a battery, it says so in one sentence and offers the two ways that work (Chrome or Edge on a laptop or Android phone; the reader program). Over plain http on another device the browser gives no battery: say that too.

### 7. `/technician` Brief
Printable, one page: likely cause, how sure, proof, tried already, part, safety notes, "arrived", "done", "cannot".

### 8. `/results`
Reads `GET /results`. The first chart: right cause against partner error, two lines (his word, measured current) with intervals and a thin third one (his word, and we know how reliable he is), three small panels for the three mixes. Under it a table: cases closed while a socket was still dead. While the main run is missing, the page says what was measured so far, and the missing run is one line at the end. Then the table of side effects, including where we are worse. Then the load test and the words test. Every chart has its table. Every number has its file name.

## Quality floor
Works at 360 px, at 200 percent zoom, with keyboard alone, with a screen reader (live region for the instruction and for "measured" results), in reduced motion. Contrast 4.5:1 for text, 3:1 for shapes that carry meaning. No layout jump when a state arrives. Reconnects by itself and says "connection lost, last state from 10:42" meanwhile. Hindi text is never cut: allow 1.6 line height.
