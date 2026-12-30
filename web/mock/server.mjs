// A scripted stand-in for the service (/api/...), so that the pages can be built before it is merged. Then it is thrown away.
// The world is the real one: `python -m world` with THEEK_INGEST_URL=http://127.0.0.1:5181/api/ingest.
// It reads currents from the reports, but takes from the world's truth which socket a battery is in. The service may not.
import { readFile } from "node:fs/promises";
import { createServer } from "node:http";

const PORT = Number(process.env.PORT ?? 5181);
const NAMES = ["Canal Road", "Mill Gate", "Old Market", "Water Tank", "School Lane", "Depot Corner", "Bus Stand", "Ring Road", "Grain Market", "Lake View", "Park Street", "Station Road"];
const SPOTS = [[28.46, 77.03], [28.475, 77.045], [28.49, 77.02], [28.45, 77.06], [28.435, 77.04], [28.44, 77.01], [28.47, 77.075], [28.5, 77.06], [28.485, 77.085], [28.42, 77.065], [28.425, 77.02], [28.415, 77.043]];
const WORLD = process.env.WORLD ?? "http://localhost:8020";

const rooms = new Map();
const code = () => Array.from({ length: 6 }, () => "ABCDEFGHJKMNPQRSTUVWXYZ23456789"[Math.floor(Math.random() * 31)]).join("");
const pad = (n) => String(n).padStart(4, "0");

function makeRoom({ kind = "city", speed = 1 }) {
  const c = code();
  const n = kind === "table" ? 1 : 12;
  const size = kind === "table" ? 4 : 12;
  const rows = kind === "table" ? [[1, 2, 3, 4]] : [[1, 2, 3, 4], [5, 6, 7, 8], [9, 10, 11, 12]];
  const room = {
    code: c, kind, speed, paused: false, clock: Date.now(), v: 0, next: 0,
    layout: { stations: Array.from({ length: n }, (_, i) => ({ id: `S${String(i + 1).padStart(2, "0")}`, name: kind === "table" ? "This table" : NAMES[i], lat: SPOTS[i][0], lon: SPOTS[i][1], sockets: size, rows, feeder: kind === "table" ? null : `F${Math.floor(i / 3) + 1}` })) },
    watched: 0, following: null, docks: {}, reports: new Map(), drivers: new Map(), cases: [], score: { arrived_ok: 0, wasted: 0, stranded: 0 },
    sockets: Array.from({ length: size }, (_, i) => ({ socket: i + 1, battery: null, streak: 0, ok: 0 })),
  };
  rooms.set(c, room);
  return room;
}

/** Which socket holds which battery, from the world. Also the score, which only the world can know today. */
async function follow(r) {
  if (r.following || !r.watched) return;
  r.following = new AbortController();
  try {
    const res = await fetch(`${WORLD}/rooms/${r.code}/truth`, { signal: r.following.signal });
    let text = "";
    for await (const part of res.body.pipeThrough(new TextDecoderStream())) {
      const all = (text + part).split("\n\n");
      text = all.pop();
      for (const one of all) {
        const m = JSON.parse(one.slice(5));
        r.score = m.score;
        for (const s of m.stations.find((x) => x.id === "S01")?.sockets ?? []) r.sockets[s.socket - 1].battery = s.battery;
      }
    }
  } catch {}
  r.following = null;
}
/** true: charges, false: should and does not, null: nothing to see here (empty, full or silent). */
function charges(r, s) {
  if (r.kind === "table") return r.docks[s.socket]?.mains ?? null;
  const x = r.reports.get(s.battery);
  return !x || x.soc >= 0.95 || r.clock - Date.parse(x.ts) > 90_000 ? null : x.current_a > (x.soc > 0.8 ? 1 : 5);
}
const rowOf = (n) => Math.floor((n - 1) / 4);

// ---- the product's side ----
// Sentences, buttons and clip names as src/theek/words.py gives them.
const CLIPS = JSON.parse(await readFile(new URL("../public/voice/manifest.json", import.meta.url), "utf8"));
const cap = (x) => x[0].toUpperCase() + x.slice(1);
function say(action, args, waits_for, tap) {
  const label = action === "LOOK_BREAKER" || action === "RESET" ? (args[0] === "main" ? "main" : `row${args[0]}`) : args.length ? `s${String(args[0]).padStart(2, "0")}` : null;
  const clips = [label, action.toLowerCase()].filter(Boolean);
  const text = (l) => (label ? `${CLIPS[l][label]}: ${CLIPS[l][clips[1]][0].toLowerCase()}${CLIPS[l][clips[1]].slice(1)}` : CLIPS[l][clips[0]]);
  return { action, args: args.map(String), say_en: text("en"), say_hi: text("hi"), waits_for, tap, clips };
}
const DONE = [{ id: "done", en: "Done", hi: "हो गया" }, { id: "cannot", en: "I cannot", hi: "मुझसे नहीं होगा" }];
const CLEAR = [{ id: "no", en: "No, all fine", hi: "नहीं, सब ठीक" }, { id: "yes", en: "Yes, something", hi: "हाँ, कुछ है" }];
const DOWN = [{ id: "yes", en: "Yes, down", hi: "हाँ, नीचे है" }, { id: "no", en: "No, up", hi: "नहीं, ऊपर है" }];
const smell = () => say("SMELL_HEAT", [], "word", CLEAR);
/** What has stopped: every socket that could charge, every one of a row, or single ones. */
function extent(r, aff) {
  const could = r.sockets.filter((s) => charges(r, s) !== null).map((s) => s.socket);
  const all = (list) => list.length > 1 && list.every((n) => aff.includes(n));
  return all(could) ? "main" : all(could.filter((n) => rowOf(n) === rowOf(aff[0]))) ? "row" : "socket";
}
function plan(aff, table, size) {
  const n = aff[0];
  if (table) return [say("REPLUG", [n], "current", DONE)];
  if (size === "main") return [smell(), say("RESET", ["main"], "current", DONE)];
  if (size === "row") {
    const row = rowOf(n) + 1;
    return [smell(), say("LOOK_BREAKER", [row], "word", DOWN), say("RESET", [row], "current", DONE)];
  }
  return [smell(), say("REPLUG", [n], "current", DONE), say("POWER_CYCLE", [n], "current", DONE)];
}
function believe(aff, failed, size) {
  const n = aff[0];
  if (size === "main") return [{ cause: "MAIN_TRIP", p: 0.72 }, { cause: "GRID_CUT", p: 0.21 }];
  if (size === "row") return failed ? [{ cause: `ROW_TRIP:${rowOf(n) + 1}`, p: 0.18 }] : [{ cause: `ROW_TRIP:${rowOf(n) + 1}`, p: 0.81 }, { cause: "LOW_VOLTAGE", p: 0.09 }];
  const a = [[0.58, 0.17, 0.09, 0.08], [0.12, 0.34, 0.12, 0.31], [0.05, 0.08, 0.12, 0.66]][Math.min(failed, 2)];
  return ["PLUG_LOOSE", "CHARGER_STUCK", "CHARGER_HOT", "CHARGER_DEAD"].map((k, i) => ({ cause: `${k}:${n}`, p: a[i] })).sort((x, y) => y.p - x.p);
}
function trace(r, c, kind, text_en, text_hi, options = []) {
  c.trace.push({ n: c.trace.length + 1, ts: new Date(r.clock).toISOString(), kind, text_en, text_hi, belief: c.belief, options });
}
function ask(r, c) {
  c.measuring = 0;
  for (const s of r.sockets) s.ok = 0;
  const next = c.plan[c.at];
  if (next) {
    c.step = { ...next, id: [next.action, ...next.args].join(":"), asked_at: new Date(r.clock).toISOString(), seconds_left: 300 };
    const name = [next.action, ...next.args].join(":");
    trace(r, c, "asked", next.say_en, next.say_hi, [{ action: name, cost_min: 3.1, chosen: true }, { action: `POWER_CYCLE:${c.affected[0]}`, cost_min: 4.6, chosen: false }, { action: "DISPATCH", cost_min: 41, chosen: false }].filter((o, i) => !i || o.action !== name));
    return;
  }
  c.step = null;
  c.state = "waiting_technician";
  const known = c.size === "socket";
  c.technician = { state: "sent", part: known ? "Charger, 48 V, 25 A" : "Unknown: bring the wire tester", brief: known ? `Socket ${c.affected[0]} stays without current after a firm plug and a restart.` : "Nothing that Theek knows fits. The levers stand up and the row draws nothing.", eta_min: 35 };
  trace(r, c, "sent", "Technician sent. Safe steps have run out.", "तकनीशियन भेजा। सुरक्षित काम ख़त्म।");
}
function open(r, aff, by = "batteries") {
  const size = extent(r, aff);
  const c = { id: `C${r.cases.length + 1}`, station: "S01", opened: new Date(r.clock).toISOString(), state: "working", opened_by: by, affected: aff, belief: believe(aff, 0, size), size, step: null, trace: [], at: 0, failed: 0, measuring: 0, technician: null, reliability: 0.8, plan: plan(aff, r.kind === "table", size) };
  r.cases.push(c);
  if (by === "batteries") trace(r, c, "saw", `${aff.length === 1 ? "One battery" : `${aff.length} batteries`} stopped charging. Three reports in a row.`, `${aff.length} बैटरी की चार्जिंग रुकी। लगातार तीन रिपोर्ट।`);
  else trace(r, c, "heard", "Partner: something is wrong.", "पार्टनर: कुछ गड़बड़ है।");
  ask(r, c);
}
const live = (r) => r.cases.find((c) => !["watching", "closed"].includes(c.state));
function round(r) {
  for (const s of r.sockets) {
    const f = charges(r, s);
    if (f === null) s.streak = 0;
    else (s.streak = f ? 0 : s.streak + 1), (s.ok = f ? s.ok + 1 : 0);
  }
  const aff = r.sockets.filter((s) => s.streak >= 3).map((s) => s.socket);
  const c = live(r);
  if (!c) return aff.length ? open(r, aff) : undefined;
  if (c.state === "hazard" || c.state === "human") return;
  c.affected = [...new Set([...c.affected, ...aff])].sort((a, b) => a - b);
  if (c.affected.length && c.affected.every((n) => r.sockets[n - 1].ok >= 3)) {
    const word = r.kind === "table" ? "Power" : "Current";
    trace(r, c, "measured", `${word} came back at every affected socket.`, "हर रुके सॉकेट में करंट लौटा।");
    trace(r, c, "closed", "Closed by measurement. Watching for 48 hours.", "माप से बंद। 48 घंटे नज़र।");
    c.state = "watching";
    c.step = null;
    return;
  }
  if (c.measuring && ++c.measuring > 4) {
    trace(r, c, "measured", `No current at ${c.affected.length === 1 ? `socket ${c.affected[0]}` : `${c.affected.length} sockets`}.`, "अभी करंट नहीं आया।");
    if (c.retry) c.retry = false;
    else {
      c.at++;
      c.failed++;
      c.belief = believe(c.affected, c.failed, c.size);
    }
    ask(r, c);
  }
}
function hazard(r, c) {
  c.state = "hazard";
  c.step = null;
  trace(r, c, "heard", "Partner: danger.", "पार्टनर: ख़तरा।");
  trace(r, c, "decided", "Everything stops. Only the control room can lift this.", "सब काम बंद। सिर्फ़ कंट्रोल रूम हटा सकता है।");
}
function answer(r, step, tap) {
  const c = live(r);
  if (!c?.step || c.step.id !== step) return [409, { error: { code: "answered", message_en: "This step was already answered.", message_hi: "इसका जवाब मिल चुका है।" } }];
  const t = c.step.tap.find((x) => x.id === tap);
  if (!t) return [400, { error: { code: "tap", message_en: "No such answer.", message_hi: "ऐसा जवाब नहीं है।" } }];
  if (c.step.action === "SMELL_HEAT" && tap === "yes") return hazard(r, c), [200, {}];
  if (tap === "cannot") return words(r, "नहीं"), [200, {}];
  trace(r, c, "heard", `Partner: ${t.en}.`, `पार्टनर: ${t.hi}।`);
  if (c.step.waits_for === "word") c.at++, ask(r, c);
  else (c.step = null), (c.measuring = 1);
  return [200, {}];
}
function words(r, text) {
  const kind = /ख़तरा|खतरा|danger|smoke|धुआँ/i.test(text) ? "hazard" : /नहीं|cannot|can't/i.test(text) ? "cannot" : /ठीक|theek|fine/i.test(text) ? "fixed" : "unknown";
  let c = live(r);
  if (kind === "hazard") {
    // Only heard: everything stops, and the question comes back with his words.
    if (!c) open(r, [], "partner"), (c = live(r));
    if (c.state !== "hazard") {
      c.state = "working";
      trace(r, c, "heard", `Partner: “${text}”.`, `पार्टनर: “${text}”।`);
      c.plan.splice(c.at, 0, { ...smell(), heard: text });
      ask(r, c);
    }
  } else if (c?.step?.action === "SMELL_HEAT" && text === "ठीक है") {
    // Here the bare words mean "no smoke", and speech never clears this question.
    return { understood: [{ kind: "answer", value: "no", confidence: 1 }], reply_en: CLIPS.en.say_tap_please, reply_hi: CLIPS.hi.say_tap_please };
  } else if (c?.state === "working" && kind === "fixed") {
    trace(r, c, "heard", "Partner: “theek hai”.", "पार्टनर: “ठीक है”।");
    c.retry = c.step?.waits_for === "word";
    c.step = null;
    c.measuring = 1;
  } else if (c?.step && kind === "cannot") {
    trace(r, c, "heard", "Partner: I cannot.", "पार्टनर: नहीं कर सकता।");
    c.at++;
    ask(r, c);
  }
  const reply = { fixed: [CLIPS.en.still_no_current, CLIPS.hi.still_no_current], cannot: ["Fine, we try something else.", "ठीक, कुछ और करते हैं।"], hazard: ["Step away.", "दूर हट जाइए।"], unknown: ["Please use the buttons.", "बटन दबाकर बताइए।"] }[kind];
  return { understood: [{ kind, value: null, confidence: 1 }], reply_en: reply[0], reply_hi: reply[1] };
}

function state(r) {
  const c = live(r);
  const size = r.sockets.length;
  const seen = r.sockets.map((s) => charges(r, s));
  const down = seen.filter((x) => x === false).length;
  const wanting = seen.filter((x) => x !== null).length;
  const full = [...r.reports.values()].filter((x) => x.station === "S01" && x.soc >= 0.95).length;
  const line = { working: size - down, sockets: size, wanting, drawing: wanting - down, full, held: c ? 1 : 0, silent: 0 };
  const status = c?.state === "hazard" ? "hazard" : down && down === wanting ? "down" : down ? "smaller" : "ok";
  return {
    v: ++r.v, room: r.code, clock: new Date(r.clock).toISOString(), speed: r.paused ? 0 : r.speed,
    stations: r.layout.stations.map((s, i) => ({ id: s.id, name: s.name, lat: s.lat, lon: s.lon, feeder: s.feeder, line: i ? { working: size, sockets: size, wanting: 7, drawing: 7, full: 4 + ((i * 5) % 9), held: 0, silent: 0 } : line, status: i ? "ok" : status, case: i ? null : (c?.id ?? null) })),
    cases: r.cases.map((k) => ({
      id: k.id, station: k.station, opened: k.opened, state: k.state, opened_by: k.opened_by, affected: k.affected, belief: k.belief, unknown_p: Math.max(0, 1 - k.belief.reduce((a, b) => a + b.p, 0)), step: k.step, trace: k.trace, technician: k.technician, line, reliability: k.reliability,
      proof: k.affected.map((n) => ({ socket: n, battery: r.sockets[n - 1].battery, reports: k.state === "watching" ? 3 : Math.min(3, r.sockets[n - 1].ok), needed: 3, ok: k.state === "watching" || r.sockets[n - 1].ok >= 3, basis: r.kind === "table" ? "mains" : "current" })),
    })),
    drivers: [...r.drivers.values()].filter((d) => r.clock - Date.parse(d.ts) < 120_000).map((d) => ({ ...d, id: d.driver, decision: decide(r, d, !!c) })),
    learned: { mix: [{ cause: "PLUG_LOOSE", n: 7 }, { cause: "ROW_TRIP", n: 4 }, { cause: "CHARGER_DEAD", n: 3 }, { cause: "GRID_CUT", n: 2 }], partners: [{ station: "S01", right: 9, asked: 12 }, { station: "S04", right: 6, asked: 6 }] },
    score: r.score,
  };
}
function decide(r, d, trouble) {
  if (d.heading !== "S01" || !trouble) return { kind: "keep", station: d.heading, reason_en: "Full batteries are waiting there.", reason_hi: "वहाँ भरी बैटरी तैयार है।" };
  if (d.range_km < 4) return { kind: "hold", station: "S01", reason_en: "Your range is short, so a pair is held for you.", reason_hi: "रेंज कम है, आपके लिए एक जोड़ी रखी है।" };
  return { kind: "redirect", station: "S02", reason_en: "Mill Gate has more full batteries and you can reach it.", reason_hi: "मिल गेट पर ज़्यादा बैटरी हैं, आप वहाँ पहुँच सकते हैं।" };
}

const SAMPLE = JSON.parse(await readFile(new URL("./results.json", import.meta.url), "utf8"));

createServer(async (q, a) => {
  const cors = { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*" };
  const send = (status, body) => a.writeHead(status, { "content-type": "application/json", ...cors }).end(JSON.stringify(body));
  const stream = (f, closed) => {
    a.writeHead(200, { "content-type": "text/event-stream", "cache-control": "no-store", ...cors });
    const t = setInterval(() => a.write(`data: ${JSON.stringify(f())}\n\n`), 250);
    a.on("close", () => (clearInterval(t), closed?.()));
  };
  if (q.method === "OPTIONS") return a.writeHead(204, cors).end();
  const chunks = [];
  for await (const x of q) chunks.push(x);
  const raw = Buffer.concat(chunks).toString();
  const p = new URL(q.url, "http://x").pathname.split("/").filter(Boolean);
  if (p[0] === "api" && p[1] === "hear") return send(501, { error: { code: "no_recogniser", message_en: "No recogniser.", message_hi: "सुनने की सुविधा नहीं।" } });
  const body = raw ? JSON.parse(raw) : {};
  if (p[0] === "api") {
    if (p[1] === "health") return send(200, { ok: true, world: WORLD });
    if (p[1] === "results") return send(200, SAMPLE);
    if (p[1] === "rooms" && p.length === 2) {
      const r = makeRoom(body);
      const tokens = Object.fromEntries(["control", "partner", "driver", "technician", "dock", "ingest"].map((k) => [k, `${r.code}.${k}`]));
      return send(200, { code: r.code, kind: r.kind, speed: r.speed, expires: new Date(Date.now() + 7_200_000).toISOString(), tokens, layout: r.layout });
    }
    const [mine, role] = (q.headers.authorization ?? "").replace("Bearer ", "").split(".");
    const r = rooms.get(p[1] === "ingest" ? mine : p[2]);
    if (!r) return send(404, { error: { code: "room", message_en: "This room is gone.", message_hi: "यह कमरा अब नहीं है।" } });
    if (mine !== r.code) return send(403, { error: { code: "token", message_en: "This link belongs to another room.", message_hi: "यह लिंक दूसरे कमरे का है।" } });
    if (p[1] === "ingest") {
      if (r.kind === "city") void follow(r);
      for (const x of body.reports) r.kind === "table" ? (r.docks[Number(x.battery.slice(-2))] = x) : r.reports.set(x.battery, x);
      for (const d of body.drivers ?? []) r.drivers.set(d.driver, d);
      r.clock = r.kind === "table" ? Date.now() : Math.max(r.clock, ...[...body.reports, ...(body.drivers ?? [])].map((x) => Date.parse(x.ts)));
      if (r.kind === "table") round(r);
      else if (r.clock >= r.next) (r.next = r.clock + 30_000), round(r);
      return send(200, {});
    }
    if (p[3] === "live") {
      r.watched++;
      return stream(() => state(r), () => --r.watched || r.following?.abort());
    }
    if (p[3] === "partner" && role === "partner") {
      if (p[5] === "answer") return send(...answer(r, body.step, body.tap));
      if (p[5] === "say") return send(200, words(r, body.text));
      if (!live(r)) open(r, [1], "partner");
      return send(200, {});
    }
    const c = r.cases.find((x) => x.id === p[4]);
    if (p[3] === "control" && role === "control") {
      if (body.event === "lift_hazard") (c.state = "working"), ask(r, c);
      if (body.event === "take_over") (c.state = "human"), (c.step = null);
      if (body.event === "hand_back") (c.state = "working"), ask(r, c);
      if (body.event === "retire_socket") {
        c.affected = c.affected.filter((n) => n !== body.socket);
        if (!c.affected.length) (c.at = 99), ask(r, c); // Nothing left to ask the partner: the technician
      }
      trace(r, c, "decided", `Control room: ${body.event.replace("_", " ")}.`, "कंट्रोल रूम ने फ़ैसला लिया।");
      return send(200, {});
    }
    if (p[3] === "technician" && role === "technician") {
      c.technician.state = body.event;
      trace(r, c, "heard", `Technician: ${body.event}.`, "तकनीशियन का जवाब मिला।");
      return send(200, {});
    }
    return send(403, { error: { code: "role", message_en: "This link may not do that.", message_hi: "इस लिंक से यह नहीं हो सकता।" } });
  }
  send(404, { error: { code: "path", message_en: "Nothing is here.", message_hi: "यहाँ कुछ नहीं है।" } });
}).listen(PORT, "127.0.0.1", () => console.log(`mock on ${PORT}`));
