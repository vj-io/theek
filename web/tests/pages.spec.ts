import { readFileSync } from "node:fs";
import sample from "./results.sample.json" with { type: "json" };
import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { makeRoom, type TestRoom, untilTechnician } from "./help";

type State = { route: string; open: (page: Page, room: TestRoom) => Promise<unknown> };
const battery = (page: Page) =>
  page.addInitScript(() => {
    const b = Object.assign(new EventTarget(), { charging: true, level: 0.63, dischargingTime: Infinity });
    Object.assign(window, { testBattery: b });
    Object.assign(navigator, { getBattery: async () => b });
  });
const partner = (r: TestRoom) => `#/partner/${r.code}/${r.id}/${r.tokens.partner}`;

/** Text too small to read, Hindi that a screen reader would read as English, and controls too small for a finger. */
const roughEdges = () => {
  const bad = new Set<string>();
  const hindi = /[\u0900-\u097f]/;
  let seen = 0;
  const texts = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (texts.nextNode()) {
    const text = texts.currentNode.textContent!.trim();
    const el = texts.currentNode.parentElement!;
    if (!text || !el.checkVisibility()) continue;
    seen++;
    const drawn = el instanceof SVGGraphicsElement ? el.getScreenCTM()!.a : 1;
    const px = parseFloat(getComputedStyle(el).fontSize) * drawn;
    if (px < 11.9) bad.add(`${px.toFixed(1)} px: ${text}`);
    if (hindi.test(text) && el.closest<HTMLElement>("[lang]")?.lang !== "hi") bad.add(`not marked as Hindi: ${text}`);
  }
  for (const el of document.querySelectorAll("[aria-label]"))
    if (hindi.test(el.ariaLabel!) && el.closest<HTMLElement>("[lang]")?.lang !== "hi") bad.add(`label not marked as Hindi: ${el.ariaLabel}`);
  for (const el of document.querySelectorAll<HTMLElement>(".rocker, .hit, .swap, .speaker, select")) {
    if (!el.checkVisibility()) continue;
    const box = el.getBoundingClientRect();
    const area = getComputedStyle(el, "::after"); // The switch takes a finger beside its drawing
    const [w, h] = [Math.max(box.width, parseFloat(area.width) || 0), Math.max(box.height, parseFloat(area.height) || 0)];
    if (Math.min(w, h) < 43.9) bad.add(`${w.toFixed(0)} x ${h.toFixed(0)} px: ${el.className} ${el.ariaLabel ?? el.textContent}`);
  }
  return { seen, bad: [...bad] };
};

// Each state waits for its real content: an empty page would pass every check below.
const STATES: Record<string, State> = {
  start: { route: "", open: async (p) => (await p.goto("#/"), p.getByRole("meter").waitFor()) },
  "stage with a case": {
    route: "stage",
    open: async (p, r) => (await r.pull(), await p.goto("#/stage"), await p.locator(".cell").nth(11).waitFor(), p.locator(".trace li").nth(1).waitFor()),
  },
  "stage with the fault drawer": {
    route: "stage",
    open: async (p) => (await p.goto("#/stage"), await p.locator(".cell").nth(11).waitFor(), await p.getByRole("button", { name: /Skip the guide|गाइड छोड़िए/ }).click(), await p.locator("[popovertarget]").click(), await p.getByRole("radio").nth(4).check(), p.locator(".drawer select").waitFor()),
  },
  "partner without a case": { route: "partner", open: async (p, r) => (await p.goto(partner(r)), p.getByRole("meter").waitFor()) },
  "partner with a step": { route: "partner", open: async (p, r) => (await r.pull(), await r.tap(String(r.n)), await p.goto(partner(r)), p.locator(".answers .main").nth(1).waitFor()) },
  "partner asked for a socket": { route: "partner", open: async (p, r) => (await r.pull(), await p.goto(partner(r)), p.locator(".answers.rack").waitFor()) },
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
      await untilTechnician(p, r);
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
        const { seen, bad: rough } = await page.evaluate(roughEdges);
        expect(seen).toBeGreaterThan(5);
        expect(rough, `at ${width} px`).toEqual([]);
        const found = await new AxeBuilder({ page }).analyze();
        expect(found.passes.length).toBeGreaterThan(5);
        const bad = found.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
        expect(bad.map((v) => `${v.id}: ${v.nodes.map((n) => `${n.target} ${n.failureSummary?.split("\n")[1] ?? ""}`).join(" | ")}`), `at ${width} px`).toEqual([]);
      }
    });
