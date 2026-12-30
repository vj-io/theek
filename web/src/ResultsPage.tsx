import { useEffect, useState } from "react";
import type { Comparison, Results, SecondRun, Share, SideEffects, WordsTest } from "./contract";
import { PageTop } from "./Control";
import { type T, useLang } from "./lang";
import { product, type Refused } from "./live";

const pct = (x: number) => `${(x * 100).toFixed(0)}%`;
const span = (s: Share) => `${pct(s.share)} (${(s.lo * 100).toFixed(0)}–${(s.hi * 100).toFixed(0)})`;
const gain = (s: Share) => `${s.share > 0 ? "+" : ""}${(s.share * 100).toFixed(0)} (${(s.lo * 100).toFixed(0)} to ${(s.hi * 100).toFixed(0)})`.replaceAll("-", "−");
const MIX: Record<string, [string, string]> = {
  mixed: ["Mixed faults", "मिली-जुली ख़राबियाँ"],
  power: ["Mostly power problems", "ज़्यादातर बिजली की"],
  hardware: ["Mostly hardware", "ज़्यादातर मशीन की"],
};
const ARM: Record<string, [string, string]> = {
  word: ["Partner's word", "पार्टनर की बात"],
  current: ["Measured current", "मापा हुआ करंट"],
  product: ["Theek", "Theek"],
  checklist: ["Paper checklist", "काग़ज़ी सूची"],
  technician: ["Always a technician", "हर बार तकनीशियन"],
};
/** The service's own words about an interval. */
const SAYS: Record<string, [string, string]> = {
  "no difference shown": ["no clear difference", "साफ़ फ़र्क़ नहीं"],
  "current is better": ["current is better", "करंट बेहतर"],
  "word is better": ["word is better", "बात बेहतर"],
};
const say = (names: Record<string, [string, string]>, key: string, t: T) => (names[key] ? t(...names[key]) : key);
const File = ({ name }: { name: string }) => <span className="file">results/{name}</span>;

const X = (i: number, n: number) => 46 + (i * 236) / Math.max(1, n - 1);
type Point = Omit<Comparison["mixes"][number]["points"][number], "diff" | "closed_dead">;

/** Word against current in one fault mix. `top` is the share at the upper edge. */
function Panel({ mix, points, what, top = 1 }: { mix: string; points: Point[]; what: string; top?: number }) {
  const { t } = useLang();
  const Y = (share: number) => 14 + (1 - share / top) * 176;
  const [at, setAt] = useState<number | null>(null);
  const n = points.length;
  const p = points[at ?? n - 1]!;
  const series = (key: "word" | "current", colour: string, dash?: string) => (
    <g stroke={colour} strokeWidth="2">
      <polyline points={points.map((q, i) => `${X(i, n)},${Y(q[key].share)}`).join(" ")} fill="none" strokeDasharray={dash} />
      {points.map((q, i) => {
        const x = X(i, n) + (key === "word" ? -3 : 3);
        return (
          <g key={i}>
            <path d={`M${x} ${Y(q[key].lo)}V${Y(q[key].hi)}M${x - 4} ${Y(q[key].lo)}h8M${x - 4} ${Y(q[key].hi)}h8`} strokeWidth="1.5" />
            <circle cx={X(i, n)} cy={Y(q[key].share)} r="4.5" fill={key === "word" ? "var(--face)" : colour} />
          </g>
        );
      })}
    </g>
  );
  return (
    <figure>
      <figcaption>{say(MIX, mix, t)}</figcaption>
      <svg viewBox="0 0 300 226" role="img" aria-label={t(`${what}, ${say(MIX, mix, t)}, by partner error. The table below has the numbers.`, `${what}, ${say(MIX, mix, t)}, पार्टनर की ग़लती के साथ। संख्याएँ नीचे तालिका में हैं।`)} onPointerLeave={() => setAt(null)}>
        {[0, top / 2, top].map((s) => (
          <g key={s}>
            <line x1="40" x2="292" y1={Y(s)} y2={Y(s)} stroke={s === 0 ? "var(--ink)" : "var(--line)"} strokeWidth="1" />
            <text x="34" y={Y(s) + 5} textAnchor="end" fontSize="13" fill="var(--ink-2)">{pct(s)}</text>
          </g>
        ))}
        {at !== null && <line x1={X(at, n)} x2={X(at, n)} y1={Y(top)} y2={Y(0)} stroke="var(--edge)" />}
        {p.told && (
          <g>
            <polyline points={points.map((q, i) => `${X(i, n)},${Y(q.told!.share)}`).join(" ")} fill="none" stroke="var(--ink)" strokeWidth="1" />
            <path d={`M${X(n - 1, n) - 2} ${Y(points[n - 1]!.told!.share) + 5}V${Y(0.2 * top)}`} stroke="var(--edge)" strokeWidth="1" />
            <text textAnchor="end" fontSize="13" fill="var(--ink)">
              <tspan x="290" y={Y(0.13 * top)}>{t("his word, and we know", "उसकी बात, और पता है")}</tspan>
              <tspan x="290" y={Y(0.04 * top)}>{t("how reliable he is", "वह कितना सही है")}</tspan>
            </text>
          </g>
        )}
        {series("word", "var(--ink)", "6 5")}
        {series("current", "var(--flow)")}
        {points.map((q, i) => (
          <g key={q.error}>
            <text x={X(i, n)} y="208" textAnchor="middle" fontSize="13" fill="var(--ink-2)">{pct(q.error)}</text>
            <rect x={X(i, n) - 39} y="0" width="78" height="226" fill="transparent" onPointerEnter={() => setAt(i)} onPointerDown={() => setAt(i)} />
          </g>
        ))}
      </svg>
      <p className="small">{t(`When the partner is wrong ${pct(p.error)} of the time`, `जब पार्टनर ${pct(p.error)} बार ग़लत हो`)}: <b>{t("current", "करंट")} {span(p.current)}</b>, {t("word", "बात")} {span(p.word)}: {say(SAYS, p.says, t)}.</p>
      {p.told && <p className="small">{t("His word, and we know how reliable he is", "उसकी बात, और पता है वह कितना सही है")}: {span(p.told)}: {say(SAYS, p.says_told!, t)}.</p>}
    </figure>
  );
}

function Main({ data }: { data: Comparison }) {
  const { t } = useLang();
  const told = data.mixes[0]?.points[0]?.told;
  const right = t("How often the right cause was found", "सही कारण कितनी बार मिला");
  const early = t("Closed while a socket was still dead", "सॉकेट बंद था, फिर भी केस बंद हुआ");
  const dead = data.mixes.map((m) => ({ mix: m.mix, points: m.points.flatMap(({ error, closed_dead }) => (closed_dead ? [{ error, ...closed_dead }] : [])) })).filter((m) => m.points.length > 0);
  // One scale for the three panels, up to the next ten percent
  const top = Math.max(0.1, Math.ceil(Math.max(...dead.flatMap((m) => m.points.flatMap((p) => [p.word.hi, p.current.hi]))) * 10) / 10);
  const legend = (
    <ul className="legend">
      <li><svg viewBox="0 0 44 12" aria-hidden="true"><path d="M0 6h44" stroke="var(--flow)" strokeWidth="2" /><circle cx="22" cy="6" r="4.5" fill="var(--flow)" /></svg>{say(ARM, "current", t)}</li>
      <li><svg viewBox="0 0 44 12" aria-hidden="true"><path d="M0 6h44" stroke="var(--ink)" strokeWidth="2" strokeDasharray="6 5" /><circle cx="22" cy="6" r="4.5" fill="var(--face)" stroke="var(--ink)" strokeWidth="2" /></svg>{say(ARM, "word", t)}</li>
    </ul>
  );
  return (
    <section>
      <h2>{right}</h2>
      <p className="note">{t(`Same faults, same questions, same order. The only difference is what counts as the answer. ${data.cases.toLocaleString("en-IN")} simulated cases for each mix. Bars show 95 percent intervals. Across: how often the partner's word is wrong.`, `वही ख़राबियाँ, वही सवाल, वही क्रम। फ़र्क़ सिर्फ़ इतना कि जवाब किसे माना। हर मेल में ${data.cases.toLocaleString("en-IN")} नकली केस। लकीरें 95 प्रतिशत अंतराल हैं। नीचे: पार्टनर की बात कितनी बार ग़लत है।`)}</p>
      {legend}
      <div className="panels">{data.mixes.map((m) => <Panel key={m.mix} {...m} what={right} />)}</div>
      {/* oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex */}
      <div className="wide-table" tabIndex={0} role="region" aria-label={t("Right cause, all numbers", "सही कारण, सब संख्याएँ")}>
        <table>
          <caption>{t("The same numbers", "यही संख्याएँ")} <File name="comparison.json" /></caption>
          <thead><tr><th scope="col">{t("Fault mix", "ख़राबियों का मेल")}</th><th scope="col">{t("Partner wrong", "पार्टनर ग़लत")}</th><th scope="col">{say(ARM, "word", t)}</th><th scope="col">{say(ARM, "current", t)}</th><th scope="col">{t("Difference, points", "फ़र्क़, अंक")}</th>{told && <><th scope="col">{t("Word, reliability known", "बात, भरोसा पता है")}</th><th scope="col">{t("Difference, points", "फ़र्क़, अंक")}</th></>}</tr></thead>
          <tbody>
            {data.mixes.flatMap((m) => m.points.map((p, i) => (
              <tr key={m.mix + p.error}>
                <th scope="row">{i === 0 ? say(MIX, m.mix, t) : <span className="sr">{say(MIX, m.mix, t)}</span>}</th>
                <td>{pct(p.error)}</td><td>{span(p.word)}</td><td>{span(p.current)}</td>
                <td>{gain(p.diff)}, {say(SAYS, p.says, t)}</td>
                {p.told && <><td>{span(p.told)}</td><td>{gain(p.diff_told!)}, {say(SAYS, p.says_told!, t)}</td></>}
              </tr>
            )))}
          </tbody>
        </table>
      </div>
      {dead.length > 0 && (
        <>
          <h2 className="gap">{early}</h2>
          <p className="note">{t("Is the station really back? This is the share of cases that were closed too early. Lower is better.", "क्या स्टेशन सच में चल पड़ा? यह उन केसों का हिस्सा है जो समय से पहले बंद हुए। कम बेहतर है।")}</p>
          {legend}
          <div className="panels">{dead.map((m) => <Panel key={m.mix} {...m} what={early} top={top} />)}</div>
          {/* oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex */}
          <div className="wide-table" tabIndex={0} role="region" aria-label={early}>
            <table>
              <caption>{t("The same numbers", "यही संख्याएँ")} <File name="comparison.json" /></caption>
              <thead><tr><th scope="col">{t("Fault mix", "ख़राबियों का मेल")}</th><th scope="col">{t("Partner wrong", "पार्टनर ग़लत")}</th><th scope="col">{say(ARM, "word", t)}</th><th scope="col">{say(ARM, "current", t)}</th><th scope="col">{t("Fewer, points", "कितने कम, अंक")}</th></tr></thead>
              <tbody>
                {dead.flatMap((m) => m.points.map((p, i) => (
                  <tr key={m.mix + p.error}>
                    <th scope="row">{i === 0 ? say(MIX, m.mix, t) : <span className="sr">{say(MIX, m.mix, t)}</span>}</th>
                    <td>{pct(p.error)}</td><td>{span(p.word)}</td><td>{span(p.current)}</td><td>{gain(p.diff)}, {say(SAYS, p.says, t)}</td>
                  </tr>
                )))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}

function Side({ data }: { data: SideEffects }) {
  const { t } = useLang();
  return (
    <section>
      <h2>{t("What it costs, and where Theek is worse", "क़ीमत क्या है, और Theek कहाँ पीछे है")}</h2>
      {data.tables.map((x) => (
        // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
        <div key={x.mix} className="wide-table" tabIndex={0} role="region" aria-label={say(MIX, x.mix, t)}>
          <table>
            <caption>{say(MIX, x.mix, t)}, {t(`partner wrong ${pct(x.error)} of the time`, `पार्टनर ${pct(x.error)} बार ग़लत`)} <File name="side.json" /></caption>
            <thead><tr><th scope="col">{t("Measure", "माप")}</th>{x.arms.map((a) => <th key={a} scope="col">{say(ARM, a, t)}</th>)}<th scope="col">{t("Theek is", "Theek")}</th></tr></thead>
            <tbody>
              {x.rows.map((r) => {
                const sign = r.better === "low" ? 1 : -1;
                const mine = r.values[x.arms.indexOf("product")];
                const ahead = x.arms.filter((a, i) => a !== "product" && r.values[i] != null && mine != null && (mine - r.values[i]!) * sign > 0);
                return (
                  <tr key={r.measure}>
                    <th scope="row">{r.measure}{r.unit && `, ${r.unit}`}</th>
                    {r.values.map((v, i) => <td key={x.arms[i]}>{v ?? "–"}</td>)}
                    <td>{mine == null ? "–" : ahead.length === 0 ? t("not beaten", "किसी से पीछे नहीं") : <b>{t(`worse than ${ahead.length} of ${x.arms.length - 1}`, `${x.arms.length - 1} में से ${ahead.length} से पीछे`)}</b>}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ))}
    </section>
  );
}

function After({ data }: { data: SecondRun }) {
  const { t } = useLang();
  const cases = data.tables.reduce((n, x) => n + x.opened, 0).toLocaleString("en-IN");
  const unsafe = (key: "published" | "after_fix") => data.tables.reduce((n, x) => n + (x.rows.find((r) => r.measure.startsWith("Unsafe"))?.[key] ?? 0), 0);
  const title = t("What this run found wrong in Theek", "इस जाँच में Theek की कौन सी ग़लती मिली");
  return (
    <section>
      <h2>{title}</h2>
      <p className="note">
        {t(
          `In ${cases} simulated cases Theek sent ${unsafe("published")} steps on an old answer: the partner had said that nothing smokes, then a technician came, and nobody asked again. We repaired that and ran the same cases once more: ${unsafe("after_fix")}. The tables above keep the first run.`,
          `${cases} नकली केसों में Theek ने ${unsafe("published")} कदम पुराने जवाब पर भेजे: पार्टनर ने कहा था कि धुआँ नहीं है, फिर तकनीशियन आया, और दोबारा किसी ने नहीं पूछा। हमने यह ठीक किया और वही केस फिर चलाए: ${unsafe("after_fix")}। ऊपर की तालिकाओं में पहली जाँच है।`,
        )}
      </p>
      {/* oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex */}
      <div className="wide-table" tabIndex={0} role="region" aria-label={title}>
        <table>
          <caption>{t("Theek alone, first run and after the repair", "सिर्फ़ Theek, पहली जाँच और सुधार के बाद")} <File name="product-after-fix.json" /></caption>
          <thead><tr><th scope="col">{t("Measure", "माप")}</th>{data.tables.map((x) => <th key={x.mix} scope="col">{say(MIX, x.mix, t)}</th>)}</tr></thead>
          <tbody>
            {data.tables[0]?.rows.map((r, i) => (
              <tr key={r.measure}>
                <th scope="row">{r.measure}{r.unit && `, ${r.unit}`}</th>
                {data.tables.map((x) => <td key={x.mix}>{t(`${x.rows[i]?.published ?? "–"}, then ${x.rows[i]?.after_fix ?? "–"}`, `${x.rows[i]?.published ?? "–"}, फिर ${x.rows[i]?.after_fix ?? "–"}`)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** The rule in docs/EVALUATION.md decides the first paragraph, not we. */
function verdict(r: Results, t: T) {
  const c = r["comparison.json"];
  if (!c) return null;
  const won = c.mixes.filter((m) => (m.points.find((p) => Math.abs(p.error - 0.1) < 0.001)?.diff.lo ?? 0) > 0).length;
  const lost = (r["side.json"]?.tables ?? []).filter((x) => {
    const row = x.rows.find((q) => /socket.minutes/i.test(q.measure));
    const [a, b] = [row?.values[x.arms.indexOf("product")], row?.values[x.arms.indexOf("checklist")]];
    return a != null && b != null && a > b;
  });
  return {
    head: won >= 2 ? t("Current finds the cause more often than a word does.", "बात से ज़्यादा बार करंट सही कारण बताता है।") : t("Current did not beat the partner's word.", "करंट पार्टनर की बात से बेहतर नहीं निकला।"),
    text: t(`With a partner who is wrong one time in ten, measured current was clearly better in ${won} of ${c.mixes.length} fault mixes.`, `जब पार्टनर दस में एक बार ग़लत हो, तब ${c.mixes.length} में से ${won} मेल में करंट साफ़ बेहतर रहा।`),
    lost: lost.length > 0 ? t(`The full product lost more socket-minutes than the paper checklist in: ${lost.map((x) => say(MIX, x.mix, t)).join(", ")}.`, `इनमें पूरे Theek ने काग़ज़ी सूची से ज़्यादा सॉकेट-मिनट गँवाए: ${lost.map((x) => say(MIX, x.mix, t)).join(", ")}।`) : null,
  };
}

/** Page: #/results */
export function ResultsPage() {
  const { t } = useLang();
  const [r, set] = useState<Results | null>(null);
  const [error, setError] = useState<Refused | null>(null);
  useEffect(() => void product<Results>("/results").then(set, setError), []);
  const v = r && verdict(r, t);
  const load = r?.["load.json"];
  const words = [
    { file: "words-third-rules.json", name: t("The rules alone", "सिर्फ़ नियम") },
    { file: "words-third-model.json", name: t("The rules and a language model", "नियम और भाषा मॉडल") },
  ].flatMap(({ file, name }) => {
    const w = r?.[file as "words-third-rules.json"];
    return w ? [{ file, name, w }] : [];
  });
  const some = !!load || words.length > 0;
  const sample = r?.["comparison.json"]?.sample;
  const FORM = { deva: t("Hindi", "हिन्दी"), latin: t("Hindi in Latin letters", "रोमन अक्षरों में हिन्दी"), en: t("English", "अंग्रेज़ी"), mix: t("Mixed", "मिली-जुली") };
  const forms = (file: string, name: string, w: WordsTest) => (
    <table key={file}>
      <caption>{name} <File name={file} /></caption>
      <thead><tr><th scope="col">{t("How it was said", "कैसे कहा")}</th><th scope="col">{t("Right", "सही")}</th><th scope="col">{t("Asked again", "फिर पूछा")}</th><th scope="col">{t("Wrong", "ग़लत")}</th></tr></thead>
      <tbody>
        {Object.entries(w.by_form).map(([form, n]) => <tr key={form}><th scope="row">{FORM[form as keyof typeof FORM]}</th><td>{n.right}</td><td>{n.unknown ?? 0}</td><td>{n.wrong ?? 0}</td></tr>)}
        <tr><th scope="row">{t("Danger words missed", "छूटे हुए ख़तरे के शब्द")}</th><td colSpan={3}>{t(`${w.danger.missed} of ${w.danger.sentences}`, `${w.danger.sentences} में से ${w.danger.missed}`)}</td></tr>
        <tr><th scope="row">{t("False alarms, asked back by tap", "झूठा अलार्म, बटन से फिर पूछा")}</th><td colSpan={3}>{t(`${w.false_alarm.raised} of ${w.false_alarm.sentences}`, `${w.false_alarm.sentences} में से ${w.false_alarm.raised}`)}</td></tr>
      </tbody>
    </table>
  );
  return (
    <>
      <PageTop title={t("How it was measured, on simulated stations", "कैसे मापा गया, नकली स्टेशनों पर")} />
      <main className="page results">
        {sample && <p className="sample" role="note">{t("Sample numbers, invented to build this page. They are not results.", "नमूने की संख्याएँ, सिर्फ़ यह पेज बनाने के लिए। ये नतीजे नहीं हैं।")}</p>}
        {error && <p role="alert">{t(error.en, error.hi)}</p>}
        {r && !v && (
          <section>
            <h2 className="wide results-head">{some ? t("What we measured so far", "अब तक क्या मापा गया") : t("No run has been stored yet", "अभी कोई नतीजा नहीं है")}</h2>
            {!some && <p>{t("This page fills itself from the folder results/ after each evaluation run.", "हर जाँच के बाद यह पेज results/ फ़ोल्डर से ख़ुद भर जाता है।")}</p>}
          </section>
        )}
        {v && (
          <section>
            <h2 className="wide results-head">{v.head}</h2>
            <p className="note">{v.text} {v.lost && <b>{v.lost}</b>}</p>
          </section>
        )}
        {r?.["comparison.json"] && <Main data={r["comparison.json"]} />}
        {r?.["side.json"] && <Side data={r["side.json"]} />}
        {r?.["product-after-fix.json"] && <After data={r["product-after-fix.json"]} />}
        {load && (
          <section>
            <h2>{t("Load test", "कितना भार उठाता है")}</h2>
            <table className="narrow">
              <caption>{t("One process on one laptop", "एक लैपटॉप, एक प्रोग्राम")} <File name="load.json" /></caption>
              <tbody>
                <tr><th scope="row">{t("Batteries, one report a minute each", "बैटरियाँ, हर मिनट एक रिपोर्ट")}</th><td>{load.batteries.toLocaleString("en-IN")}</td></tr>
                <tr><th scope="row">{t("Reports a second", "हर सेकंड रिपोर्ट")}</th><td>{load.reports_per_s.toLocaleString("en-IN")}</td></tr>
                <tr><th scope="row">{t("From the third missing reading to an open case", "तीसरी ख़ाली रिपोर्ट से केस खुलने तक")}</th><td>{t(`half within ${load.third_reading_to_open_case_s.p50} s, the slowest ${load.third_reading_to_open_case_s.max} s`, `आधे ${load.third_reading_to_open_case_s.p50} सेकंड में, सबसे धीमा ${load.third_reading_to_open_case_s.max} सेकंड में`)}</td></tr>
                <tr><th scope="row">{t("Machine", "मशीन")}</th><td>{load.machine}</td></tr>
              </tbody>
            </table>
          </section>
        )}
        {words.length > 0 && (
          <section>
            <h2>{t("Does it understand people?", "क्या यह बात समझता है?")}</h2>
            <p className="note">{t("Typed sentences, written by somebody who had not seen the rules. Not recorded speech.", "टाइप किए हुए वाक्य, जिन्हें लिखने वाले ने नियम नहीं देखे थे। रिकॉर्ड की हुई आवाज़ नहीं।")}</p>
            <div className="case-grid">
              {words.map(({ file, name, w }) => forms(file, name, w))}
            </div>
          </section>
        )}
        {!v && some && <p>{t("The main comparison has not been run yet.", "मुख्य तुलना अभी नहीं हुई है।")}</p>}
      </main>
    </>
  );
}
