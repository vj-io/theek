// What Theek knows, from the product's state alone.
import type { Case, Option, Trace } from "./contract";
import { actionName, causeName, clock, some, useLang } from "./lang";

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
  // The chosen one, then the others as they come: cheapest first
  const options = (c.trace.findLast((x) => x.options.length > 0)?.options ?? []).toSorted((a, b) => Number(b.chosen) - Number(a.chosen));
  const best = options[0];
  if (!best) return null;
  /** Against the chosen one. A cheaper one may stand here too: safety or a rule decided against it. */
  const more = (o: Option) => {
    const d = o.cost_min - best.cost_min;
    return `${d < 0 ? "−" : "+"}${Math.abs(d).toFixed(Math.abs(d) < 1 && d !== 0 ? 1 : 0)} ${t("min", "मिनट")}`;
  };
  const cheapest = options.every((o) => o.cost_min >= best.cost_min);
  const rows = (list: Option[]) => (
    <tbody>
      {list.map((o) => (
        <tr key={o.action} className={o.chosen ? "chosen" : undefined}>
          <th scope="row">{actionName(o.action, t)}</th>
          <td>{o !== best ? more(o) : cheapest ? t("best", "सबसे अच्छा") : t("chosen", "चुना गया")}</td>
        </tr>
      ))}
    </tbody>
  );
  return (
    <div className="options">
      <table>
        <caption>{t("Next step, by expected minutes lost", "अगला काम, अनुमानित मिनट के हिसाब से")}</caption>
        {rows(options.slice(0, 4))}
      </table>
      {options.length > 4 && (
        <details>
          <summary>{t("More", "और")}</summary>
          <table>{rows(options.slice(4))}</table>
        </details>
      )}
    </div>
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
        {c.proof.map((p) => (
          <tr key={p.socket}>
            <th scope="row">{t("Socket", "सॉकेट")} {p.socket}</th>
            <td className="pips" aria-label={t(`${p.reports} of ${p.needed} reports`, `${p.needed} में से ${p.reports} रिपोर्ट`)}>
              {Array.from({ length: p.needed }, (_, i) => <i key={i} className={i < p.reports ? "on" : undefined} />)}
            </td>
            <td>
              {!p.ok ? t("not proven yet", "अभी साबित नहीं") : p.basis === "mains" ? t("power measured", "बिजली मापी") : t("current measured", "करंट मापा")}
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
      {c.proof.some((p) => !p.ok && !p.battery) && (
        <tfoot>
          <tr>
            <td colSpan={3} className="second small">{t("Theek does not know which battery stands in which socket.", "Theek को नहीं पता कि कौन सी बैटरी किस सॉकेट में है।")}</td>
          </tr>
        </tfoot>
      )}
    </table>
  );
}

export function TechnicianLine({ c }: { c: Case }) {
  const { t } = useLang();
  const k = c.technician;
  if (!k) return null;
  return (
    <div className="technician-line">
      <h3>{t("Technician", "तकनीशियन")}{k.eta_min != null && `, ${t(`${some(k.eta_min, "minute")} away`, `${k.eta_min} मिनट दूर`)}`}</h3>
      <p>{t("Brings", "साथ में")}: {k.part}</p>
      <p className="second">{t(k.brief, k.brief_hi)}</p>
    </div>
  );
}
