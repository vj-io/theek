import { type APIRequestContext, expect, type Page } from "@playwright/test";
import type { Health, Live, Room, Truth } from "../src/contract";

export const base = process.env.THEEK_URL ?? `http://localhost:${process.env.THEEK_PORT ?? 8000}/`;

// The world works for every room that is not paused, so a worker stops its last one before it makes the next.
let stopLast = async () => {};

/** A room of its own for each test, made through the two public doors. */
export async function makeRoom(request: APIRequestContext, kind: Room["kind"] = "city", speed = 60) {
  const room: Room = await (await request.post("/api/rooms", { data: { kind, speed } })).json();
  const { world }: Health = await (await request.get("/api/health")).json();
  const { code, tokens, layout } = room;
  const id = layout.stations[0]!.id;
  const post = async (path: string, data: object) => {
    const r = await request.post(`${world}${path}`, { data });
    if (!r.ok()) throw new Error(`${path}: ${r.status()} ${await r.text()}`);
  };
  /** The first message of a stream that fits */
  const first = async <T>(url: string, fits: (m: T) => unknown, headers = {}): Promise<T> => {
    const stop = new AbortController();
    let text = "";
    try {
      const res = await fetch(url, { headers, signal: stop.signal });
      for await (const part of res.body!.pipeThrough(new TextDecoderStream())) {
        const all = (text + part).split("\n\n");
        text = all.pop()!;
        const found = all.filter((x) => x.startsWith("data:")).map((x) => JSON.parse(x.slice(5)) as T).find(fits);
        if (found) return found;
      }
      throw new Error(`${url} ended`);
    } finally {
      stop.abort();
    }
  };
  /** What is true in the shop now. The first message of the stream is whole. */
  const look = async () => (await first<Truth>(`${world}/rooms/${code}/truth`, () => true)).stations.find((s) => s.id === id)!;
  const live = (fits: (s: Live) => unknown) => first<Live>(new URL(`/api/rooms/${code}/live`, base).href, fits, { authorization: `Bearer ${tokens.control}` });
  if (kind === "city") {
    await stopLast();
    await post("/rooms", { code, ingest_token: tokens.ingest, seed: 86, speed, layout });
    stopLast = () => fetch(`${world}/rooms/${code}/clock`, { method: "POST", headers: { "Content-Type": "application/json" }, body: '{"paused":true}' }).then(() => {});
  }
  /** He taps an answer to the open step, without a page. */
  const tap = async (answer: string) => {
    const step = (await live((s) => s.cases[0]?.step)).cases[0]!.step!;
    const headers = { authorization: `Bearer ${tokens.partner}` };
    expect((await request.post(`/api/rooms/${code}/partner/${id}/answer`, { data: { step: step.id, tap: answer }, headers })).ok()).toBe(true);
  };
  /** Every battery has said that it charges. One that never did cannot be seen to stop. */
  const reported = async () => {
    const start = Date.parse((await live((s) => s.clock)).clock!);
    await live((s) => Date.parse(s.clock!) >= start + 60_000);
  };
  // Sockets that charge now, the emptiest battery first
  const shop = kind === "city" ? await look() : null;
  const soc = (b: string | null) => shop!.batteries.find((x) => x.id === b)!.soc;
  const busy = shop?.sockets.filter((s) => s.charges).toSorted((a, b) => soc(a.battery) - soc(b.battery)) ?? [];
  return {
    ...room,
    id,
    world: world!,
    clock: (to: object) => post(`/rooms/${code}/clock`, to),
    look,
    live,
    reported,
    tap,
    danger: () => request.post(`/api/rooms/${code}/partner/${id}/danger`, { data: {}, headers: { authorization: `Bearer ${tokens.partner}` } }),
    busy: busy.map((s) => ({ n: s.socket, battery: s.battery!.slice(-2) })),
    empty: shop?.sockets.find((s) => !s.battery)?.socket ?? 0,
    /** The socket in which the tests hide their faults */
    n: busy[0]?.socket ?? 0,
    hide: async (fault: string) => {
      await reported();
      await post(`/rooms/${code}/sabotage`, { station: id, fault });
    },
    hands: (act: string, args: object) => post(`/rooms/${code}/hands`, { station: id, act, args }),
    pull: async () => {
      await reported();
      await post(`/rooms/${code}/hands`, { station: id, act: "unplug", args: { socket: busy[0]!.socket } });
    },
  };
}
export type TestRoom = Awaited<ReturnType<typeof makeRoom>>;

/** One battery stopped, so the phone asks for its socket, then about smoke. He answers both as it is. */
export async function answerHonestly(page: Page, room: TestRoom, upTo: "smoke" | "plug" = "plug") {
  const say = page.locator(".phone-say .say");
  await expect(say).toContainText("नंबर दबाइए");
  await page.locator(".answers").getByRole("button", { name: String(room.n), exact: true }).click();
  await expect(say).toContainText("धुआं");
  if (upTo === "smoke") return;
  await noSmoke(page);
}

/** No smoke. Then the agent may want to compare two batteries first; he carries none, so it asks for the plug. */
export async function noSmoke(page: Page) {
  const say = page.locator(".phone-say .say");
  await page.getByRole("button", { name: /No, all fine/ }).click();
  await expect(say).toContainText("सॉकेट");
  await expect(async () => {
    if (!(await say.textContent())!.includes("प्लग")) await page.locator(".phone-always").getByRole("button", { name: /I cannot/ }).click();
    await expect(say).toContainText("प्लग", { timeout: 1500 });
  }).toPass();
}

/** He can do nothing himself. The agent asks for other steps for a while, then it sends somebody. */
export async function untilTechnician(page: Page, room: TestRoom) {
  await answerHonestly(page, room);
  const sent = async () => !!(await room.live(() => true)).cases[0]?.technician;
  await expect(async () => {
    if (!(await sent())) await page.locator(".phone-always").getByRole("button", { name: /I cannot/ }).click({ timeout: 1000 });
    expect(await sent()).toBe(true);
  }).toPass({ timeout: 60_000 });
}

/** Open the stage in this room, without the guide unless asked for. */
export async function openStage(page: Page, room: Room, guide = false) {
  await page.addInitScript(
    ([r, g]) => {
      sessionStorage.setItem("theek-room-city", r as string);
      if (!g) sessionStorage.setItem("theek-guide", "done");
    },
    [JSON.stringify(room), guide] as const,
  );
  await page.goto("#/stage");
  await page.locator(".cell").nth(11).waitFor();
}

/** The page's live stream in the hands of the test: a state, a lost connection, or the news that the link is dead. */
export async function holdLine(page: Page) {
  await page.addInitScript(() => {
    const real = window.fetch;
    const bytes = (s: unknown) => new TextEncoder().encode(`data: ${JSON.stringify(s)}\n\n`);
    let out: ReadableStreamDefaultController | undefined;
    let [state, how]: [unknown, string] = [null, "open"];
    window.fetch = (url, init) => {
      if (!String(url).includes("/live")) return real(url, init);
      if (how === "lost") return Promise.reject(new TypeError("test"));
      const no = { error: { code: "bad_token", message_en: "This link is not valid any more.", message_hi: "यह लिंक अब मान्य नहीं है।" } };
      if (how === "dead") return Promise.resolve(Response.json(no, { status: 401 }));
      return Promise.resolve(new Response(new ReadableStream({ start: (c) => ((out = c), state && c.enqueue(bytes(state))) })));
    };
    Object.assign(window, {
      line: (to: string, next?: unknown) => {
        [state, how] = [next ?? state, to];
        if (to === "open") out?.enqueue(bytes(state));
        else if (to !== "back") out = void out?.close();
      },
    });
  });
  const line = (to: string, next?: unknown) => page.evaluate(([a, b]) => (window as unknown as { line: (a: string, b: unknown) => void }).line(a as string, b), [to, next] as const);
  return { send: (s: Live) => line("open", s), lose: () => line("lost"), back: () => line("back"), kill: () => line("dead") };
}
/** Counts what a screen reader would be told: every change inside a live region. */
export const listen = (page: Page) =>
  page.evaluate(() => {
    const w = window as unknown as { told: string[] };
    w.told = [];
    new MutationObserver((all) => {
      for (const m of all) {
        const at = (m.target instanceof Element ? m.target : m.target.parentElement)?.closest("[aria-live],[role=status],[role=alert],[role=log]");
        if (at && at.getAttribute("aria-live") !== "off") w.told.push(`${at.className || at.tagName}: ${at.textContent}`);
      }
    }).observe(document.body, { subtree: true, childList: true, characterData: true });
  });
export const told = (page: Page) => page.evaluate(() => (window as unknown as { told: string[] }).told);
