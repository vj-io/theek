import { expect, test } from "@playwright/test";

const LIVE = ".numbers .rocker:enabled";

test("pulling the plug of a real device opens the case, plugging it in closes it", async ({ page }) => {
  await page.addInitScript(() => {
    const b = Object.assign(new EventTarget(), { charging: true, level: 0.63, dischargingTime: Infinity });
    Object.assign(window, { plug: (on: boolean) => ((b.charging = on), b.dispatchEvent(new Event("chargingchange"))) });
    Object.assign(navigator, { getBattery: async () => b });
  });
  const sent: { source: string; mains: boolean; current_a: number | null }[] = [];
  page.on("request", (r) => r.url().endsWith("/ingest") && sent.push(r.postDataJSON().reports[0]));
  await page.goto("#/dock");
  await page.locator(LIVE).nth(1).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Power");
  await page.evaluate("plug(false)");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("No power");
  await expect(page.locator(".dock-case")).toContainText("Nobody reported it.");
  await page.evaluate("plug(true)");
  await expect(page.locator(".dock-case")).toContainText("Power measured");
  expect(new Set(sent.map((r) => r.mains))).toEqual(new Set([true, false]));
  expect(sent.every((r) => r.source === "browser" && r.current_a === null)).toBe(true); // A browser never claims amperes
});

for (const [name, stub, text] of [
  ["Brave", "navigator.brave = {}", "Brave hides the real battery"],
  ["Firefox and Safari", "Object.defineProperty(Navigator.prototype, 'getBattery', { value: undefined })", "Firefox and Safari do not tell"],
  ["plain http", "Object.defineProperty(window, 'isSecureContext', { value: false })", "Over plain http"],
] as const)
  test(`${name}: says why it cannot be a socket, and what works`, async ({ page }) => {
    await page.addInitScript(stub);
    await page.goto("#/dock");
    await expect(page.locator("main")).toContainText(text);
    await expect(page.locator(".ways li")).toHaveCount(2);
    await expect(page.locator(".numbers")).toHaveCount(0);
  });

test("without a battery API the page prints the exact command, and shows what it brings", async ({ page, request }) => {
  await page.addInitScript("navigator.brave = {}");
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("#/dock");
  const command = await page.locator(".command").innerText();
  const link = /^python3 tools\/laptop_dock\.py '(\S+)'$/.exec(command)?.[1];
  await page.getByRole("button", { name: "Copy" }).click();
  await expect(page.getByRole("button", { name: "Copied" })).toBeVisible();
  expect(await page.evaluate("navigator.clipboard.readText()")).toBe(command);
  // The same reading of the link as in the program: station, battery and token stand behind the question mark.
  const url = new URL(link!);
  const q = new URLSearchParams(url.hash.split("?")[1]);
  const send = (mains: boolean) => {
    const report = { battery: q.get("battery"), station: q.get("station"), ts: new Date().toISOString(), current_a: null, voltage_v: null, soc: 0.6, temp_c: null, source: "laptop", mains };
    return request.post(`${url.origin}/ingest`, { data: { reports: [report], drivers: [] }, headers: { authorization: `Bearer ${q.get("token")}` } });
  };
  expect(await (await send(true)).json()).toMatchObject({ accepted: 1 });
  await expect(page.locator(".dock-case")).toContainText("Now pull the plug.");
  for (let i = 0; i < 4; i++) {
    await send(false);
    await page.waitForTimeout(1000);
  }
  await expect(page.locator(".dock-case")).toContainText("Nobody reported it.");
});

test("the screen is kept awake again after a look at another tab", async ({ page }) => {
  await page.addInitScript(() => {
    const w = window as unknown as { locks: number };
    w.locks = 0;
    Object.defineProperty(navigator, "wakeLock", { value: { request: async () => w.locks++ } });
    Object.assign(navigator, { getBattery: async () => Object.assign(new EventTarget(), { charging: true, level: 0.6 }) });
  });
  await page.goto("#/dock");
  await page.locator(LIVE).first().click();
  await expect.poll(() => page.evaluate("locks")).toBe(1);
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  expect(await page.evaluate("locks")).toBe(2);
  await expect(page.locator(".dock-live")).toContainText("Measured, not simulated");
});

test("a lost connection says so, keeps the last state and comes back by itself", async ({ page, context }) => {
  await page.goto("#/control");
  await page.locator(".learned").waitFor();
  await context.setOffline(true);
  await expect(page.locator(".lost")).toContainText(/Connection lost, last state from \d\d:\d\d/);
  await expect(page.locator(".learned")).toBeVisible();
  await context.setOffline(false);
  await expect(page.locator(".lost")).toHaveCount(0);
});
