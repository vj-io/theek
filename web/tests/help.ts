import type { APIRequestContext, Page } from "@playwright/test";
import type { Health, Room } from "../src/contract";

/** A room of its own for each test, made through the two public doors. */
export async function makeRoom(request: APIRequestContext, kind: Room["kind"] = "city", speed = 60) {
  const room: Room = await (await request.post("/api/rooms", { data: { kind, speed } })).json();
  const { world }: Health = await (await request.get("/api/health")).json();
  const { code, tokens, layout } = room;
  if (kind === "city") await request.post(`${world}/rooms`, { data: { code, ingest_token: tokens.ingest, seed: 1, speed, layout } });
  const id = layout.stations[0]!.id;
  return {
    ...room,
    id,
    hide: (fault: string) => request.post(`${world}/rooms/${code}/sabotage`, { data: { station: id, fault } }),
    hands: (act: string, args: object) => request.post(`${world}/rooms/${code}/hands`, { data: { station: id, act, args } }),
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
  await page.getByRole("button", { name: "Plug 4: in" }).waitFor();
}
