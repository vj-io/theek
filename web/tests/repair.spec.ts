import { expect, test } from "@playwright/test";
import { makeRoom, openStage } from "./help";

const FINE = /^ठीक है It is fine/;

test("theek hai moves nothing and closes nothing; the plug does", async ({ page, request }) => {
  const room = await makeRoom(request);
  await openStage(page, room);
  const needle = page.getByRole("region", { name: "What the batteries measure" }).getByRole("meter");
  await expect(needle).toHaveAttribute("aria-valuetext", "12 of 12");
  await room.hide("PLUG_LOOSE:4");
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

  await page.getByRole("button", { name: "Plug 4: half out" }).click();
  await expect(page.locator(".trace .closed")).toHaveCount(1);
  await expect(needle).toHaveAttribute("aria-valuetext", "12 of 12");
  await expect.poll(() => pointer.evaluate((e) => getComputedStyle(e).transform)).not.toBe(before);
  await expect(page.locator(".middle .claim")).toHaveCount(0);
});

test("the danger plate takes over at once and stays until the control room lifts it", async ({ page, request }) => {
  const room = await makeRoom(request);
  // The plate must not wait for the network.
  await page.route("**/say", async (route) => {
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
  await page.route("**/say", (route) => (++sent === 1 ? route.abort() : route.continue()));
  await page.goto(`#/partner/${room.code}/${room.id}/${room.tokens.partner}`);
  await page.getByRole("button", { name: /Danger/ }).click();
  await expect(page.getByRole("alert")).toContainText("has not gone out yet");
  await expect(page.getByRole("alert")).toContainText("The control room knows");
  expect(sent).toBe(2);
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
  await press("Hide a fault");
  await page.getByRole("radio", { name: "Loose plug" }).waitFor();
  await page.keyboard.press("Tab");
  await page.keyboard.press("Space");
  await expect(page.getByRole("radio", { name: "Loose plug" })).toBeChecked();
  await press("Hide it");
  await press(/^नहीं No$/);
  await expect(page.locator(".phone .say")).toContainText("सॉकेट 4");
  await press("Plug 4: half out");
  await expect(page.locator(".trace .closed")).toHaveCount(1);
});

test("a battery moves by mouse, by touch and by keyboard, and a full socket refuses", async ({ page, request }) => {
  const room = await makeRoom(request);
  await openStage(page, room);
  const box = async (name: string | RegExp) => (await page.getByRole("button", { name }).first().boundingBox())!;
  const mid = (b: { x: number; y: number; width: number; height: number }) => [b.x + b.width / 2, b.y + b.height / 2] as const;

  // Onto an occupied socket: refused in words, and nothing has moved.
  await page.mouse.move(...mid(await box("Battery 01 in socket 1")));
  await page.mouse.down();
  await page.mouse.move(...mid(await box(/in socket 2,/)), { steps: 6 });
  await page.mouse.up();
  await expect(page.locator(".hand")).toHaveText("Socket 2 already holds battery 04. Take that one out first.");
  await expect(page.getByRole("button", { name: "Battery 01 in socket 1" })).toBeVisible();

  // By mouse to the shelf
  await page.mouse.move(...mid(await box("Battery 01 in socket 1")));
  await page.mouse.down();
  const shelf = (await page.locator('[data-drop="shelf"]').boundingBox())!;
  await page.mouse.move(shelf.x + shelf.width - 20, shelf.y + 30); // One jump, as a fast hand does
  await page.mouse.up();
  await expect(page.getByRole("button", { name: "Battery 01, on the shelf" })).toBeVisible();

  // By keyboard back into the socket, and the focus goes with it
  await page.getByRole("button", { name: "Battery 01, on the shelf" }).focus();
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "Put battery 01 into socket 1" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Battery 01 in socket 1" })).toBeFocused();

  // By touch out of use
  const [x, y] = mid(await box("Battery 01 in socket 1"));
  const aside = mid((await page.locator('[data-drop="aside"]').boundingBox())!);
  const cdp = await page.context().newCDPSession(page);
  const touch = (type: "touchStart" | "touchMove" | "touchEnd", p?: readonly [number, number]) =>
    cdp.send("Input.dispatchTouchEvent", { type, touchPoints: p ? [{ x: p[0], y: p[1] }] : [] });
  await touch("touchStart", [x, y]);
  await touch("touchMove", [x - 20, y + 20]);
  await touch("touchMove", aside);
  await touch("touchEnd");
  await expect(page.getByRole("button", { name: "Battery 01, out of use" })).toBeVisible();
});
