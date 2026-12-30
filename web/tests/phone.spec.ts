import { expect, test } from "@playwright/test";
import type { Live } from "../src/contract";
import { holdLine, listen, makeRoom, type TestRoom, told } from "./help";

const partner = (r: TestRoom) => `#/partner/${r.code}/${r.id}/${r.tokens.partner}`;
const FINE = /^ठीक है It is fine/;

test("the danger plate shows no open task, before and after the service knows", async ({ page, request }) => {
  const room = await makeRoom(request);
  await room.pull();
  let offline = true;
  await page.route("**/danger", (r) => (offline ? r.abort() : r.continue()));
  await page.goto(partner(room));
  await expect(page.locator(".phone-say .say")).toContainText("नंबर दबाइए"); // The open task
  await page.locator(".is-danger").click();
  const plate = page.getByRole("alert");
  for (const line of ["has not gone out yet", "The control room knows"]) {
    await expect(plate).toContainText(line);
    const text = await plate.innerText(); // Now: after a while the old task would go by itself
    expect(text).toContain("हाथ मत लगाइए");
    expect(text).toContain("do not touch anything");
    expect(text).not.toMatch(/नंबर|socket/);
    offline = false;
  }
});

test("a danger pressed without a connection outlives a reload, and not the control room's word", async ({ page, request }) => {
  const room = await makeRoom(request);
  let offline = true;
  await page.route("**/danger", (r) => (offline ? r.abort() : r.continue()));
  await page.goto(partner(room));
  await page.locator(".is-danger").click();
  const plate = page.getByRole("alert");
  await expect(plate).toContainText("has not gone out yet");
  await page.reload();
  await expect(plate).toContainText("DANGER");
  offline = false;
  await expect(plate).toContainText("The control room knows");
  const id = (await room.live((s) => s.cases[0]?.state === "hazard")).cases[0]!.id;
  await request.post(`/api/rooms/${room.code}/control/${id}`, { data: { event: "lift_hazard" }, headers: { authorization: `Bearer ${room.tokens.control}` } });
  await expect(page.getByRole("button", { name: FINE })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("button", { name: FINE })).toBeVisible();
  await expect(plate).toHaveCount(0);
});

/** A state of this room without a case, one with a case but no step, and one with a step */
async function states(room: TestRoom) {
  const idle = await room.live((s) => s.stations[0]!.line.drawing > 5);
  await room.pull();
  const asks = await room.live((s) => s.cases[0]?.step);
  const busy: Live = structuredClone(asks);
  busy.cases[0]!.step = null;
  return { idle: { ...idle, cases: [] }, busy, asks };
}

test("an old reply goes when the case changes, and when the connection comes back", async ({ page, request }) => {
  const room = await makeRoom(request);
  const { idle, busy } = await states(room);
  let offline = false;
  await page.route("**/answer", (r) => (offline ? r.abort() : r.fulfill({ json: { reply_hi: "पुराना जवाब", reply_en: "An old reply" } })));
  const line = await holdLine(page);
  await page.goto(partner(room));
  await line.send(idle);
  const saw = page.locator(".phone-saw");
  await page.getByRole("button", { name: FINE }).click();
  await expect(saw).toContainText("An old reply");
  await line.send(busy); // No step before, no step now, but a case
  await expect(page.locator(".phone-say")).toContainText("Looking at the batteries");
  await expect(saw).not.toContainText("An old reply");

  await line.lose();
  offline = true;
  await expect(page.locator(".lost")).toBeVisible();
  await page.getByRole("button", { name: FINE }).click();
  await expect(saw).toContainText("Nothing was sent");
  await line.back();
  await expect(page.locator(".lost")).toHaveCount(0);
  await expect(saw).not.toContainText("Nothing was sent");
});

test("an open page whose link has died says so, without a button and without another reason", async ({ page, request }) => {
  const room = await makeRoom(request);
  const { asks } = await states(room);
  const line = await holdLine(page);
  await page.goto(partner(room));
  await line.send(asks);
  await expect(page.getByRole("button", { name: FINE })).toBeVisible();
  await line.lose();
  await expect(page.locator(".lost")).toBeVisible();
  await line.kill();
  await expect(page.locator(".phone")).toContainText("This link is not valid any more.");
  await expect(page.getByRole("button")).toHaveCount(0);
  await expect(page.locator(".lost")).toHaveCount(0);

  await page.goto("about:blank");
  await page.goto(`/#/control/${room.code}/${room.tokens.control}`);
  await line.send(asks);
  await expect(page.locator(".case")).toBeVisible();
  await line.lose();
  await expect(page.locator(".lost")).toContainText("Connection lost");
  await line.kill();
  await expect(page.locator(".lost")).toHaveText("This link is not valid any more.");
});

test("before the first report nothing is full and nothing is down", async ({ page, request }) => {
  const room = await makeRoom(request, "table");
  await page.goto(partner(room));
  await expect(page.locator(".phone-say")).toContainText("Waiting for the batteries.");
  await expect(page.locator(".phone-line")).toHaveText("तैयार जोड़ी–");
  await expect(page.getByRole("meter")).toHaveAttribute("aria-valuetext", "कोई माप नहीं");
  await page.goto(`#/control/${room.code}/${room.tokens.control}`);
  await expect(page.locator(".control")).toContainText("Waiting for the batteries.");
  await expect(page.locator(".control")).not.toContainText("draws current");
});

test("the sentence is read out when the step or the state changes, not with every number", async ({ page, request }) => {
  const room = await makeRoom(request);
  const { idle, busy, asks } = await states(room);
  const less = structuredClone(idle);
  less.stations[0]!.line.drawing -= 1;
  const line = await holdLine(page);
  await page.goto(partner(room));
  await line.send(idle);
  const say = page.locator(".phone-say .say");
  const before = await say.textContent();
  await listen(page);
  await line.send(less);
  await expect(say).not.toHaveText(before!); // The number is there to see
  expect(await told(page)).toEqual([]);
  await line.send(busy);
  await line.send(asks);
  await expect(say).toContainText("नंबर दबाइए");
  expect((await told(page)).join()).toContain("नंबर दबाइए");
  const [sent, later] = [structuredClone(busy), structuredClone(busy)];
  for (const [s, eta_min] of [[sent, 40], [later, 39]] as const) Object.assign(s.cases[0]!, { state: "waiting_technician", technician: { state: "sent", part: "", brief: "", brief_hi: "", eta_min } });
  await line.send(sent);
  await expect(page.locator(".phone-more")).toContainText("In about 40 minutes");
  await listen(page);
  await line.send(later);
  await expect(page.locator(".phone-more")).toContainText("In about 39 minutes");
  expect(await told(page)).toEqual([]);
});

test("after an answer the keyboard stays in the phone", async ({ page, request }) => {
  const room = await makeRoom(request);
  await room.pull();
  await page.goto(partner(room));
  await page.locator(".answers.rack .rocker").nth(room.n - 1).focus();
  await page.keyboard.press("Enter");
  await expect(page.locator(".answers.rack")).toHaveCount(0);
  expect(await page.evaluate(() => document.activeElement?.className)).toBe("phone");
  await page.keyboard.press("Tab");
  expect(await page.evaluate(() => !!document.activeElement?.closest(".phone button"))).toBe(true);
});

test("the ten seconds of an old recording do not cut the next one", async ({ page, request }) => {
  const room = await makeRoom(request, "table");
  await page.addInitScript(() => {
    class Recorder {
      state = "inactive";
      mimeType = "audio/webm";
      onstop = () => {};
      start() { this.state = "recording"; }
      stop() { this.state = "inactive"; this.onstop(); }
    }
    Object.assign(window, { MediaRecorder: Recorder });
    Object.assign(navigator.mediaDevices, { getUserMedia: async () => new MediaStream() });
  });
  await page.clock.install();
  await page.route("**/hear*", (r) => (r.request().postDataBuffer()?.length ? r.fulfill({ json: { text: "", lang: "hi" } }) : r.fulfill({ status: 400, json: {} })));
  await page.route("**/say", (r) => r.fulfill({ json: { understood: [], reply_hi: "", reply_en: "" } }));
  await page.goto(partner(room));
  const mic = page.locator(".mic");
  await mic.click();
  await expect(mic).toHaveAttribute("aria-pressed", "true");
  await page.clock.runFor(6000);
  await mic.click(); // He stops the first after six seconds and starts again
  await expect(mic).toHaveAttribute("aria-pressed", "false");
  await mic.click();
  await expect(mic).toHaveAttribute("aria-pressed", "true");
  await page.clock.runFor(6000);
  await expect(mic).toHaveAttribute("aria-pressed", "true");
  await page.clock.runFor(5000); // Its own ten seconds
  await expect(mic).toHaveAttribute("aria-pressed", "false");
});

test("only invented stations are called simulated", async ({ page, request }) => {
  const table = await makeRoom(request, "table");
  await page.goto(partner(table));
  await expect(page.getByRole("meter")).toBeVisible();
  await expect(page.locator("body")).not.toContainText("Simulated");
  await page.goto(`#/control/${table.code}/${table.tokens.control}`);
  await page.locator(".learned").waitFor();
  await expect(page.locator("body")).not.toContainText("Simulated");

  const city = await makeRoom(request);
  await page.goto(partner(city));
  await expect(page.locator("main")).toContainText("Simulated station");
  await page.goto(`#/control/${city.code}/${city.tokens.control}`);
  await expect(page.locator("h1")).toContainText("Simulated stations");
  await page.goto("#/");
  await expect(page.locator(".hero")).toContainText("simulated station");
});

