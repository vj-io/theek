import { expect, test } from "@playwright/test";
import { answerHonestly, makeRoom, noSmoke, openStage } from "./help";

const FINE = /^ठीक है It is fine/;
const ALL = /^(\d+) of \1$/;

test("theek hai moves nothing and closes nothing; the plug does", async ({ page, request }) => {
  const room = await makeRoom(request);
  await openStage(page, room);
  const needle = page.getByRole("region", { name: "What the batteries measure" }).getByRole("meter");
  await expect(needle).toHaveAttribute("aria-valuetext", ALL);
  await room.pull();
  await expect(needle).not.toHaveAttribute("aria-valuetext", ALL); // One less, and nobody knows which one yet
  await answerHonestly(page, room, "smoke");
  await expect(needle).toHaveAttribute("aria-valuetext", "0 of 1");
  const pointer = needle.locator(".needle");
  await page.waitForTimeout(1700); // The needle comes to rest
  const before = await pointer.evaluate((e) => getComputedStyle(e).transform);

  await page.getByRole("button", { name: FINE }).click();
  await expect(page.locator(".middle .claim")).toBeVisible();
  await expect(page.locator(".trace .measured")).toHaveCount(1); // The batteries were read after his words
  await expect(needle).toHaveAttribute("aria-valuetext", "0 of 1");
  expect(await pointer.evaluate((e) => getComputedStyle(e).transform)).toBe(before);
  await expect(page.locator(".trace .closed")).toHaveCount(0);
  await expect(page.locator(".middle .claim")).toBeVisible();

  await noSmoke(page);
  await page.getByRole("button", { name: `Plug ${room.n}: out` }).click();
  await expect(page.locator(".trace .closed")).toHaveCount(1);
  await expect(needle).toHaveAttribute("aria-valuetext", ALL);
  await expect.poll(() => pointer.evaluate((e) => getComputedStyle(e).transform)).not.toBe(before);
  await expect(page.locator(".middle .claim")).toHaveCount(0);
});

test("the danger plate takes over at once and stays until the control room lifts it", async ({ page, request }) => {
  const room = await makeRoom(request);
  // The plate must not wait for the network.
  await page.route("**/danger", async (route) => {
    await new Promise((r) => setTimeout(r, 1500));
    await route.continue();
  });
  const link = `#/partner/${room.code}/${room.id}/${room.tokens.partner}`;
  await page.goto(link);
  await page.getByRole("button", { name: /Danger/ }).click();
  const plate = page.getByRole("alert");
  await expect(plate).toContainText("DANGER", { timeout: 500 });
  await expect(page.getByRole("button")).toHaveCount(0);
  await expect(plate).toContainText("The control room knows");
  await page.waitForTimeout(3000);
  await expect(plate).toBeVisible();
  await page.reload();
  await expect(plate).toBeVisible();

  await page.goto(`#/control/${room.code}/${room.tokens.control}`);
  await page.getByRole("button", { name: "Lift the danger" }).click();
  await page.goto(link);
  await expect(page.getByRole("button", { name: FINE })).toBeVisible();
  await expect(plate).toHaveCount(0);
});

test("a danger message that cannot be sent keeps the plate and is sent again", async ({ page, request }) => {
  const room = await makeRoom(request);
  let sent = 0;
  await page.route("**/danger", (route) => (++sent === 1 ? route.abort() : route.continue()));
  await page.goto(`#/partner/${room.code}/${room.id}/${room.tokens.partner}`);
  await page.getByRole("button", { name: /Danger/ }).click();
  await expect(page.getByRole("alert")).toContainText("has not gone out yet");
  await expect(page.getByRole("alert")).toContainText("The control room knows");
  expect(sent).toBe(2);
});

test("a danger that was only heard is asked back in his words; only a tap decides", async ({ page, request }) => {
  const room = await makeRoom(request, "city", 1); // Without a tap for two minutes it is a danger
  const hear = () => request.post(`/api/rooms/${room.code}/partner/${room.id}/say`, { data: { text: "धुआँ आ रहा है", lang: "hi" }, headers: { authorization: `Bearer ${room.tokens.partner}` } });
  await room.live((s) => s.clock); // The batteries have reported
  await hear();
  await page.goto(`#/partner/${room.code}/${room.id}/${room.tokens.partner}`);
  const say = page.locator(".phone-say .say");
  await expect(say).toContainText("धुआँ आ रहा है: मैंने यही सुना");
  await expect(page.getByRole("alert")).toHaveCount(0);
  await page.getByRole("button", { name: /No, all fine/ }).click();
  await expect(say).not.toContainText("धुआँ आ रहा है");
  await expect(page.getByRole("alert")).toHaveCount(0);

  await hear();
  await page.route("**/answer", async (route) => {
    await new Promise((r) => setTimeout(r, 1500));
    await route.continue();
  });
  await page.getByRole("button", { name: /Yes, something/ }).click();
  await expect(page.getByRole("alert")).toContainText("DANGER", { timeout: 500 });
  await expect(page.getByRole("alert")).toContainText("The control room knows");
});

test("a step is spoken with its own clips", async ({ page, request }) => {
  const room = await makeRoom(request);
  await room.pull();
  await page.goto(`#/partner/${room.code}/${room.id}/${room.tokens.partner}`);
  const clip = page.waitForResponse(/voice/);
  await page.getByRole("button", { name: "फिर से सुनिए" }).click();
  expect((await clip).url()).toMatch(/voice\/hi\/\w+\.m4a$/);
  expect((await clip).headers()["content-type"]).toContain("audio"); // Not the page that stands in for a missing file
});

// The longest sentences of src/theek/catalogue.yaml
const CANNOT = { id: "cannot", hi: "मुझसे नहीं होगा", en: "I cannot" };
const SHELF = { id: "shelf", hi: "रैक पर रखी है", en: "On the shelf" };
const WHERE = { id: "WHERE:B-0086", action: "WHERE", args: ["B-0086"], say_hi: "छियासी नंबर बैटरी: यह जिस सॉकेट में है, उसका नंबर दबाइए।", say_en: "Battery 86: tap the number of its socket.", tap: [CANNOT, SHELF] };
const MOVE = { id: "MOVE:B-0086:4", action: "MOVE", args: ["B-0086", "4"], say_hi: "छियासी नंबर बैटरी, चार नंबर वाला सॉकेट: इसे उस सॉकेट में लगाइए।", say_en: "Battery 86, Socket 4: put this battery into this socket.", tap: [{ id: "done", hi: "हो गया", en: "Done" }, CANNOT] };

test("he taps the socket a battery is in, or that he cannot tell", async ({ page, request }) => {
  const room = await makeRoom(request);
  await room.pull();
  const state = await room.live((s) => s.cases[0]?.step);
  Object.assign(state.cases[0]!.step!, WHERE);
  await page.route("**/live*", (r) => r.fulfill({ contentType: "text/event-stream", body: `data: ${JSON.stringify(state)}\n\n` }));
  const sent: unknown[] = [];
  await page.route("**/answer", (r) => (sent.push(r.request().postDataJSON()), r.fulfill({ json: {} })));
  for (const name of [/^7$/, /I cannot/]) {
    await page.goto(`#/partner/${room.code}/${room.id}/${room.tokens.partner}`);
    await page.reload();
    await expect(page.locator(".answers .rocker")).toHaveCount(13); // And one for "on the shelf"
    await page.getByRole("button", { name }).click();
  }
  await expect.poll(() => sent).toEqual([{ step: WHERE.id, tap: "7" }, { step: WHERE.id, tap: "cannot" }]);
});

test("the longest step fits a small phone and the stage without scrolling", async ({ page, request }) => {
  const room = await makeRoom(request);
  await room.pull();
  await room.tap(String(room.n)); // The socket was asked first
  const state = await room.live((s) => s.cases[0]?.step?.action === "SMELL_HEAT");
  const smell = { ...state.cases[0]!.step! };
  // One message on a stream that stays open: a stream that ends brings the line about the lost connection.
  const hold = () =>
    page.addInitScript((message) => {
      const real = window.fetch;
      window.fetch = (url, init) =>
        String(url).includes("/live") ? Promise.resolve(new Response(new ReadableStream({ start: (c) => c.enqueue(new TextEncoder().encode(message)) }))) : real(url, init);
    }, `data: ${JSON.stringify(state)}\n\n`);
  const fits = async (height: number, step: string) => {
    await page.locator(".answers .rocker").first().waitFor();
    await expect(page.locator(".lost")).toHaveCount(0);
    const [answer, always] = await Promise.all([page.locator(".answers .rocker").last().boundingBox(), page.locator(".phone-always").boundingBox()]);
    expect(answer!.y + answer!.height, `${step} at ${height} px`).toBeLessThanOrEqual(always!.y);
    expect(always!.y + always!.height, `${step} at ${height} px`).toBeLessThanOrEqual(height);
  };
  for (const step of [smell, MOVE, WHERE]) {
    Object.assign(state.cases[0]!.step!, step);
    await hold();
    await page.setViewportSize({ width: 360, height: 640 });
    await page.goto("about:blank");
    await page.goto(`/#/partner/${room.code}/${room.id}/${room.tokens.partner}`);
    await fits(640, step.action);
    await page.setViewportSize({ width: 1280, height: 720 });
    await page.goto("about:blank");
    await openStage(page, room, true);
    await fits(720, step.action);
  }
});

test("one repair with the keyboard alone", async ({ page, request }) => {
  const room = await makeRoom(request);
  await openStage(page, room);
  const press = async (name: string | RegExp, key = "Enter") => {
    // Tab until the thing has the focus, as a person would.
    const target = page.getByRole("button", { name }).first();
    await target.waitFor();
    for (let i = 0; i < 150; i++) {
      if (await target.evaluate((e) => e === document.activeElement)) return page.keyboard.press(key);
      await page.keyboard.press("Tab");
    }
    throw new Error(`Tab never reached ${name}`);
  };
  await room.reported();
  await press(`Plug ${room.n}: in`); // Out it comes
  await expect(page.locator(".phone .say")).toContainText("उसका नंबर दबाइए");
  await press(new RegExp(`^${room.n}$`));
  await press(/No, all fine/);
  await expect(page.locator(".phone .say")).toContainText("प्लग");
  await expect(page.locator(".claim")).toHaveCount(0); // "All fine" about smoke is not "it is repaired"
  await press(`Plug ${room.n}: out`);
  await expect(page.locator(".trace .closed")).toHaveCount(1);
});

test("a fault from the drawer hides with the keyboard and the shop names it", async ({ page, request }) => {
  const room = await makeRoom(request);
  await openStage(page, room);
  await page.getByRole("button", { name: "Hide a fault" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.locator(".drawer h2").nth(1)).toHaveText("Sealed. Theek was never told about these");
  await expect(page.locator(".drawer h2").nth(1).locator("+ div").getByRole("radio")).toHaveCount(6);
  const wire = page.getByRole("radio", { name: "Rats cut the wire behind the breaker" });
  await wire.focus();
  await page.keyboard.press("Space");
  await page.getByLabel("Where").selectOption("3");
  await page.getByRole("button", { name: "Hide it" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.locator(".hidden")).toHaveText("Hidden fault: Rats cut the wire behind the breaker, row 3");
  expect((await room.look()).faults.map((f) => f.id)).toEqual(["SEALED_WIRE:3"]);
});

test("a battery moves by mouse, by touch and by keyboard", async ({ page, request }) => {
  const room = await makeRoom(request);
  const [a, b] = room.busy as [{ n: number; battery: string }, { n: number; battery: string }];
  await openStage(page, room);
  await page.getByRole("button", { name: "Pause" }).click(); // The shop's own partner also moves batteries
  const box = async (name: string | RegExp) => (await page.getByRole("button", { name }).first().boundingBox())!;
  const mid = (r: { x: number; y: number; width: number; height: number }) => [r.x + r.width / 2, r.y + r.height / 2] as const;
  const at = (battery: string, n: number) => page.getByRole("button", { name: `Battery ${battery} in socket ${n},` });

  // Onto a taken socket: the two change places.
  await page.mouse.move(...mid(await box(`Battery ${a.battery} in socket ${a.n},`)));
  await page.mouse.down();
  await page.mouse.move(...mid(await box(`Battery ${b.battery} in socket ${b.n},`)), { steps: 6 });
  await page.mouse.up();
  await expect(at(a.battery, b.n)).toBeVisible();
  await expect(at(b.battery, a.n)).toBeVisible();

  // Out of use, in one jump, as a fast hand does
  await page.mouse.move(...mid(await box(`Battery ${a.battery} in socket`)));
  await page.mouse.down();
  await page.mouse.move(...mid((await page.locator('[data-drop="out"]').boundingBox())!));
  await page.mouse.up();
  await expect(page.getByRole("button", { name: `Battery ${a.battery}, out of use` })).toBeVisible();

  // By keyboard back into a socket, and the focus goes with it
  await page.getByRole("button", { name: `Battery ${a.battery}, out of use` }).focus();
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: `Put battery ${a.battery} into socket ${room.empty}`, exact: true }).focus();
  await page.keyboard.press("Enter");
  await expect(at(a.battery, room.empty)).toBeFocused();

  // By touch out of use
  const [x, y] = mid(await box(`Battery ${a.battery} in socket`));
  const out = mid((await page.locator('[data-drop="out"]').boundingBox())!);
  const cdp = await page.context().newCDPSession(page);
  const touch = (type: "touchStart" | "touchMove" | "touchEnd", p?: readonly [number, number]) =>
    cdp.send("Input.dispatchTouchEvent", { type, touchPoints: p ? [{ x: p[0], y: p[1] }] : [] });
  await touch("touchStart", [x, y]);
  await touch("touchMove", [x - 20, y + 20]);
  await touch("touchMove", out);
  await touch("touchEnd");
  await expect(page.getByRole("button", { name: `Battery ${a.battery}, out of use` })).toBeVisible();
});

test("what cannot be done is refused in the world's words, beside the hand", async ({ page, request }) => {
  const room = await makeRoom(request);
  const empty = (await room.look()).sockets.findLast((s) => !s.battery)!.socket; // Far from the top of the shop
  await openStage(page, room);
  await page.getByRole("button", { name: "Pause" }).click();
  const plug = page.getByRole("button", { name: `Plug ${empty}: in` });
  await plug.click();
  const note = page.locator(".refusal");
  await expect(note).toHaveText(`Socket ${empty} is empty.`);
  const [a, b] = [(await plug.boundingBox())!, (await note.boundingBox())!];
  expect(Math.hypot(a.x + a.width / 2 - (b.x + b.width / 2), a.y + a.height / 2 - b.y)).toBeLessThan(160);
});
