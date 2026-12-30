import { expect, test } from "@playwright/test";
import { makeRoom, openStage } from "./help";

const FINE = /^ठीक है/;

test("time runs at 1 while the phone asks, and returns after the answer", async ({ page, request }) => {
  const room = await makeRoom(request);
  const speeds: number[] = [];
  page.on("request", (r) => r.url().endsWith("/clock") && r.method() === "POST" && speeds.push(r.postDataJSON().speed));
  await openStage(page, room);
  await expect(page.locator(".time")).toContainText("running at 30×");
  await room.pull();
  await expect(page.locator(".time")).toContainText("at 1× while the phone asks");
  await page.getByRole("button", { name: FINE }).click();
  await expect(page.locator(".time")).toContainText("running at 30×");
  await expect.poll(() => speeds.filter((s, i) => s !== speeds[i - 1]).slice(0, 3)).toEqual([30, 1, 30]);
});

test("the guide leads from a hidden fault over a lie to a measured repair in under 60 seconds", async ({ page, request }) => {
  const room = await makeRoom(request);
  await openStage(page, room, true);
  const start = Date.now();
  await page.getByRole("button", { name: /^Pull out plug \d+$/ }).click();
  await expect(page.locator(".guide")).toContainText("Now lie.");
  await page.getByRole("button", { name: FINE }).click();
  await expect(page.locator(".guide")).toContainText("did not believe you");
  expect(Date.now() - start).toBeLessThan(60_000);
  await page.getByRole("button", { name: /^Plug \d+: out/ }).click();
  await expect(page.locator(".guide")).toContainText("The current did.");
});

test("the robot partner repairs a fault without a touch", async ({ page, request }) => {
  const room = await makeRoom(request);
  await openStage(page, room);
  await page.getByRole("slider", { name: "How often the robot is wrong" }).fill("0");
  await page.getByRole("button", { name: "Let a robot partner do it" }).click();
  await room.pull();
  await expect(page.locator(".trace .closed")).toHaveCount(1, { timeout: 40_000 });
  expect((await room.look()).sockets[room.n - 1]!.plug).toBe("in"); // He did it in the world
});

test("the robot is asked again when the same step comes again", async ({ page, request }) => {
  const room = await makeRoom(request);
  await room.pull();
  const state = await room.live((s) => s.cases[0]?.step);
  // The service puts the same step again, with no pause in between: only the id differs.
  const step = state.cases[0]!.step!;
  await page.route("**/live*", (r) => r.fulfill({ contentType: "text/event-stream", body: `data: ${JSON.stringify(state)}\n\n` }));
  const asked: string[] = [];
  await page.route("**/robot", (r) => {
    asked.push(r.request().postDataJSON().step.action);
    return r.fulfill({ json: { on: true }, headers: { "access-control-allow-origin": "*" } });
  });
  await openStage(page, room);
  await page.getByRole("button", { name: "Let a robot partner do it" }).click();
  await expect.poll(() => asked).toEqual([step.action]);
  await page.waitForTimeout(3500); // The page has read the same state again by now
  expect(asked).toEqual([step.action]);
  step.id += "-again";
  await expect.poll(() => asked).toEqual([step.action, step.action]);
});

test("the shop stays whole while the world sends only what changed", async ({ page, request }) => {
  const room = await makeRoom(request);
  await openStage(page, room);
  const shops = page.locator("#where option");
  await expect(shops).toHaveCount(12);
  // Many messages later, at any moment
  for (let i = 0; i < 20; i++) {
    expect(await shops.count()).toBe(12);
    await page.waitForTimeout(200);
  }
});

test("a dead charger ends with a technician, whose word does not close the case either", async ({ page, request }) => {
  const room = await makeRoom(request);
  await openStage(page, room);
  await room.hide(`CHARGER_DEAD:${room.n}`);
  await page.getByRole("button", { name: /No, all fine/ }).click(); // Only a tap answers this one
  for (const text of ["प्लग", "चार्जर"]) {
    await expect(page.locator(".phone .say")).toContainText(text);
    await page.getByRole("button", { name: /I cannot/ }).click();
  }
  await expect(page.locator(".technician-line")).toContainText("Charger");
  const id = (await room.live((s) => s.cases[0])).cases[0]!.id;
  await request.post(`/api/rooms/${room.code}/technician/${id}`, { data: { event: "done" }, headers: { authorization: `Bearer ${room.tokens.technician}` } });
  await page.waitForTimeout(4000);
  await expect(page.locator(".trace .closed")).toHaveCount(0);
  await page.getByRole("button", { name: "Let the technician repair it now" }).click();
  await expect(page.locator(".trace .closed")).toHaveCount(1);
});

test("a socket out of service is taped off in the shop", async ({ page, request }) => {
  const room = await makeRoom(request);
  await room.pull();
  await page.goto(`#/control/${room.code}/${room.tokens.control}`);
  await page.getByRole("button", { name: "Take out of service" }).click();
  await expect.poll(async () => (await room.look()).sockets.filter((s) => s.closed).map((s) => s.socket)).toEqual([room.n]);
  await page.goto("about:blank"); // A new document, so that the stage finds this room
  await openStage(page, room);
  await expect(page.locator(".tape")).toHaveCount(1);
  await expect(page.getByRole("button", { name: `Plug ${room.n}: out, out of service` })).toBeVisible();
});

test("a judge's own driver gets a decision, and a shorter range changes it", async ({ page, request }) => {
  const room = await makeRoom(request);
  await room.pull();
  await page.addInitScript((r) => sessionStorage.setItem("theek-room-city", r), JSON.stringify(room));
  await page.goto("#/map");
  const card = page.locator("aside h2");
  await page.getByRole("combobox", { name: "Near which station" }).selectOption(room.id);
  await page.getByRole("button", { name: "Put", exact: true }).click();
  await expect(card).toHaveText("D-901: Go to Mill Gate");
  await page.getByRole("slider").fill("2");
  await expect(card).toHaveText("D-901: Come, a pair is held");
  await page.getByRole("button", { name: "Put a new driver on the map" }).click();
  await page.locator(".map-box svg").click({ position: { x: 200, y: 300 } });
  await expect(card).toContainText(/D-902: (Come|Go)/);
});

test("what the product tells a driver reaches him in the world", async ({ page, request }) => {
  const room = await makeRoom(request);
  await room.pull();
  await page.addInitScript((r) => sessionStorage.setItem("theek-room-city", r), JSON.stringify(room));
  const sent = page.waitForResponse((r) => r.url().endsWith("/tell") && r.request().postDataJSON().kind === "redirect", { timeout: 40_000 });
  await page.goto("#/map");
  const answer = await sent;
  expect(answer.request().postDataJSON()).toMatchObject({ kind: "redirect", station: "S02" });
  expect(await answer.json()).toEqual({ follows: true });
});

test("a plug pushed in just before the next question is still measured at full speed", async ({ page, request }) => {
  const room = await makeRoom(request);
  await openStage(page, room);
  await room.pull();
  await expect(page.locator(".phone .say")).toContainText("धुआं");
  await page.getByRole("button", { name: FINE }).click();
  await page.waitForTimeout(3000); // Two or three reports after his words, before the next question
  await expect(page.locator(".trace .measured")).toHaveCount(0);
  await page.getByRole("button", { name: `Plug ${room.n}: out` }).click();
  await expect(page.locator(".trace .asked")).toHaveCount(2); // The question came in between
  await expect(page.locator(".trace .closed")).toHaveCount(1, { timeout: 12_000 }); // 90 seconds at 1x
});
