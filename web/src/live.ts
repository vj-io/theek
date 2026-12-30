// Talking to the two servers. `product` and `world` never mix: only the shop, the stage's controls and the map's hands use `world`.
import { useCallback, useEffect, useRef, useState } from "react";
import type { BatteryReport, Health, Live, Room, TrueStation, Truth } from "./contract";

export class Refused extends Error {
  constructor(
    readonly status: number,
    readonly en: string,
    readonly hi: string,
  ) {
    super(en);
  }
}

async function call<T>(url: string, token?: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined && !(body instanceof Blob)) headers["Content-Type"] = "application/json";
  let res: Response;
  try {
    res = await fetch(url, {
      method: body === undefined ? "GET" : "POST",
      headers,
      body: body === undefined ? undefined : body instanceof Blob ? body : JSON.stringify(body),
    });
  } catch {
    throw new Refused(0, "No connection. Nothing was sent.", "कनेक्शन नहीं है। कुछ भेजा नहीं गया।");
  }
  const data = await res.json().catch(() => null);
  if (!res.ok)
    throw new Refused(
      res.status,
      data?.error?.message_en ?? "That did not work. Try once more.",
      data?.error?.message_hi ?? "यह नहीं हुआ। एक बार फिर कीजिए।",
    );
  return data as T;
}

export const product = <T>(path: string, token?: string, body?: unknown) => call<T>(`/api${path}`, token, body);
/** What a battery or a driver's phone would report. The same door as for every other sender, so it is not under /api. */
export const ingest = (token: string, body: { reports: BatteryReport[]; drivers: object[] }) => call("/ingest", token, body);

let health: Promise<Health> | undefined;
export const worldAddress = async () => {
  health ??= product<Health>("/health").catch(() => {
    health = undefined;
    return {};
  });
  return (await health).world ?? null;
};
export async function world<T>(path: string, body?: unknown): Promise<T> {
  const base = await worldAddress();
  if (!base) throw new Refused(0, "No demo shop is running with this service.", "इस सर्विस के साथ डेमो दुकान नहीं चल रही।");
  return call<T>(base + path, undefined, body);
}

export interface Stream<T> {
  data: T | null;
  lost: boolean;
  at: Date | null;
  turn: number; // How often the line has come back
  gone: Refused | null; // The server answered and said no: asking again will not help
}

/**
 * Server-sent events by fetch, because EventSource cannot send the token. Reconnects by itself.
 * `merge` is for a stream whose later messages carry only what changed. It must be the same function at every render.
 */
export function useStream<T>(url: string | null, token?: string, merge?: (old: T | null, next: T) => T): Stream<T> {
  const [s, set] = useState<Stream<T>>({ data: null, lost: false, at: null, turn: 0, gone: null });
  useEffect(() => {
    if (!url) return;
    const stop = new AbortController();
    let link = new AbortController();
    const cut = () => link.abort();
    window.addEventListener("offline", cut);
    void (async () => {
      while (!stop.signal.aborted) {
        link = new AbortController();
        try {
          const res = await fetch(url, {
            headers: token ? { Authorization: `Bearer ${token}` } : {},
            signal: AbortSignal.any([stop.signal, link.signal]),
          });
          if (res.status >= 400 && res.status < 500 && res.status !== 429) {
            const e = (await res.json().catch(() => null))?.error;
            if (token) forget(token);
            set((o) => ({ ...o, lost: false, gone: new Refused(res.status, e?.message_en ?? "This link does not work any more.", e?.message_hi ?? "यह लिंक अब काम नहीं करता।") }));
            return;
          }
          const reader = res.body!.pipeThrough(new TextDecoderStream()).getReader();
          let buffer = "";
          for (;;) {
            const { done, value } = await reader.read();
            if (done) break;
            buffer += value.replaceAll("\r", "");
            const parts = buffer.split("\n\n");
            buffer = parts.pop()!;
            const news = parts
              .map((p) => p.split("\n").filter((l) => l.startsWith("data:")).map((l) => l.slice(5)).join("\n"))
              .filter(Boolean)
              .slice(merge ? 0 : -1)
              .map((text) => JSON.parse(text) as T);
            if (!news.length) continue;
            set((o) => ({ data: merge ? news.reduce(merge, o.data) : news[0]!, lost: false, at: new Date(), turn: o.turn + Number(o.lost), gone: null }));
          }
        } catch {
          // The line below says it to the reader; the loop tries again.
        }
        if (stop.signal.aborted) return;
        set((o) => ({ ...o, lost: true }));
        await new Promise((r) => setTimeout(r, 1500));
      }
    })();
    return () => {
      window.removeEventListener("offline", cut);
      stop.abort();
    };
  }, [url, token, merge]);
  return s;
}

const KEY = (kind: string) => `theek-room-${kind}`;
/** The service has ended the room of this link, so the tab must not open it again. */
const forget = (token: string) => {
  for (const key of [KEY("city"), KEY("table")]) if (sessionStorage.getItem(key)?.includes(`"${token}"`)) sessionStorage.removeItem(key);
};
export const savedRoom = (kind: Room["kind"]): Room | null => {
  const room = JSON.parse(sessionStorage.getItem(KEY(kind)) ?? "null") as Room | null;
  return room && Date.parse(room.expires) > Date.now() ? room : null;
};

// A start of the simulated city in which two drivers head for the first shop within minutes. Any other number works too.
const SEED = 86;

export async function makeRoom(kind: Room["kind"], speed: number): Promise<Room> {
  const room = await product<Room>("/rooms", undefined, { kind, speed });
  if (kind === "city" && (await worldAddress()))
    await world("/rooms", { code: room.code, ingest_token: room.tokens.ingest, seed: SEED, speed, layout: room.layout, full: true });
  sessionStorage.setItem(KEY(kind), JSON.stringify(room));
  return room;
}

// One request per kind, even when React mounts twice.
const pending = new Map<string, Promise<Room>>();

/** The room of this tab, or a new one. */
export function useRoom(kind: Room["kind"], wanted = true) {
  const [room, set] = useState<Room | null>(() => (wanted ? savedRoom(kind) : null));
  const [error, setError] = useState<Refused | null>(null);
  const renew = useCallback(() => {
    let p = pending.get(kind);
    if (!p) {
      p = makeRoom(kind, kind === "city" ? 30 : 1).finally(() => pending.delete(kind));
      pending.set(kind, p);
    }
    return p.then((r) => {
      setError(null);
      set(r);
    }, setError);
  }, [kind]);
  useEffect(() => {
    if (wanted && !room && !error) void renew();
  }, [wanted, room, error, renew]);
  return { room, error, renew };
}

/** Code and token from the page link, else from this tab's room. */
export function useAccess(role: keyof Room["tokens"], code?: string, token?: string) {
  const own = useRoom("city", !token);
  if (code && token) return { code, token, error: null };
  return { code: own.room?.code, token: own.room?.tokens[role], error: own.error, renew: own.renew };
}
/** A partner's token is for the whole room, so his page says which station it shows. */
export const liveUrl = (code?: string | null, station?: string) => (code ? `/api/rooms/${code}/live${station ? `?station=${station}` : ""}` : null);

// ---- The demo world, for the shop, the stage's controls and the map's hands ----

const byId = <T extends { id: string }>(old: T[] = [], changed: T[]) => {
  const all = new Map(old.map((x) => [x.id, x]));
  for (const x of changed) all.set(x.id, x);
  return [...all.values()];
};
const mergeTruth = (old: Truth | null, m: Truth): Truth => ({
  ...m,
  stations: byId<TrueStation>(old?.stations, m.stations),
  drivers: byId(old?.drivers, m.drivers),
  said: [...(old?.said ?? []), ...m.said].slice(-50),
});
/** null while it is not known whether a world runs, "" when none does. */
export function useWorld() {
  const [base, setBase] = useState<string | null>(null);
  useEffect(() => void worldAddress().then((a) => setBase(a ?? "")), []);
  return base;
}
export function useTruth(code: string) {
  const base = useWorld();
  const stream = useStream<Truth>(base ? `${base}/rooms/${code}/truth` : null, undefined, mergeTruth);
  return { base, truth: stream.data, stream };
}

export interface Told {
  key: string;
  driver: string;
  from: string | null;
  decision: NonNullable<Live["drivers"][number]["decision"]>;
  follows: boolean;
}
/** Passes each new decision of the product on to the driver in the world. Returns the last ones, newest first. */
export function useTell(code: string | undefined, on: boolean, drivers: Live["drivers"] | undefined) {
  const last = useRef(new Map<string, string>());
  const [told, setTold] = useState<Told[]>([]);
  useEffect(() => {
    if (!on || !code || !drivers) return;
    for (const id of last.current.keys()) if (!drivers.some((d) => d.id === id)) last.current.delete(id);
    for (const { id, heading, decision } of drivers) {
      const key = decision && `${decision.kind} ${decision.station}`;
      if (!key || last.current.get(id) === key) continue;
      last.current.set(id, key);
      world<{ follows: boolean }>(`/rooms/${code}/tell`, { driver: id, kind: decision.kind, station: decision.station }).then(
        ({ follows }) => setTold((o) => [{ key: `${id} ${key}`, driver: id, from: heading, decision, follows }, ...o.filter((x) => x.driver !== id)].slice(0, 40)),
        () => {}, // He has arrived in the meantime
      );
    }
  }, [code, on, drivers]);
  return told;
}
