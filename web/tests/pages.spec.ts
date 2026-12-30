import { readFileSync } from "node:fs";
import sample from "./results.sample.json" with { type: "json" };
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { makeRoom, type TestRoom } from "./help";

type State = { route: string; open: (page: Page, room: TestRoom) => Promise<unknown> };
const battery = (page: Page) =>
  page.addInitScript(() => {
    const b = Object.assign(new EventTarget(), { charging: true, level: 0.63, dischargingTime: Infinity });
    Object.assign(window, { testBattery: b });
    Object.assign(navigator, { getBattery: async () => b });
  });
const partner = (r: TestRoom) => `#/partner/${r.code}/${r.id}/${r.tokens.partner}`;

// Each state waits for its real content: an empty page would pass every check below.
const STATES: Record<string, State> = {
  start: { route: "", open: async (p) => (await p.goto("#/"), p.getByRole("meter").waitFor()) },
  "stage with a case": {
    route: "stage",
    open: async (p, r) => (await r.pull(), await p.goto("#/stage"), await p.locator(".cell").nth(11).waitFor(), p.locator(".trace li").nth(1).waitFor()),
  },
  "stage with the fault drawer": {
    route: "stage",
    open: async (p) => (await p.goto("#/stage"), await p.locator(".cell").nth(11).waitFor(), await p.locator("[popovertarget]").click(), await p.getByRole("radio").nth(4).check(), p.locator(".drawer select").waitFor()),
  },
  "partner without a case": { route: "partner", open: async (p, r) => (await p.goto(partner(r)), p.getByRole("meter").waitFor()) },
  "partner with a step": { route: "partner", open: async (p, r) => (await r.pull(), await p.goto(partner(r)), p.locator(".answers .main").nth(1).waitFor()) },
  "partner in danger": { route: "partner", open: async (p, r) => (await p.goto(partner(r)), await p.locator(".is-danger").click(), p.locator(".phone.danger").waitFor()) },
  map: { route: "map", open: async (p, r) => (await r.pull(), await p.goto("#/map"), await p.locator(".new-driver select").selectOption("S01"), await p.locator(".new-driver .rocker").nth(1).click(), await p.locator(".range input").waitFor(), p.locator(".score tbody tr").nth(2).waitFor()) },
  control: { route: "control", open: async (p, r) => (await r.pull(), await p.goto(`#/control/${r.code}/${r.tokens.control}`), p.locator(".case .trace li").nth(1).waitFor()) },
  "dock asks": { route: "dock", open: async (p) => (await battery(p), await p.goto("#/dock"), p.locator(".numbers .rocker:enabled").first().waitFor()) },
  "dock reports": { route: "dock", open: async (p) => (await battery(p), await p.goto("#/dock"), await p.locator(".numbers .rocker:enabled").first().click(), p.locator(".dock-level").waitFor()) },
  technician: {
    route: "technician",
    open: async (p, r) => {
      await r.hide(`CHARGER_DEAD:${r.n}`);
      await p.goto(partner(r));
      await p.getByRole("button", { name: /No, all fine/ }).click();
      // Two safe steps, each refused, and the technician is sent.
      for (const text of ["प्लग", "चार्जर"]) {
        await p.locator(".say").filter({ hasText: text }).waitFor();
        await p.locator(".phone-always .rocker").nth(1).click();
      }
      await p.locator(".say").filter({ hasText: "तकनीशियन" }).waitFor();
      await p.goto(`#/technician/${r.code}/${r.tokens.technician}`);
      await p.locator(".part").waitFor();
    },
  },
  results: {
    route: "results",
    open: async (p) => {
      // Invented numbers only for a file that is not in results/ yet. The page says so then.
      await p.route("**/api/results", async (r) => r.fulfill({ json: { ...sample, ...(await (await r.fetch()).json()) } }));
      await p.goto("#/results");
      await p.locator("figure").nth(2).waitFor();
      await p.getByRole("heading", { name: /Load test|कितना भार/ }).waitFor();
      await p.getByRole("rowheader", { name: /Danger words missed|छूटे हुए/ }).nth(1).waitFor();
    },
  },
};

test("every route of the router has a state here", () => {
  const source = readFileSync(new URL("../src/routes.tsx", import.meta.url), "utf8");
  const routes = [...source.matchAll(/^ {2}"?(\w*)"?: \w+Page,$/gm)].map((m) => m[1]);
  expect(routes.length).toBeGreaterThanOrEqual(8);
  expect(new Set(Object.values(STATES).map((s) => s.route))).toEqual(new Set(routes));
});

for (const [name, state] of Object.entries(STATES))
  for (const lang of ["en", "hi"])
    test(`${name}, ${lang}: nothing scrolls sideways, axe finds nothing serious`, async ({ page, request }) => {
      const room = await makeRoom(request);
      await page.addInitScript(([l, r]) => (localStorage.setItem("theek-lang", l!), sessionStorage.setItem("theek-room-city", r!)), [lang, JSON.stringify(room)]);
      await state.open(page, room);
      // 640 px is a 1280 px screen at 200 percent zoom.
      for (const width of [360, 640, 1280]) {
        await page.setViewportSize({ width, height: 720 });
        const box = await page.evaluate(() => ({ needs: document.documentElement.scrollWidth, has: document.documentElement.clientWidth }));
        expect(box.needs, `at ${width} px`).toBeLessThanOrEqual(box.has);
        if (width === 640) continue;
        const found = await new AxeBuilder({ page }).analyze();
        expect(found.passes.length).toBeGreaterThan(5);
        const bad = found.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
        expect(bad.map((v) => `${v.id}: ${v.nodes.map((n) => `${n.target} ${n.failureSummary?.split("\n")[1] ?? ""}`).join(" | ")}`), `at ${width} px`).toEqual([]);
      }
    });
