// A scripted stand-in for the service (/api/...) and the world (everything else), so that the pages can be built alone.
// It is thrown away when the real servers are merged. All of its numbers are invented.
import { createServer } from "node:http";

const PORT = Number(process.env.PORT ?? 5181);
const NAMES = ["Canal Road", "Mill Gate", "Old Market", "Water Tank", "School Lane", "Depot Corner", "Bus Stand", "Ring Road", "Grain Market", "Lake View", "Park Street", "Station Road"];
const SPOTS = [[28.46, 77.03], [28.475, 77.045], [28.49, 77.02], [28.45, 77.06], [28.435, 77.04], [28.44, 77.01], [28.47, 77.075], [28.5, 77.06], [28.485, 77.085], [28.42, 77.065], [28.425, 77.02], [28.415, 77.043]];
const FAULTS = [
  ["PLUG_LOOSE", "Loose plug", "ढीला प्लग", "socket"], ["ROW_TRIP", "Row breaker down", "लाइन का ब्रेकर गिरा", "row"],
  ["MAIN_TRIP", "Main breaker down", "मेन ब्रेकर गिरा", "station"], ["CHARGER_HOT", "Charger too hot", "चार्जर गरम", "socket"],
  ["CHARGER_DEAD", "Dead charger", "चार्जर ख़राब", "socket"], ["GRID_CUT", "Power cut in the area", "इलाके में बिजली गई", "area"],
  ["WIRE_CUT", "Wire cut behind a breaker that stands up", "ब्रेकर ठीक, पीछे तार कटा", "row", true],
].map(([id, title_en, title_hi, scope, sealed = false]) => ({ id, title_en, title_hi, scope, sealed }));

const rooms = new Map();
const code = () => Array.from({ length: 6 }, () => "ABCDEFGHJKMNPQRSTUVWXYZ23456789"[Math.floor(Math.random() * 31)]).join("");
const pad = (n) => String(n).padStart(4, "0");

function makeRoom({ kind = "city", speed = 1 }) {
  const c = code();
  const n = kind === "table" ? 1 : 12;
  const size = kind === "table" ? 4 : 12;
  const rows = kind === "table" ? [[1, 2, 3, 4]] : [[1, 2, 3, 4], [5, 6, 7, 8], [9, 10, 11, 12]];
  const room = {
    code: c, kind, speed, paused: false, clock: Date.parse("2026-12-30T10:40:00+05:30"), v: 0, round: 0, next: 0,
    layout: { stations: Array.from({ length: n }, (_, i) => ({ id: `S${String(i + 1).padStart(2, "0")}`, name: kind === "table" ? "This table" : NAMES[i], lat: SPOTS[i][0], lon: SPOTS[i][1], sockets: size, rows, feeder: kind === "table" ? null : `F${Math.floor(i / 3) + 1}` })) },
    light: true, main: true, rowsUp: [true, true, true], cut: [false, false, false], docks: {},
    sockets: Array.from({ length: size }, (_, i) => ({ socket: i + 1, plug: "in", on: true, hot: false, covered: false, dead: false, battery: kind === "table" ? null : `B-${pad(101 + i * 3)}`, streak: 0, ok: 0 })),
    batteries: kind === "table" ? [] : Array.from({ length: 20 }, (_, i) => ({ battery: `B-${pad(i < 12 ? 101 + i * 3 : 140 + i)}`, soc: i < 12 ? 0.22 + ((i * 7) % 12) * 0.045 : 1, place: i < 12 ? "socket" : "shelf" })),
    faults: [], cases: [], score: { arrived_ok: 41, wasted: 0, stranded: 0 },
    drivers: kind === "table" ? [] : [["D-07", 28.452, 77.018, "S01", 3.1, 6, 1], ["D-12", 28.468, 77.052, "S01", 6.4, 9, 2], ["D-19", 28.492, 77.05, "S08", 2.2, 4, 1], ["D-23", 28.43, 77.052, "S10", 4.8, 5, 1]]
      .map(([id, lat, lon, heading, range_km, eta_min, needs]) => ({ id, lat, lon, heading, range_km, eta_min, needs })),
  };
  rooms.set(c, room);
  return room;
}

const rowOf = (s) => Math.floor((s.socket - 1) / 4);
const flows = (r, s) => {
  if (r.kind === "table") return r.docks[s.socket]?.mains ?? false;
  const b = r.batteries.find((x) => x.battery === s.battery);
  return !!b && b.soc < 0.95 && r.light && r.main && r.rowsUp[rowOf(s)] && !r.cut[rowOf(s)] && s.plug === "in" && s.on && !s.dead && !s.hot;
};
const powered = (r, s) => r.light && r.main && r.rowsUp[rowOf(s)] && !r.cut[rowOf(s)] && s.plug === "in" && s.on && !s.dead;

// ---- the product's side ----
const say = (action, args, say_en, say_hi, waits_for, tap) => ({ action, args: args.map(String), say_en, say_hi, waits_for, tap, clips: [] });
const DONE = [{ id: "done", en: "Done", hi: "कर दिया" }];
const YESNO = [{ id: "yes", en: "Yes", hi: "हाँ" }, { id: "no", en: "No", hi: "नहीं" }];
function plan(aff, table) {
  const smell = say("SMELL_HEAT", [], "Is there any smoke, smell or heat?", "क्या धुआँ, गंध या गर्मी है?", "word", YESNO);
  const n = aff[0];
  if (table) return [say("REPLUG", [n], `Push the plug at socket ${n} in firmly.`, `सॉकेट ${n} का प्लग ज़ोर से लगाइए।`, "current", DONE)];
  if (aff.length === 12) return [smell, say("RESET", ["main"], "Push the main lever up, once.", "मेन लीवर एक बार ऊपर कीजिए।", "current", DONE)];
  if (aff.length >= 3) {
    const row = Math.floor((n - 1) / 4) + 1;
    return [smell, say("LOOK_BREAKER", [row], `Is lever ${row} down?`, `क्या लीवर ${row} नीचे है?`, "word", YESNO), say("RESET", [row], `Push lever ${row} up, once.`, `लीवर ${row} एक बार ऊपर कीजिए।`, "current", DONE)];
  }
  return [smell, say("REPLUG", [n], `Pull out plug ${n}, then push it in firmly.`, `सॉकेट ${n} का प्लग निकालकर ज़ोर से लगाइए।`, "current", DONE),
    say("POWER_CYCLE", [n], `Switch charger ${n} off, count to ten, switch it on.`, `चार्जर ${n} बंद कीजिए, दस गिनिए, फिर चालू कीजिए।`, "current", DONE)];
}
function believe(aff, failed) {
  const n = aff[0];
  if (aff.length === 12) return [{ cause: "MAIN_TRIP", p: 0.72 }, { cause: "GRID_CUT", p: 0.21 }];
  if (aff.length >= 3) return failed ? [{ cause: `ROW_TRIP:${Math.floor((n - 1) / 4) + 1}`, p: 0.18 }] : [{ cause: `ROW_TRIP:${Math.floor((n - 1) / 4) + 1}`, p: 0.81 }, { cause: "LOW_VOLTAGE", p: 0.09 }];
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
  const known = c.affected.length < 3;
  c.technician = { state: "sent", part: known ? "Charger, 48 V, 25 A" : "Unknown: bring the wire tester", brief: known ? `Socket ${c.affected[0]} stays without current after a firm plug and a restart.` : "Nothing that Theek knows fits. The levers stand up and the row draws nothing.", eta_min: 35 };
  trace(r, c, "sent", "Technician sent. Safe steps have run out.", "तकनीशियन भेजा। सुरक्षित काम ख़त्म।");
}
function open(r, aff, by = "batteries") {
  const c = { id: `C${r.cases.length + 1}`, station: "S01", opened: new Date(r.clock).toISOString(), state: "working", opened_by: by, affected: aff, belief: believe(aff, 0), step: null, trace: [], at: 0, failed: 0, measuring: 0, technician: null, reliability: 0.8, plan: plan(aff, r.kind === "table") };
  r.cases.push(c);
  if (by === "batteries") trace(r, c, "saw", `${aff.length === 1 ? "One battery" : `${aff.length} batteries`} stopped charging. Three reports in a row.`, `${aff.length} बैटरी की चार्जिंग रुकी। लगातार तीन रिपोर्ट।`);
  else trace(r, c, "heard", "Partner: something is wrong.", "पार्टनर: कुछ गड़बड़ है।");
  ask(r, c);
}
const live = (r) => r.cases.find((c) => !["watching", "closed"].includes(c.state));
function round(r) {
  r.round++;
  for (const s of r.sockets) {
    if (r.kind === "table" && !r.docks[s.socket]) continue;
    const f = flows(r, s);
    s.streak = f ? 0 : s.streak + 1;
    s.ok = f ? s.ok + 1 : 0;
  }
  const seen = r.sockets.filter((s) => r.kind === "city" || r.docks[s.socket]);
  const aff = seen.filter((s) => s.streak >= 3).map((s) => s.socket);
  const c = live(r);
  if (!c) return aff.length ? open(r, aff) : undefined;
  if (c.state === "hazard" || c.state === "human") return;
  c.affected = [...new Set([...c.affected, ...aff])].sort((a, b) => a - b);
  if (c.affected.every((n) => r.sockets[n - 1].ok >= 3)) {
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
      c.belief = believe(c.affected, c.failed);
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
  trace(r, c, "heard", `Partner: ${t.en}.`, `पार्टनर: ${t.hi}।`);
  if (c.step.waits_for === "word") c.at++, ask(r, c);
  else (c.step = null), (c.measuring = 1);
  return [200, {}];
}
function words(r, text) {
  const kind = /ख़तरा|खतरा|danger|smoke|धुआँ/i.test(text) ? "hazard" : /नहीं|cannot|can't/i.test(text) ? "cannot" : /ठीक|theek|fine/i.test(text) ? "fixed" : "unknown";
  let c = live(r);
  if (kind === "hazard") {
    if (!c) open(r, [], "partner"), (c = live(r));
    hazard(r, c);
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
  const reply = { fixed: ["Looking at the batteries.", "बैटरियाँ देख रहे हैं।"], cannot: ["Fine, we try something else.", "ठीक, कुछ और करते हैं।"], hazard: ["Step away.", "दूर हट जाइए।"], unknown: ["Please use the buttons.", "बटन दबाकर बताइए।"] }[kind];
  return { understood: [{ kind, value: null, confidence: 1 }], reply_en: reply[0], reply_hi: reply[1] };
}

function state(r) {
  const c = live(r);
  const down = r.sockets.filter((s) => s.streak >= 1).length;
  const size = r.sockets.length;
  const seen = r.kind === "city" ? 12 : Object.keys(r.docks).length;
  const line = (d) => ({ working: size - d, sockets: size, wanting: seen, drawing: seen - d, full: 8, held: 1, silent: 0 });
  const status = c?.state === "hazard" ? "hazard" : !r.light ? "dark" : down === size ? "down" : down ? "smaller" : "ok";
  return {
    v: ++r.v, room: r.code, clock: new Date(r.clock).toISOString(), speed: r.paused ? 0 : r.speed,
    stations: r.layout.stations.map((s, i) => ({ id: s.id, name: s.name, lat: s.lat, lon: s.lon, feeder: s.feeder, line: i ? { ...line(0), full: 4 + ((i * 5) % 9), held: 0 } : line(r.kind === "city" ? down : Object.keys(r.docks).length && down ? r.sockets.filter((x) => r.docks[x.socket] && x.streak).length : 0), status: i ? "ok" : status, case: i ? null : (c?.id ?? null) })),
    cases: r.cases.map((k) => ({
      id: k.id, station: k.station, opened: k.opened, state: k.state, opened_by: k.opened_by, affected: k.affected, belief: k.belief, unknown_p: Math.max(0, 1 - k.belief.reduce((a, b) => a + b.p, 0)), step: k.step, trace: k.trace, technician: k.technician, line: line(down), reliability: k.reliability,
      proof: k.affected.map((n) => ({ socket: n, battery: r.sockets[n - 1].battery, reports: k.state === "watching" ? 3 : Math.min(3, r.sockets[n - 1].ok), needed: 3, ok: k.state === "watching" || r.sockets[n - 1].ok >= 3, basis: r.kind === "table" ? "mains" : "current" })),
    })),
    drivers: r.drivers.map((d) => ({ ...d, decision: decide(r, d, !!c) })),
    learned: { mix: [{ cause: "PLUG_LOOSE", n: 7 }, { cause: "ROW_TRIP", n: 4 }, { cause: "CHARGER_DEAD", n: 3 }, { cause: "GRID_CUT", n: 2 }], partners: [{ station: "S01", right: 9, asked: 12 }, { station: "S04", right: 6, asked: 6 }] },
    score: r.score,
  };
}
function decide(r, d, trouble) {
  if (d.heading !== "S01" || !trouble) return { kind: "keep", station: d.heading, reason_en: "Full batteries are waiting there.", reason_hi: "वहाँ भरी बैटरी तैयार है।" };
  if (d.range_km < 4) return { kind: "hold", station: "S01", reason_en: "Your range is short, so a pair is held for you.", reason_hi: "रेंज कम है, आपके लिए एक जोड़ी रखी है।" };
  return { kind: "redirect", station: "S02", reason_en: "Mill Gate has more full batteries and you can reach it.", reason_hi: "मिल गेट पर ज़्यादा बैटरी हैं, आप वहाँ पहुँच सकते हैं।" };
}

// ---- the world's side ----
const truth = (r) => ({
  clock: new Date(r.clock).toISOString(), speed: r.speed, paused: r.paused, ghost: { arrived_ok: 38, wasted: 3, stranded: 1 },
  stations: [{
    id: "S01", light: r.light, main_up: r.main, rows_up: r.rowsUp, faults: r.faults,
    sockets: r.sockets.map((s) => ({ socket: s.socket, plug: s.plug, switch_on: s.on, lamp: powered(r, s), hot: s.hot, covered: s.covered, battery: s.battery, current_a: flows(r, s) ? 24.6 : 0 })),
    batteries: r.batteries.map((b) => ({ ...b, current_a: r.sockets.some((s) => s.battery === b.battery && flows(r, s)) ? 24.6 : 0 })),
  }],
});
const no = (en, hi) => [409, { error: { code: "refused", message_en: en, message_hi: hi } }];
function hands(r, act, a) {
  const s = r.sockets[(a.socket ?? 0) - 1];
  if (act === "plug") s.plug = "in";
  else if (act === "unplug") s.plug = "out";
  else if (act === "charger_switch") s.on = a.on;
  else if (act === "clear_air") s.covered = s.hot = false;
  else if (act === "lever") {
    if (a.which === "main") r.main = a.up;
    else r.rowsUp[a.which - 1] = a.up;
  } else if (act === "move_battery" || act === "take_out") {
    const b = r.batteries.find((x) => x.battery === a.battery);
    if (s?.battery) return no(`Socket ${s.socket} is not empty.`, `सॉकेट ${s.socket} खाली नहीं है।`);
    for (const x of r.sockets) if (x.battery === a.battery) x.battery = null;
    b.place = act === "take_out" ? "aside" : s ? "socket" : "shelf";
    if (s && act === "move_battery") s.battery = a.battery;
  } else return no("Nobody can do that here.", "यह यहाँ नहीं हो सकता।");
  const over = { PLUG_LOOSE: (n) => r.sockets[n - 1].plug === "in", ROW_TRIP: (n) => r.rowsUp[n - 1], MAIN_TRIP: () => r.main, CHARGER_HOT: (n) => !r.sockets[n - 1].covered };
  r.faults = r.faults.filter((f) => !over[f.id.split(":")[0]]?.(f.id.split(":")[1]));
  return [200, {}];
}
function sabotage(r, fault) {
  const [kind, n] = fault.split(":");
  const s = r.sockets[Number(n) - 1];
  r.faults.push({ id: fault, hidden: true });
  if (kind === "PLUG_LOOSE") s.plug = "loose";
  else if (kind === "ROW_TRIP") r.rowsUp[n - 1] = false;
  else if (kind === "WIRE_CUT") r.cut[n - 1] = true;
  else if (kind === "MAIN_TRIP") r.main = false;
  else if (kind === "GRID_CUT") r.light = false;
  else if (kind === "CHARGER_HOT") s.hot = s.covered = true;
  else if (kind === "CHARGER_DEAD") s.dead = true;
}
function repair(r) {
  r.light = r.main = true;
  r.rowsUp = [true, true, true];
  r.cut = [false, false, false];
  r.faults = [];
  for (const s of r.sockets) Object.assign(s, { plug: "in", on: true, hot: false, covered: false, dead: false });
}

setInterval(() => {
  for (const r of rooms.values()) {
    if (r.paused) continue;
    const dt = 0.25 * r.speed;
    r.clock += dt * 1000;
    for (const s of r.sockets) {
      const b = r.batteries.find((x) => x.battery === s.battery);
      if (b && flows(r, s)) b.soc = b.soc > 0.9 ? 0.2 : b.soc + dt * 0.00016;
    }
    if (r.kind === "city" && r.clock >= r.next) (r.next = r.clock + 30000), round(r);
  }
}, 250);

const SAMPLE = JSON.parse(await (await import("node:fs/promises")).readFile(new URL("./results.json", import.meta.url), "utf8"));

createServer(async (q, a) => {
  const cors = { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*" };
  const send = (status, body) => a.writeHead(status, { "content-type": "application/json", ...cors }).end(JSON.stringify(body));
  const stream = (f) => {
    a.writeHead(200, { "content-type": "text/event-stream", "cache-control": "no-store", ...cors });
    const t = setInterval(() => a.write(`data: ${JSON.stringify(f())}\n\n`), 250);
    q.on("close", () => clearInterval(t));
  };
  if (q.method === "OPTIONS") return a.writeHead(204, cors).end();
  const chunks = [];
  for await (const x of q) chunks.push(x);
  const raw = Buffer.concat(chunks).toString();
  const p = new URL(q.url, "http://x").pathname.split("/").filter(Boolean);
  if (p[0] === "api" && p[1] === "hear") return send(501, { error: { code: "no_recogniser", message_en: "No recogniser.", message_hi: "सुनने की सुविधा नहीं।" } });
  const body = raw ? JSON.parse(raw) : {};
  if (p[0] === "api") {
    if (p[1] === "health") return send(200, { world: `http://localhost:${PORT}` });
    if (p[1] === "results") return send(200, SAMPLE);
    if (p[1] === "rooms" && p.length === 2) {
      const r = makeRoom(body);
      const tokens = Object.fromEntries(["control", "partner", "driver", "technician", "dock", "ingest"].map((k) => [k, `${r.code}.${k}`]));
      return send(200, { code: r.code, kind: r.kind, speed: r.speed, expires: "2026-12-30T14:00:00+05:30", tokens, layout: r.layout });
    }
    const [mine, role] = (q.headers.authorization ?? "").replace("Bearer ", "").split(".");
    const r = rooms.get(p[1] === "ingest" ? mine : p[2]);
    if (!r) return send(404, { error: { code: "room", message_en: "This room is gone.", message_hi: "यह कमरा अब नहीं है।" } });
    if (mine !== r.code) return send(403, { error: { code: "token", message_en: "This link belongs to another room.", message_hi: "यह लिंक दूसरे कमरे का है।" } });
    if (p[1] === "ingest") {
      for (const x of body.reports) r.docks[Number(x.battery.slice(-2))] = { mains: x.mains, soc: x.soc };
      r.clock = Date.now();
      round(r);
      return send(200, {});
    }
    if (p[3] === "live") return stream(() => state(r));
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
      if (body.event === "retire_socket") c.affected = c.affected.filter((n) => n !== body.socket);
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
  if (p[0] === "faults") return send(200, FAULTS);
  const r = rooms.get(p[1] ?? body.code);
  if (!r) return send(404, { error: { code: "room", message_en: "This room is gone.", message_hi: "यह कमरा अब नहीं है।" } });
  if (p[2] === "truth") return stream(() => truth(r));
  if (p[2] === "hands") return send(...hands(r, body.act, body.args));
  if (p[2] === "sabotage") sabotage(r, body.fault);
  if (p[2] === "repair") repair(r);
  if (p[2] === "clock") (r.speed = body.speed ?? r.speed), (r.paused = body.paused ?? r.paused);
  if (p[2] === "driver") {
    const d = r.drivers.find((x) => x.id === body.driver);
    if (d) Object.assign(d, { range_km: body.range_km ?? d.range_km });
    else r.drivers.push({ id: `D-${40 + r.drivers.length}`, lat: body.lat, lon: body.lon, heading: "S01", range_km: body.range_km, eta_min: 8, needs: 1 });
  }
  if (p[2] === "robot" && body.step) {
    const step = body.step;
    const lie = Math.random() < body.wrong_word;
    await new Promise((f) => setTimeout(f, 1500));
    const n = Number(step.args[0]);
    if (!lie && step.action === "REPLUG") hands(r, "plug", { socket: n });
    if (!lie && step.action === "RESET") hands(r, "lever", { which: step.args[0] === "main" ? "main" : n, up: true });
    const eye = step.action === "LOOK_BREAKER" ? !r.rowsUp[n - 1] : false;
    return send(200, step.waits_for === "word" ? { tap: eye !== lie ? "yes" : "no" } : lie ? { text: "ठीक है" } : { tap: "done" });
  }
  send(200, {});
}).listen(PORT, "127.0.0.1", () => console.log(`mock on ${PORT}`));
