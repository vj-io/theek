import type { APIRequestContext, Page } from "@playwright/test";
import type { Health, Room, Truth } from "../src/contract";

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
  /** What is true in the shop now. The first message of the stream is whole. */
  const look = async () => {
    const stop = new AbortController();
    const res = await fetch(`${world}/rooms/${code}/truth`, { signal: stop.signal });
    let text = "";
    for await (const part of res.body!.pipeThrough(new TextDecoderStream())) if ((text += part).includes("\n\n")) break;
    stop.abort();
    return (JSON.parse(text.slice(5, text.indexOf("\n\n"))) as Truth).stations.find((s) => s.id === id)!;
  };
  if (kind === "city") {
    await stopLast();
    await post("/rooms", { code, ingest_token: tokens.ingest, seed: 86, speed, layout });
    stopLast = () => fetch(`${world}/rooms/${code}/clock`, { method: "POST", headers: { "Content-Type": "application/json" }, body: '{"paused":true}' }).then(() => {});
  }
  // Sockets that charge now, the emptiest battery first
  const shop = kind === "city" ? await look() : null;
  const soc = (b: string | null) => shop!.batteries.find((x) => x.id === b)!.soc;
  const busy = shop?.sockets.filter((s) => s.charges).toSorted((a, b) => soc(a.battery) - soc(b.battery)) ?? [];
  return {
    ...room,
    id,
    look,
    busy: busy.map((s) => ({ n: s.socket, battery: s.battery!.slice(-2) })),
    empty: shop?.sockets.find((s) => !s.battery)?.socket ?? 0,
    /** The socket in which the tests hide their faults */
    n: busy[0]?.socket ?? 0,
    hide: (fault: string) => post(`/rooms/${code}/sabotage`, { station: id, fault }),
    hands: (act: string, args: object) => post(`/rooms/${code}/hands`, { station: id, act, args }),
    pull: () => post(`/rooms/${code}/hands`, { station: id, act: "unplug", args: { socket: busy[0]!.socket } }),
  };
}
export type TestRoom = Awaited<ReturnType<typeof makeRoom>>;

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
