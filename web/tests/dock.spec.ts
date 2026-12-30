import { expect, test } from "@playwright/test";

const LIVE = ".numbers .rocker:enabled";

test("pulling the plug of a real device opens the case, plugging it in closes it", async ({ page }) => {
  await page.addInitScript(() => {
    const b = Object.assign(new EventTarget(), { charging: true, level: 0.63, dischargingTime: Infinity });
    Object.assign(window, { plug: (on: boolean) => ((b.charging = on), b.dispatchEvent(new Event("chargingchange"))) });
    Object.assign(navigator, { getBattery: async () => b });
  });
  const sent: { source: string; mains: boolean; current_a: number | null }[] = [];
  page.on("request", (r) => r.url().endsWith("/api/ingest") && sent.push(r.postDataJSON().reports[0]));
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

test("a lost connection says so, keeps the last state and comes back by itself", async ({ page, context }) => {
  await page.goto("#/control");
  await page.locator(".learned").waitFor();
  await context.setOffline(true);
  await expect(page.locator(".lost")).toContainText(/Connection lost, last state from \d\d:\d\d/);
  await expect(page.locator(".learned")).toBeVisible();
  await context.setOffline(false);
  await expect(page.locator(".lost")).toHaveCount(0);
});
