// What Theek knows, from the product's state alone.
import type { Case, Trace } from "./contract";
import { actionName, causeName, clock, useLang } from "./lang";

export function Causes({ c }: { c: Case }) {
  const { t } = useLang();
  const list = [...c.belief.filter((b) => b.cause !== "UNKNOWN" && b.p >= 0.005).sort((a, b) => b.p - a.p).slice(0, 5), { cause: "UNKNOWN", p: c.unknown_p ?? 0 }];
  return (
    <ul className="causes">
      {list.map((b) => (
        <li key={b.cause} className={b.cause === "UNKNOWN" ? "unknown" : undefined}>
          <span>{causeName(b.cause, t)}</span>
          <strong>{Math.round(b.p * 100)}%</strong>
          <i style={{ inlineSize: `${b.p * 100}%` }} />
        </li>
      ))}
    </ul>
  );
}

export function Options({ c }: { c: Case }) {
  const { t } = useLang();
  const options = c.trace.findLast((x) => x.options.length > 0)?.options ?? [];
  if (options.length === 0) return null;
  return (
    <table className="options">
      <caption>{t("Next step, by expected minutes lost", "अगला काम, अनुमानित मिनट के हिसाब से")}</caption>
      <tbody>
        {options.map((o) => (
          <tr key={o.action} className={o.chosen ? "chosen" : undefined}>
            <th scope="row">{actionName(o.action, t)}{o.chosen && <span className="sr"> {t("(chosen)", "(चुना गया)")}</span>}</th>
            <td>{o.cost_min.toFixed(1)} {t("min", "मिनट")}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const KIND: Record<Trace["kind"], [string, string]> = {
  saw: ["Saw", "देखा"],
  asked: ["Asked", "पूछा"],
  heard: ["Heard", "सुना"],
  measured: ["Measured", "मापा"],
  decided: ["Decided", "तय किया"],
  refused: ["Refused", "मना किया"],
  sent: ["Sent", "भेजा"],
  closed: ["Closed", "बंद"],
  reopened: ["Reopened", "फिर खुला"],
};
/** Newest first. Words are outlined, measurements are solid. */
export function TraceList({ trace }: { trace: Trace[] }) {
  const { t } = useLang();
  return (
    <ol className="trace" reversed>
      {trace.toReversed().map((x) => (
        <li key={x.n} className={x.kind}>
          <time dateTime={x.ts}>{clock(x.ts)}</time>
          <b>{t(...KIND[x.kind])}</b>
          <span>{t(x.text_en, x.text_hi)}</span>
          {x.options.length > 1 && (
            <details>
              <summary>{t("Why this one", "यही क्यों")}</summary>
              {x.options.map((o) => `${actionName(o.action, t)}: ${o.cost_min.toFixed(1)} ${t("min", "मिनट")}`).join(". ")}.
              {x.belief[0] && ` ${t("Likeliest then", "तब सबसे संभावित")}: ${causeName(x.belief[0].cause, t)}, ${Math.round(x.belief[0].p * 100)}%.`}
            </details>
          )}
        </li>
      ))}
    </ol>
  );
}

export function ProofTable({ c }: { c: Case }) {
  const { t } = useLang();
  return (
    <table className="proof">
      <caption>{t("Proof per socket. Three reports in a row are needed.", "हर सॉकेट का सबूत। लगातार तीन रिपोर्ट चाहिए।")}</caption>
      <tbody>
        {c.proof.map((p, row) => (
          <tr key={p.socket ?? `unnamed ${row}`}>
            <th scope="row">{p.socket === null ? t("Socket not known yet", "सॉकेट अभी पता नहीं") : `${t("Socket", "सॉकेट")} ${p.socket}`}</th>
            <td className="pips" aria-label={t(`${p.reports} of ${p.needed} reports`, `${p.needed} में से ${p.reports} रिपोर्ट`)}>
              {Array.from({ length: p.needed }, (_, i) => <i key={i} className={i < p.reports ? "on" : undefined} />)}
            </td>
            <td>
              {!p.ok ? (p.battery ? t("not proven", "साबित नहीं") : t("not proven, no battery to test it", "साबित नहीं, जाँचने को बैटरी नहीं")) : p.basis === "mains" ? t("power measured", "बिजली मापी") : t("current measured", "करंट मापा")}
            </td>
          </tr>
        ))}
        {c.retired.map((n) => (
          <tr key={`retired ${n}`}>
            <th scope="row">{t("Socket", "सॉकेट")} {n}</th>
            <td colSpan={2}>{t("out of service", "सेवा से बाहर")}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function TechnicianLine({ c }: { c: Case }) {
  const { t } = useLang();
  const k = c.technician;
  if (!k) return null;
  return (
    <div className="technician-line">
      <h3>{t("Technician", "तकनीशियन")}{k.eta_min != null && `, ${k.eta_min} ${t("minutes away", "मिनट दूर")}`}</h3>
      <p>{t("Brings", "साथ में")}: {k.part}</p>
      <p className="second">{t(k.brief, k.brief_hi)}</p>
    </div>
  );
}
