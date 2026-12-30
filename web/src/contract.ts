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
  asked_at: string | null; // null before any battery has reported
  waits_for: "word" | "current";
  seconds_left: number | null; // null for the stop script: it has no end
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
  claim?: Claim; // Only on "heard"
}
export interface Proof {
  socket: number;
  battery: string | null;
  reports: number;
  needed: number;
  ok: boolean;
  basis: "current" | "mains";
}
export interface Technician {
  state: string;
  part: string;
  brief: string;
  brief_hi: string;
  eta_min: number | null;
}
export interface Case {
  id: string;
  station: string;
  opened: string;
  state: CaseState;
  opened_by: "batteries" | "partner";
  affected: number[]; // Sockets known to be down. Empty while nobody knows which: then `proof` has all of them
  belief: Belief[];
  unknown_p: number | null;
  step: Step | null;
  trace: Trace[];
  proof: Proof[];
  retired: number[]; // Out of service until a technician has been there
  technician: Technician | null;
  line: Line;
  reliability: number | null;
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

// Every role gets this one shape. What a role may not see is an empty list, null or "".
export interface Live {
  v: number;
  room: string;
  clock: string | null; // null before any battery has reported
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
export interface Reply {
  reply_hi: string;
  reply_en: string;
}
export interface Said extends Reply {
  understood: Claim[];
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

// ---- GET /results: an object from file name to the content of that file in results/. ----

export interface Share {
  share: number;
  lo: number;
  hi: number;
}
export interface Comparison {
  cases: number; // for each mix
  mixes: {
    mix: string;
    points: {
      error: number;
      word: Share;
      current: Share;
      diff: Share; // current less word
      says: string;
      told?: Share; // The same agent as "word", but it knows how often this partner is right
      diff_told?: Share;
      says_told?: string;
      closed_dead?: { word: Share; current: Share; diff: Share; says: string }; // Closed while a socket was still dead. diff: word less current
    }[];
  }[];
}
export interface SideEffects {
  tables: {
    mix: string;
    error: number;
    arms: string[];
    rows: { measure: string; unit: string; better: "low" | "high"; values: (number | null)[] }[];
  }[];
}
/** tools/evaluate_again.py: the product once more on the same cases, after a fix */
export interface SecondRun {
  tables: { mix: string; opened: number; rows: { measure: string; unit: string; published: number | null; after_fix: number | null }[] }[];
}
export interface LoadTest {
  batteries: number;
  reports_per_s: number;
  third_reading_to_open_case_s: { p50: number; p95: number; max: number };
  machine: string;
}
export interface WordsTest {
  sentences: number;
  by_form: Record<"deva" | "latin" | "en" | "mix", { right: number; unknown?: number; wrong?: number }>;
  danger: { sentences: number; missed: number };
  false_alarm: { sentences: number; raised: number };
}
export type Results = {
  "comparison.json"?: Comparison & { sample?: boolean };
  "side.json"?: SideEffects;
  "product-after-fix.json"?: SecondRun;
  "load.json"?: LoadTest;
  "words-third-rules.json"?: WordsTest;
  "words-third-model.json"?: WordsTest;
};
