import { expect, test } from "@playwright/test";
import { makeRoom, openStage } from "./help";

test("time runs at 1 while the phone asks, and returns after the answer", async ({ page, request }) => {
  const room = await makeRoom(request);
  const speeds: number[] = [];
  page.on("request", (r) => r.url().endsWith("/clock") && r.method() === "POST" && speeds.push(r.postDataJSON().speed));
  await openStage(page, room);
  await expect(page.locator(".time")).toContainText("running at 30×");
  await room.hide("PLUG_LOOSE:4");
  await expect(page.locator(".time")).toContainText("at 1× while the phone asks");
  await page.getByRole("button", { name: /^ठीक है/ }).click();
  await expect(page.locator(".time")).toContainText("running at 30×");
  expect(speeds.filter((s, i) => s !== speeds[i - 1]).slice(0, 3)).toEqual([30, 1, 30]);
});

test("the guide leads from a hidden fault over a lie to a measured repair in under 60 seconds", async ({ page, request }) => {
  const room = await makeRoom(request);
  await openStage(page, room, true);
  const start = Date.now();
  await page.getByRole("button", { name: "Loosen plug 4" }).click();
  await expect(page.locator(".guide")).toContainText("Now lie.");
  await page.getByRole("button", { name: /^ठीक है/ }).click();
  await expect(page.locator(".guide")).toContainText("did not believe you");
  expect(Date.now() - start).toBeLessThan(60_000);
  await page.getByRole("button", { name: "Plug 4: half out" }).click();
  await expect(page.locator(".guide")).toContainText("The current did.");
});

test("the robot partner repairs a fault without a touch", async ({ page, request }) => {
  const room = await makeRoom(request);
  await openStage(page, room);
  await page.getByRole("slider", { name: "How often the robot is wrong" }).fill("0");
  await page.getByRole("button", { name: "Let a robot partner do it" }).click();
  await room.hide("PLUG_LOOSE:7");
  await expect(page.locator(".trace .closed")).toHaveCount(1, { timeout: 30_000 });
});

test("a dead charger ends with a technician, whose word does not close the case either", async ({ page, request }) => {
  const room = await makeRoom(request);
  await openStage(page, room);
  await room.hide("CHARGER_DEAD:4");
  for (const n of [0, 1, 2]) {
    await expect(page.locator(".phone .say")).toContainText(["धुआँ", "सॉकेट 4", "चार्जर 4"][n]!);
    await page.getByRole("button", { name: /I cannot/ }).click();
  }
  await expect(page.locator(".technician-line")).toContainText("Charger");
  await request.post(`/api/rooms/${room.code}/technician/C1`, { data: { event: "done" }, headers: { authorization: `Bearer ${room.tokens.technician}` } });
  await page.waitForTimeout(4000);
  await expect(page.locator(".trace .closed")).toHaveCount(0);
  await page.getByRole("button", { name: "Let the technician repair it now" }).click();
  await expect(page.locator(".trace .closed")).toHaveCount(1);
});

test("on the map a shorter range changes the decision, and a new driver gets one", async ({ page, request }) => {
  const room = await makeRoom(request);
  await room.hide("PLUG_LOOSE:4");
  await page.addInitScript((r) => sessionStorage.setItem("theek-room-city", r), JSON.stringify(room));
  await page.goto("#/map");
  const card = page.locator("aside h2");
  await expect(card).toHaveText("D-12: Go to Mill Gate");
  await page.getByRole("slider").fill("2");
  await expect(card).toHaveText("D-12: Come, a pair is held");
  const drivers = page.locator(".drivers li");
  const before = await drivers.count();
  await page.getByRole("button", { name: "Put a new driver on the map" }).click();
  await page.locator(".map-box svg").click({ position: { x: 200, y: 300 } });
  await expect(drivers).toHaveCount(before + 1);
});

test("a plug pushed in just before the next question is still measured at full speed", async ({ page, request }) => {
  const room = await makeRoom(request);
  await openStage(page, room);
  await room.hide("PLUG_LOOSE:4");
  await expect(page.locator(".phone .say")).toContainText("धुआँ");
  await page.getByRole("button", { name: /^ठीक है/ }).click();
  await page.waitForTimeout(3000); // Two or three reports after his words, before the next question
  await expect(page.locator(".trace .measured")).toHaveCount(0);
  await page.getByRole("button", { name: "Plug 4: half out" }).click();
  await expect(page.locator(".trace .asked")).toHaveCount(2); // The question came in between
  await expect(page.locator(".trace .closed")).toHaveCount(1, { timeout: 12_000 }); // 90 seconds at 1x
});

test("the robot also answers when the same step is asked again", async ({ page, request }) => {
  const room = await makeRoom(request);
  const steps: string[] = [];
  await page.route("**/robot", (r) => {
    steps.push(r.request().postDataJSON().step.id);
    return r.fulfill({ json: { text: "ठीक है" }, headers: { "access-control-allow-origin": "*" } });
  });
  await openStage(page, room);
  await page.getByRole("button", { name: "Let a robot partner do it" }).click();
  await room.hide("PLUG_LOOSE:4");
  await expect.poll(() => steps.length, { timeout: 20_000 }).toBeGreaterThan(1);
  expect(steps[1]).toBe(steps[0]);
});
