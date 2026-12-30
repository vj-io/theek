// By hand from docs/CONTRACTS.md. A comment that starts with "Assumed" marks what the contracts leave open.

export type StationStatus = "ok" | "smaller" | "down" | "dark" | "hazard";
export type CaseState =
  | "working"
  | "waiting_power"
  | "waiting_technician"
  | "verifying"
  | "watching"
  | "closed"
  | "hazard"
  | "human";

export interface Tokens {
  control: string;
  partner: string;
  driver: string;
  technician: string;
  dock: string;
  ingest: string;
}
export interface LayoutStation {
  id: string;
  name: string;
  lat: number;
  lon: number;
  sockets: number;
  rows: number[][];
  feeder: string | null;
}
export interface Room {
  code: string;
  kind: "city" | "table";
  speed: number;
  expires: string;
  tokens: Tokens;
  layout: { stations: LayoutStation[] };
}

export interface Line {
  working: number;
  sockets: number;
  wanting: number;
  drawing: number;
  full: number;
  held: number;
  silent: number;
}
export interface Belief {
  cause: string;
  p: number;
}
export interface Tap {
  id: string;
  hi: string;
  en: string;
}
export interface Step {
  id: string;
  action: string;
  args: string[];
  say_hi: string;
  say_en: string;
  clips: string[]; // voice/{hi|en}/{name}.m4a, one after the other
  heard?: string | null; // A danger that was only heard: the words, asked back
  tap: Tap[];
  asked_at: string;
  waits_for: "word" | "current";
  seconds_left: number;
}
export interface Option {
  action: string;
  cost_min: number;
  chosen: boolean;
}
export type TraceKind =
  | "saw"
  | "asked"
  | "heard"
  | "measured"
  | "decided"
  | "refused"
  | "sent"
  | "closed"
  | "reopened";
export interface Trace {
  n: number;
  ts: string;
  kind: TraceKind;
  text_en: string;
  text_hi: string;
  belief: Belief[];
  options: Option[];
}
export interface Proof {
  socket: number;
  battery: string | null;
  reports: number;
  needed: number;
  ok: boolean;
  basis?: "current" | "mains"; // In types.py, missing in the case JSON of section 6
}
export interface Technician {
  state: string;
  part: string;
  brief: string;
  eta_min: number | null;
}
export interface Case {
  id: string;
  station: string;
  opened: string;
  state: CaseState;
  opened_by: "batteries" | "partner" | "driver";
  affected: number[];
  belief: Belief[];
  unknown_p: number;
  step: Step | null;
  trace: Trace[];
  proof: Proof[];
  technician: Technician | null;
  line: Line;
  reliability: number;
}
export interface Station {
  id: string;
  name: string;
  lat: number;
  lon: number;
  feeder: string | null;
  line: Line;
  status: StationStatus;
  case?: string | null;
}
export interface Driver {
  id: string;
  lat: number;
  lon: number;
  heading: string | null; // The station this driver heads for (section 2)
  range_km: number;
  eta_min: number;
  needs: number;
  decision: { kind: "keep" | "hold" | "redirect"; station: string; reason_hi: string; reason_en: string } | null;
}
export interface Score {
  arrived_ok: number;
  wasted: number;
  stranded: number;
}

// Assumed: every role gets this one shape. The service leaves out of the lists what the role may not see.
export interface Live {
  v: number;
  room: string;
  clock: string;
  speed: number;
  stations: Station[];
  cases: Case[];
  drivers: Driver[];
  learned: { mix: { cause: string; n: number }[]; partners: { station: string; right: number; asked: number }[] };
  score: Score;
}

export interface Claim {
  kind: "answer" | "done" | "cannot" | "fixed" | "hazard" | "where" | "unknown";
  value: string | null;
  socket?: number | null;
  battery?: string | null;
  confidence: number;
}
export interface Said {
  understood: Claim[];
  reply_hi: string;
  reply_en: string;
}
export interface BatteryReport {
  battery: string;
  station: string | null;
  ts: string;
  current_a: number | null;
  voltage_v: number | null;
  soc: number;
  temp_c: number | null;
  source: "sim" | "laptop" | "browser";
  mains: boolean | null;
}
export interface Health {
  world?: string | null; // The browser's address of the demo world, if there is one
}

// ---- The world. Only the shop and the map's hands may use what is below. ----

export interface Fault {
  id: string;
  title_en: string;
  title_hi: string;
  scope: "station" | "row" | "socket" | "battery" | "area";
  sealed: boolean;
}
// `station_truth` and `driver_truth` in src/world/server.py
export interface TrueLever {
  which: "main" | number; // The label beside it. It can be wrong
  up: boolean;
  looks_down: boolean; // Not up and not down: it stands in the middle
}
export interface TrueSocket {
  socket: number;
  row: number;
  battery: string | null;
  plug: "in" | "loose" | "out";
  charger: "ok" | "off" | "dead" | "stuck" | "hot";
  air_blocked: boolean;
  closed: boolean;
  lamp: boolean;
  charges: boolean;
}
export interface TrueBattery {
  id: string;
  place: number | "shelf" | "out";
  soc: number;
  amps: number;
  locked: boolean;
  silent: boolean;
}
export interface TrueStation {
  id: string;
  volts: number;
  lights: boolean;
  main: TrueLever;
  rows: TrueLever[];
  sockets: TrueSocket[];
  batteries: TrueBattery[];
  faults: Fault[]; // id with its place, for example PLUG_LOOSE:4
}
export interface TrueDriver {
  id: string;
  heading: string | null;
  stranded: boolean;
}
/** What the robot partner answered. `did` is truth: it stays in the world. */
export interface RobotSaid {
  n: number;
  station: string;
  step: string;
  claim: Omit<Claim, "confidence">;
}
/** The first message is whole. Later ones carry the stations and drivers that changed, and what was said since. */
export interface Truth {
  clock: string;
  speed: number;
  paused: boolean;
  score: Score;
  stations: TrueStation[];
  drivers: TrueDriver[];
  said: RobotSaid[];
}
export type Hand =
  | { act: "unplug" | "plug" | "clear_air"; args: { socket: number } }
  | { act: "move_battery"; args: { battery: string; socket: number | "shelf" } }
  | { act: "lever"; args: { which: "main" | number; up: boolean } }
  | { act: "charger_switch"; args: { socket: number; on: boolean } }
  | { act: "take_out"; args: { battery: string } }
  | { act: "close_socket"; args: { socket: number } };

// ---- GET /results. Assumed: an object from file name to the content of that file in results/. ----

export interface Share {
  share: number;
  lo: number;
  hi: number;
}
export interface Comparison {
  cases: number; // for each mix
  mixes: { mix: string; points: { error: number; word: Share; current: Share; diff: Share }[] }[];
}
export interface SideEffects {
  tables: {
    mix: string;
    error: number;
    arms: string[];
    rows: { measure: string; unit: string; better: "low" | "high"; values: (number | null)[] }[];
  }[];
}
export interface LoadTest {
  batteries: number;
  reports_per_s: number;
  seconds_to_case: number;
  machine: string;
}
export interface WordsTest {
  forms: { form: string; right: number; unknown: number; wrong: number }[];
  missed_danger: number;
  voice?: { form: string; right: number; unknown: number; wrong: number }[];
}
export type Results = {
  "comparison.json"?: Comparison & { sample?: boolean };
  "side.json"?: SideEffects;
  "load.json"?: LoadTest;
  "words.json"?: WordsTest;
};
