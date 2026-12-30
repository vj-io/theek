import { expect, type Page, test } from "@playwright/test";
import { holdLine, makeRoom, untilTechnician } from "./help";
import sample from "./results.sample.json" with { type: "json" };

test("the start page plays the idea once, and shows its end at once without motion", async ({ page }) => {
  const needle = page.getByRole("meter");
  await page.addInitScript(() => {
    const w = window as unknown as { scenes: string[] };
    w.scenes = [];
    new MutationObserver(() => {
      const now = `${document.querySelector(".meter")?.getAttribute("aria-valuenow")} ${document.querySelectorAll(".claim").length}`;
      if (w.scenes.at(-1) !== now) w.scenes.push(now);
    }).observe(document, { subtree: true, childList: true, attributes: true });
  });
  const scenes = () => page.evaluate(() => (window as unknown as { scenes: string[] }).scenes);
  await page.goto("#/");
  await expect(page.locator(".claim")).toBeVisible();
  expect((await scenes()).filter((x) => !x.startsWith("undefined"))).toEqual(["12 0", "0 0", "0 1"]);
  await page.waitForTimeout(2500);
  await expect(needle).toHaveAttribute("aria-valuenow", "0"); // It stays
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.reload();
  await expect(page.locator(".claim")).toBeVisible();
  expect((await scenes()).filter((x) => !x.startsWith("undefined"))).toEqual(["0 1"]);
});

const results = async (page: Page, json: object) => {
  await page.route("**/api/results", (r) => r.fulfill({ json }));
  await page.goto("about:blank");
  await page.goto("#/results");
};

test("the results page says what was measured, and what is still missing", async ({ page, request }) => {
  const { "comparison.json": _, "side.json": __, "product-after-fix.json": ___, ...real } = await (await request.get("/api/results")).json();
  expect(Object.keys(real)).toContain("load.json");
  await results(page, real);
  await expect(page.locator("main h2")).toHaveText(["What we measured so far", "Load test", "Does it understand people?"]);
  await expect(page.locator("main > :last-child")).toHaveText("The main comparison has not been run yet.");
  await results(page, {});
  await expect(page.locator("main h2")).toHaveText(["No run has been stored yet"]);
  await expect(page.locator("main")).not.toContainText("comparison");
});

test("the comparison shows the third line and the cases closed too early, and the headline rests on the first measure", async ({ page }) => {
  await results(page, sample);
  const panel = page.locator("figure").first();
  await expect(panel.locator("polyline")).toHaveCount(3);
  await expect(panel.locator("svg text").filter({ hasText: "his word, and we know" })).toBeVisible();
  await expect(panel.locator("p").nth(1)).toHaveText(/^His word, and we know how reliable he is: 67% \(65–69\): current is better\.$/);
  const early = page.getByRole("region", { name: "Closed while a socket was still dead" });
  await expect(page.locator("main")).toContainText("Lower is better.");
  const chart = page.locator("figure").nth(3); // The same panels on a scale of their own
  await expect(chart.locator("polyline")).toHaveCount(2);
  await expect(chart.locator("svg text").first()).toHaveText("0%");
  await expect(chart.locator("svg text").nth(2)).toHaveText("30%");
  await expect(chart.locator("p")).toHaveText("When the partner is wrong 30% of the time: current 3% (2–4), word 19% (18–21): current is better.");
  await expect(early.locator("tbody tr")).toHaveCount(12);
  await expect(early.locator("tbody tr").nth(3).locator("td")).toHaveText(["30%", "19% (18–21)", "3% (2–4)", "+16 (14 to 18), current is better"]);
  const head = page.locator(".results-head");
  await expect(head).toHaveText("Current finds the cause more often than a word does.");
  // The current loses the first measure and wins the two new ones: the headline follows the first.
  const lost = structuredClone(sample);
  for (const m of lost["comparison.json"].mixes) for (const p of m.points) Object.assign(p, { diff: { share: 0, lo: -0.01, hi: 0.01 }, says: "no difference shown" });
  await results(page, lost);
  await expect(head).toHaveText("Current did not beat the partner's word.");
  // A run from before the third arm still shows.
  const old = structuredClone(sample) as unknown as { "comparison.json": { mixes: { points: Record<string, unknown>[] }[] } };
  for (const m of old["comparison.json"].mixes) for (const p of m.points) for (const k of ["told", "diff_told", "says_told", "closed_dead"]) delete p[k];
  await results(page, old);
  await expect(page.locator("polyline")).toHaveCount(6); // Three panels with two lines, and no second chart
});

test("the second run of the product stands beside the first one", async ({ page }) => {
  const table = (mix: string, published: number) => ({ mix, opened: 500, rows: [{ measure: "Right cause at the end", unit: "%", published: 70, after_fix: 71 }, { measure: "Unsafe steps sent, in all cases", unit: "", published, after_fix: 0 }] });
  await results(page, { ...sample, "product-after-fix.json": { tables: [table("mixed", 3), table("power", 4)] } });
  await expect(page.locator("main")).toContainText("In 1,000 simulated cases Theek sent 7 steps on an old answer");
  await expect(page.locator("main")).toContainText("ran the same cases once more: 0.");
  const again = page.getByRole("region", { name: "What this run found wrong in Theek" });
  await expect(again.locator("tbody tr").nth(1).locator("td")).toHaveText(["3, then 0", "4, then 0"]);
});

test("the technician's page shows where the visit stands and only the buttons that apply", async ({ page, request }) => {
  const room = await makeRoom(request);
  await room.hide(`CHARGER_DEAD:${room.n}`);
  await page.goto(`#/partner/${room.code}/${room.id}/${room.tokens.partner}`);
  await untilTechnician(page, room);
  await page.goto(`#/technician/${room.code}/${room.tokens.technician}`);
  const [state, buttons] = [page.getByRole("status").first(), page.locator(".brief-do button")];
  await expect(state).toHaveText(/^On the way, about \d+ minutes?$/);
  await expect(buttons).toHaveText(["I have arrived", "I cannot repair it", "Print"]);
  await page.getByRole("button", { name: "I have arrived" }).click();
  await expect(state).toHaveText("At the station");
  await expect(buttons).toHaveText(["Repair done", "I cannot repair it", "Print"]);
  // One sheet of paper, whatever has been tried
  const pdf = (await page.pdf({ format: "A4" })).toString("latin1");
  expect(pdf.match(/\/Type\s*\/Page\b/g)).toHaveLength(1);
  await page.getByRole("button", { name: "Repair done" }).click();
  await expect(state).toHaveText("Repair reported. Now the current decides.");
  await expect(buttons).toHaveText(["Print"]);
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("a technician who was not called off can report his work while the case is only watched", async ({ page, request }) => {
  const room = await makeRoom(request);
  await room.pull();
  const state = await room.live((s) => s.cases[0]?.trace.length);
  const line = await holdLine(page);
  await page.goto(`#/technician/${room.code}/${room.tokens.technician}`);
  const technician = { state: "sent", eta_min: 1, part: "socket", brief: "", brief_hi: "" };
  const as = (to: string, visit: string) => line.send({ ...state, cases: [{ ...state.cases[0]!, state: to, step: null, technician: { ...technician, state: visit } }] } as typeof state);
  const buttons = page.locator(".brief-do button");
  await as("working", "sent");
  await expect(page.getByRole("status").first()).toHaveText("On the way, about 1 minute");
  await as("watching", "sent");
  await expect(buttons).toHaveText(["I have arrived", "I cannot repair it", "Print"]);
  for (const [to, visit, text] of [["hazard", "sent", "Danger."], ["watching", "cancelled", "Nothing is left to do."], ["closed", "done", "Nothing is left to do."]] as const) {
    await as(to, visit);
    await expect(page.getByRole("status").first()).toContainText(text);
    await expect(buttons).toHaveText(["Print"]);
  }
});

test("the map is quiet for a screen reader except for its heading, and an odd link opens a page", async ({ page, request }) => {
  const room = await makeRoom(request);
  await page.addInitScript((r) => sessionStorage.setItem("theek-room-city", r), JSON.stringify(room));
  await page.goto("#/map");
  await page.getByRole("button", { name: /^D-\d+/ }).first().click();
  await page.locator("aside h2").waitFor();
  expect(await page.locator("[aria-live], [role=status], [role=log]").evaluateAll((all) => all.map((e) => e.tagName))).toEqual(["H2"]);
  await page.goto("#/partner/100%/S01/x"); // Not a code that decodes
  await expect(page.locator(".phone-wait")).toContainText("This link");
});
