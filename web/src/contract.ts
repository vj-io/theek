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
  clips: string[];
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
  world?: string | null; // Assumed: only set when a world runs with this product for the demo
}

// ---- The world. Only the shop and the map's hands may use what is below. ----

export interface Fault {
  id: string;
  title_en: string;
  title_hi: string;
  scope: "station" | "row" | "socket" | "battery" | "area";
  sealed: boolean;
}
// Assumed: section 8 names the things in the truth stream, not their fields.
export interface TrueSocket {
  socket: number;
  plug: "in" | "loose" | "out";
  switch_on: boolean;
  lamp: boolean;
  hot: boolean;
  covered: boolean;
  battery: string | null;
  current_a: number;
}
export interface TrueBattery {
  battery: string;
  soc: number;
  place: "socket" | "shelf" | "aside";
  current_a: number;
}
export interface TrueStation {
  id: string;
  light: boolean;
  main_up: boolean;
  rows_up: boolean[];
  sockets: TrueSocket[];
  batteries: TrueBattery[];
  faults: { id: string; hidden: boolean }[];
}
export interface Truth {
  clock: string;
  speed: number;
  paused: boolean;
  stations: TrueStation[];
  ghost?: Score | null;
}
export type Hand =
  | { act: "unplug" | "plug" | "clear_air"; args: { socket: number } }
  | { act: "move_battery"; args: { battery: string; socket: number | "shelf" } }
  | { act: "lever"; args: { which: "main" | 1 | 2 | 3; up: boolean } }
  | { act: "charger_switch"; args: { socket: number; on: boolean } }
  | { act: "take_out"; args: { battery: string } };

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
