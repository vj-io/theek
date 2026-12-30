import { chromium, expect, type Locator, type Page, test } from "@playwright/test";
import { answerHonestly, base, listen, makeRoom, openStage, told, untilTechnician } from "./help";

const FINE = /^ठीक है/;

/** What the page posts to the clock of the world */
const clockCalls = (page: Page) => {
  const calls: object[] = [];
  page.on("request", (r) => r.url().endsWith("/clock") && r.method() === "POST" && calls.push(r.postDataJSON()));
  return calls;
};
const time = (page: Page) => page.locator(".time");

test("time runs at 1 while the phone asks, and returns to the room's own speed after the answer", async ({ page, request }) => {
  const room = await makeRoom(request);
  const calls = clockCalls(page);
  await openStage(page, room);
  await expect(time(page)).toContainText("running at 60×");
  await room.pull();
  await page.locator("h1").click(); // Somebody is there
  await expect(time(page)).toContainText("at 1× while the phone asks");
  await page.reload(); // The page has to remember the speed that it found
  await expect(time(page)).toContainText("at 1×");
  await page.getByRole("button", { name: FINE }).click();
  await expect(time(page)).toContainText("running at 60×");
  expect(calls.slice(0, 2)).toEqual([{ speed: 1 }, { speed: 60 }]);
});

test("the clock belongs to the room: a page that only looks shows it and does not set it", async ({ page, request }) => {
  const room = await makeRoom(request);
  await room.clock({ speed: 10, paused: true });
  // Playwright's own calls count as a press for the browser. Only a real one may count here.
  await page.addInitScript(() => {
    let pressed = false;
    for (const kind of ["pointerdown", "keydown"]) addEventListener(kind, () => (pressed = true), true);
    Object.defineProperty(navigator, "userActivation", { value: { get hasBeenActive() { return pressed; } } });
  });
  const calls = clockCalls(page);
  await openStage(page, room);
  await expect(time(page)).toContainText("paused");
  await expect(page.getByRole("button", { name: "Pause" })).toHaveAttribute("aria-pressed", "true");
  await room.clock({ paused: false }); // Somebody else does it
  await expect(time(page)).toContainText("running at 10×");
  await expect(page.getByRole("button", { name: "10×" })).toHaveAttribute("aria-pressed", "true");
  await room.pull();
  await expect(page.locator(".answers.rack")).toBeVisible(); // A question, and nobody has pressed anything here
  await page.waitForTimeout(1000);
  expect(calls).toEqual([]);
  await page.getByRole("button", { name: "30×" }).click();
  await expect(time(page)).toContainText("running at 30×");
  expect(calls[0]).toEqual({ speed: 30, paused: false });
});

const GUIDE = {
  en: ["Drop the main lever", "Now lie. Press “ठीक है” on the phone.", "The needle did not believe you.", "Nobody closed this case. The current did.", "Closed by the current", "Main lever", "Hide a fault"],
  hi: ["मेन लीवर गिराइए", "अब झूठ बोलिए। फ़ोन पर “ठीक है” दबाइए।", "सुई ने आपकी बात नहीं मानी।", "यह केस किसी आदमी ने नहीं, करंट ने बंद किया।", "करंट ने बंद किया", "मेन लीवर", "ख़राबी छिपाइए"],
};
for (const [lang, [drop, lie, truth, end, closed, lever, hide]] of Object.entries(GUIDE))
  test(`the guide leads from a blackout over a lie to a measured repair, ${lang}`, async ({ page, request }) => {
    const room = await makeRoom(request);
    await page.setViewportSize({ width: 1280, height: 720 });
    await page.addInitScript((l) => localStorage.setItem("theek-lang", l), lang);
    await openStage(page, room, true);
    const start = Date.now();
    const big = page.locator(".guide p").first();
    const answers = page.locator(".answers");
    const extra = page.locator(".controls > .rocker.main, .speed, .told, .time, .out, .own-phone");
    /** No button of the phone lies behind the lower ones or under the edge of a 720 px window. */
    const fits = async () => {
      const [a, b] = [(await answers.boundingBox())!, (await page.locator(".phone-always").boundingBox())!];
      expect(a.y + a.height).toBeLessThanOrEqual(b.y);
      expect(b.y + b.height).toBeLessThanOrEqual(720);
    };
    await page.getByRole("button", { name: drop }).click();
    await expect(big).toHaveText(lie!);
    for (const x of await extra.all()) await expect(x).toBeHidden();
    await expect(answers).toBeVisible();
    await fits();
    const colour = (l: Locator) => l.evaluate((e) => getComputedStyle(e).backgroundColor);
    const it = page.locator(".phone-always .rocker").first();
    expect(await colour(it)).toBe("rgb(22, 33, 29)"); // The button that the guide asks for, and no other, is black
    expect(await colour(answers.locator(".rocker").first())).toBe("rgb(251, 252, 250)");
    await it.click();
    await expect(big).toHaveText(truth!);
    await expect(page.locator(".phone-saw")).not.toBeEmpty();
    await fits();
    expect(await page.locator(".phone-say .say").evaluate((e) => getComputedStyle(e).fontSize)).toBe("30px");
    await expect(page.locator(".thinks p")).toHaveText(lang === "en" ? /^Main breaker down, \d\d%$/ : /^मेन ब्रेकर गिरा, \d\d%$/);
    expect(Date.now() - start).toBeLessThan(60_000);
    await expect(page.getByRole("meter").filter({ visible: true })).toHaveCount(1); // One needle, and it did not move
    await expect(page.getByRole("meter")).toHaveAttribute("aria-valuenow", "0");
    await answers.locator(".rocker").first().click(); // No smoke
    await expect(page.locator(".phone-say .say")).toContainText("लीवर");
    await fits();
    await expect(page.locator(".proven")).toHaveCount(0);
    await page.getByRole("switch", { name: lever, exact: true }).click();
    await expect(big).toHaveText(end!);
    await expect(page.locator(".claim-room").getByRole("status")).toHaveText(closed!);
    await expect(page.locator(".middle .claim")).toHaveCount(0);
    await expect(page.getByRole("button", { name: hide })).toBeVisible();
    for (const x of await extra.all()) await expect(x).toBeVisible();
  });

test("the scale of the needle does not jump while his word hangs over it", async ({ page, request }) => {
  const room = await makeRoom(request);
  await openStage(page, room);
  const needle = page.getByRole("region", { name: "What the batteries measure" }).getByRole("meter");
  await room.pull();
  await expect(page.locator(".answers.rack")).toBeVisible();
  await expect(page.locator(".thinks p")).toHaveText("Theek is not sure yet"); // One battery of nine
  await page.getByRole("button", { name: FINE }).click();
  await expect(page.locator(".middle .claim")).toBeVisible();
  const scale = await needle.getAttribute("aria-valuemax");
  expect(Number(scale)).toBeGreaterThan(1);
  await answerHonestly(page, room, "smoke"); // Now the socket is known
  await page.waitForTimeout(500);
  await expect(needle).toHaveAttribute("aria-valuemax", scale!);
  await page.reload(); // Without the memory of this page the needle shows the one socket
  await expect(needle).toHaveAttribute("aria-valuetext", "0 of 1");
});

test("the stage makes a room in which every socket of the first shop charges", async ({ page }) => {
  await page.goto("#/stage");
  await expect(page.locator(".middle .meter")).toContainText("of 12 sockets", { timeout: 15_000 });
  await expect(page.locator(".bay-empty")).toHaveCount(0);
});

test("on a projector everything is larger, and a battery stays under the finger", async ({ page, request }) => {
  const room = await makeRoom(request);
  await room.clock({ paused: true });
  await page.setViewportSize({ width: 1920, height: 1080 });
  await openStage(page, room);
  expect(await page.locator(".stage").evaluate((e) => e.currentCSSZoom)).toBe(1.25);
  const box = page.locator(`[data-battery$="${room.busy[0]!.battery}"]`);
  const mid = async (l: Locator) => l.boundingBox().then((b) => [b!.x + b!.width / 2, b!.y + b!.height / 2] as const);
  const bay = await mid(page.locator(`[data-drop="${room.empty}"]`));
  await page.mouse.move(...(await mid(box)));
  await page.mouse.down();
  await page.mouse.move(...bay, { steps: 5 });
  const at = await mid(box);
  expect(Math.hypot(at[0] - bay[0], at[1] - bay[1])).toBeLessThan(8);
  await page.mouse.up();
  await expect.poll(async () => (await room.look()).sockets[room.empty - 1]!.battery?.slice(-2)).toBe(room.busy[0]!.battery);
  const left = page.locator(`[data-drop="${room.busy[0]!.n}"]`);
  await expect(left.locator(".bay-empty")).toBeVisible();
  const empty = await mid(left);
  await page.mouse.click(...empty); // Refused: nothing is in the hand
  const note = (await page.locator(".refusal").boundingBox())!;
  expect(Math.abs(note.y - empty[1])).toBeLessThan(40);
  expect(note.x).toBeLessThan(empty[0]);
  expect(note.x + note.width).toBeGreaterThan(empty[0]);
});

test("the options say what the others would cost more, and only the first four are open", async ({ page, request }) => {
  const room = await makeRoom(request);
  await openStage(page, room);
  await room.pull();
  await answerHonestly(page, room, "smoke");
  const rows = page.locator(".options > table tr");
  await expect(rows).toHaveCount(4);
  const costs = await rows.locator("td").allTextContents();
  expect(costs[0]).toMatch(/^(best|chosen)$/);
  for (const x of costs.slice(1)) expect(x).toMatch(costs[0] === "best" ? /^\+[\d.]+ min$/ : /^[+−][\d.]+ min$/);
  if (costs[0] === "chosen") expect(costs.join()).toContain("−"); // Then a cheaper one stands beside it
  const more = page.locator(".options details");
  await expect(more.locator("tr").first()).toBeHidden();
  await more.getByText("More").click();
  await expect(more.locator("tr").first()).toBeVisible();
  // The proof comes before the options, in the order in which they are read
  expect(await page.locator(".knows-grid").evaluate((e) => !!(e.querySelector(".proof")!.compareDocumentPosition(e.querySelector(".options")!) & 4))).toBe(true);
  await expect(page.locator(".proof")).toContainText("not proven yet");
  await expect(page.locator(".proof")).not.toContainText("no battery");
});

test("the robot partner repairs a fault without a touch", async ({ page, request }) => {
  const room = await makeRoom(request);
  await openStage(page, room);
  await page.getByRole("slider", { name: "How often the robot is wrong" }).fill("0");
  await page.getByRole("button", { name: "Let a robot partner do it" }).click();
  await room.pull();
  await expect.poll(async () => (await room.look()).sockets[room.n - 1]!.plug, { timeout: 40_000 }).toBe("in"); // He did it in the world
  await expect(page.locator(".trace .closed")).toHaveCount(1, { timeout: 40_000 });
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
  await untilTechnician(page, room);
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
  await room.tap(String(room.n)); // Only a socket that somebody has named can be taken out of service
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
  await room.danger(); // Nobody is sent to this station now
  await page.addInitScript((r) => sessionStorage.setItem("theek-room-city", r), JSON.stringify(room));
  await page.goto("#/map");
  const card = page.locator("aside h2");
  await page.getByRole("combobox", { name: "Near which station" }).selectOption(room.id);
  await page.getByRole("button", { name: "Put", exact: true }).click();
  await expect(card).toHaveText(/^D-901: Go to /);
  await page.getByRole("slider").fill("0.5"); // Now he reaches no other station
  await expect(card).toHaveText("D-901: Come");
  await page.getByRole("button", { name: "Put a new driver on the map" }).click();
  await page.locator(".map-box svg").click({ position: { x: 200, y: 300 } });
  await expect(card).toContainText(/D-902: (Come|Go)/);
});

test("what the product tells a driver reaches him in the world", async ({ page, request }) => {
  const room = await makeRoom(request);
  await room.danger(); // Whoever is on the way to this station has to go to another one
  await page.addInitScript((r) => sessionStorage.setItem("theek-room-city", r), JSON.stringify(room));
  const sent = page.waitForResponse((r) => r.url().endsWith("/tell") && r.request().postDataJSON().kind === "redirect", { timeout: 40_000 });
  await page.goto("#/map");
  const answer = await sent;
  expect(answer.request().postDataJSON().station).not.toBe(room.id);
  expect(await answer.json()).toEqual({ follows: true });
});

test("a plug pushed in while a question is open is still measured at full speed", async ({ page, request }) => {
  const room = await makeRoom(request);
  await openStage(page, room);
  await room.pull();
  await answerHonestly(page, room);
  await expect(page.locator(".time")).toContainText("at 1× while the phone asks");
  await page.getByRole("button", { name: `Plug ${room.n}: out` }).click(); // He does it and taps nothing
  await expect(page.locator(".trace .closed")).toHaveCount(1, { timeout: 12_000 }); // 90 seconds at 1x
});

test("a repair without an answer: the guide asks for the answer, and the time runs on until the current closes the case", async ({ page, request }) => {
  const room = await makeRoom(request, "city", 30);
  await openStage(page, room, true);
  const guide = page.locator(".guide [role=status]");
  await page.getByRole("button", { name: "Drop the main lever" }).click();
  await expect(guide).toContainText("Now lie.");
  await expect(page.locator(".answers")).toBeVisible();
  await page.getByRole("button", { name: FINE }).click();
  await expect(guide).toContainText("Now be honest");
  await expect(page.locator(".phone-saw")).not.toBeEmpty(); // His words were answered
  await room.clock({ paused: true });
  await page.getByRole("switch", { name: "Main lever" }).click();
  await expect(guide).toHaveText("The shop works again.Now answer the question on the phone.");
  await page.reload(); // It keeps its place
  await expect(guide).toHaveText("The shop works again.Now answer the question on the phone.");
  await room.clock({ paused: false });
  await expect(guide).toContainText("The current did.", { timeout: 40_000 }); // At 1x it would take 90 seconds
  await page.reload();
  await page.locator(".cell").nth(11).waitFor();
  await expect(guide).toContainText("The current did.");
});

test("a shop that is whole again before he has lied: the guide does not ask for the lie any more", async ({ page, request }) => {
  const room = await makeRoom(request, "city", 30);
  await openStage(page, room, true);
  const guide = page.locator(".guide [role=status]");
  await page.getByRole("button", { name: "Drop the main lever" }).click();
  await expect(guide).toContainText("Now lie.");
  await room.clock({ paused: true });
  await page.getByRole("switch", { name: "Main lever" }).click();
  await expect(guide).toContainText("The shop works again.");
});

test("a control that did not reach the world says so, and so does a shop that stands still", async ({ page, request }) => {
  const room = await makeRoom(request);
  await openStage(page, room);
  const line = page.locator(".lost");
  await expect(line).toHaveCount(0);
  let down = true;
  await page.route(`${room.world}/**`, (r) => (down ? r.abort() : r.continue()));
  for (const press of ["Pause", "10×"]) {
    down = true;
    await page.getByRole("button", { name: press }).click();
    await expect(line).toHaveText("No connection. Nothing was sent.");
    down = false;
    await page.getByRole("button", { name: "30×" }).click();
    await expect(line).toHaveCount(0);
  }
  down = true;
  await room.pull();
  await page.getByRole("button", { name: "Let a robot partner do it" }).click();
  await expect(line).toHaveText("No connection. Nothing was sent.");
  await page.reload();
  await expect(line).toHaveText("The demo shop does not answer. This is its last state.");
});

test("after a restart of the service every page of the tab offers a new start and drops the dead link", async ({ page, request }) => {
  await page.addInitScript(() => Object.assign(navigator, { getBattery: async () => Object.assign(new EventTarget(), { charging: true, level: 0.6 }) }));
  const dead = (room: Awaited<ReturnType<typeof makeRoom>>) => JSON.stringify({ ...room, tokens: Object.fromEntries(Object.entries(room.tokens).map(([role, x]) => [role, `${x}x`])) });
  const [city, table] = [dead(await makeRoom(request)), dead(await makeRoom(request, "table"))];
  for (const [hash, key, room, alive] of [
    ["#/map", "theek-room-city", city, ".map-box"],
    ["#/stage", "theek-room-city", city, ".phone-body"],
    ["#/control", "theek-room-city", city, ".learned"],
    ["#/dock", "theek-room-table", table, ".numbers .rocker:enabled"],
  ] as const) {
    await page.goto("#/results");
    await page.evaluate(([k, r]) => sessionStorage.setItem(k, r), [key, room] as const);
    await page.goto(hash);
    await expect(page.locator(".lost")).toContainText("This link is not valid any more.");
    expect(await page.evaluate((k) => sessionStorage.getItem(k), key), hash).toBeNull();
    await page.getByRole("button", { name: "Start again" }).click();
    await expect(page.locator(alive).first()).toBeVisible();
    await expect(page.locator(".lost")).toHaveCount(0);
  }
});

test("a QR code only where another phone can follow it", async ({ page, request }) => {
  const room = await makeRoom(request);
  await openStage(page, room);
  await page.getByText("Use your own phone for this").click();
  await expect(page.locator(".codes")).toContainText("uv run theek --lan");
  await expect(page.locator(".qr svg")).toHaveCount(0);
  // The same service under another name, as a phone in the network would see it
  const other = await chromium.launch({ args: ["--host-resolver-rules=MAP theek.test 127.0.0.1"] });
  try {
    const far = await other.newPage({ baseURL: base.replace("localhost", "theek.test") });
    await far.addInitScript((r) => (sessionStorage.setItem("theek-room-city", r), sessionStorage.setItem("theek-guide", "done")), JSON.stringify(room));
    await far.goto("#/stage");
    await far.getByText("Use your own phone for this").click();
    await expect(far.locator(".qr svg")).toBeVisible();
    await expect(far.locator(".codes")).not.toContainText("--lan");
  } finally {
    await other.close();
  }
});

test("a running shop is quiet for a screen reader", async ({ page, request }) => {
  const room = await makeRoom(request);
  await openStage(page, room);
  const clock = page.locator(".time b");
  const start = await clock.textContent();
  await listen(page);
  await expect(clock).not.toHaveText(start!); // A minute of station time and many states later
  await page.waitForTimeout(3000);
  expect(await told(page)).toEqual([]);
});

test("the judge's own driver, his range and the next number outlive a reload", async ({ page, request }) => {
  const room = await makeRoom(request);
  await page.addInitScript((r) => sessionStorage.setItem("theek-room-city", r), JSON.stringify(room));
  await page.goto("#/map");
  const put = async () => {
    await page.getByRole("combobox", { name: "Near which station" }).selectOption(room.id);
    await page.getByRole("button", { name: "Put", exact: true }).click();
  };
  await put();
  await page.getByRole("slider").fill("9");
  await expect(page.locator("aside h2")).toContainText("D-901");
  await page.reload();
  await page.getByRole("button", { name: /^D-901/ }).click();
  await expect(page.getByRole("slider")).toHaveValue("9");
  await put();
  await expect(page.locator("aside h2")).toContainText("D-902");
  await expect(page.locator(".drivers").getByRole("button", { name: /^D-90/ })).toHaveCount(2);
});
