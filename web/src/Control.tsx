import { useState } from "react";
import type { Case, Live } from "./contract";
import { Causes, Options, ProofTable, TechnicianLine, TraceList } from "./Knows";
import { causeName, clock, LangButton, some, type T, useLang } from "./lang";
import { liveUrl, product, type Refused, type Stream, useAccess, useStream, world } from "./live";
import { Claim, Meter, needle, unheard } from "./Meter";
import { claimed } from "./Phone";

// Need, not time: people in danger, then cases that wait for a person here, then the rest.
const NEED: Case["state"][] = ["hazard", "human", "working", "verifying", "waiting_technician", "waiting_power", "watching", "closed"];
export const stateName = (s: Case["state"], t: T) =>
  ({
    hazard: t("Danger. Waits for you", "ख़तरा। आपका इंतज़ार"),
    human: t("In your hands", "आपके हाथ में"),
    working: t("Theek works with the partner", "Theek पार्टनर के साथ लगा है"),
    verifying: t("Measuring", "माप रहा है"),
    waiting_technician: t("Technician on the way", "तकनीशियन रास्ते में"),
    waiting_power: t("Area without power", "इलाके में बिजली नहीं"),
    watching: t("Proven, watched for 48 hours", "साबित, 48 घंटे नज़र"),
    closed: t("Closed", "बंद"),
  })[s];

/** Why the page does not show the present: the connection is lost, or the link is dead for good. Never both. */
export function StreamLine({ stream, own }: { stream?: Stream<unknown>; own?: { error: Refused | null; renew?: () => Promise<void> } }) {
  const { t } = useLang();
  if (stream?.lost) return <p className="lost" role="status">{t(`Connection lost, last state from ${clock(stream.at)}.`, `कनेक्शन टूटा, ${clock(stream.at)} की स्थिति।`)}</p>;
  const no = own?.error ?? stream?.gone;
  if (!no) return null;
  return (
    <p className="lost" role="alert">
      {t(no.en, no.hi)} {own?.renew && <button className="rocker" onClick={() => void own.renew!()}>{t("Start again", "फिर से शुरू कीजिए")}</button>}
    </p>
  );
}

export function PageTop({ title, ...line }: { title: string } & Parameters<typeof StreamLine>[0]) {
  return (
    <>
      <title>{`${title}. Theek`}</title>
      <header className="top">
        <a className="home" href="#/">Theek</a>
        <h1>{title}</h1>
        <span className="rest"><LangButton /></span>
      </header>
      <StreamLine {...line} />
    </>
  );
}

/** A table room has no power line, and its sockets are real devices. Everything else is the simulated city. */
export const simulated = (title: string, state: Live | null, t: T) => (state?.stations.some((s) => s.feeder) ? t(`${title}. Simulated stations`, `${title}। नकली स्टेशन`) : title);

/** Page: #/control/ROOM/TOKEN */
export function ControlPage({ args: [code, token] }: { args: string[] }) {
  const { t } = useLang();
  const access = useAccess("control", code, token);
  const stream = useStream<Live>(liveUrl(access.code), access.token);
  const [picked, pick] = useState<string | null>(null);
  const [socket, setSocket] = useState<number | null>(null);
  const [error, setError] = useState<Refused | null>(null);
  const state = stream.data;
  const cases = (state?.cases ?? []).toSorted((a, b) => NEED.indexOf(a.state) - NEED.indexOf(b.state) || a.opened.localeCompare(b.opened));
  const c = cases.find((x) => x.id === picked) ?? cases[0];
  const name = (id: string) => state?.stations.find((s) => s.id === id)?.name ?? id;
  const send = (event: string) =>
    void product(`/rooms/${access.code}/control/${c!.id}`, access.token, { event }).then(() => setError(null), setError);
  // In the demo nobody stands in the shop to tape the socket off, so this page does it in the world.
  const close = (n: number) =>
    void product(`/rooms/${access.code}/control/${c!.id}`, access.token, { event: "retire_socket", socket: n }).then(() => {
      setError(null);
      void world(`/rooms/${access.code}/hands`, { station: c!.station, act: "close_socket", args: { socket: n } }).catch(() => {});
    }, setError);
  const inUse = c?.affected.filter((n) => !c.retired.includes(n)) ?? [];
  const retire = inUse.includes(socket ?? 0) ? socket : (inUse[0] ?? null);
  const now = c && needle(c.line, c);
  const since = (x: Case) => {
    const { value, of } = needle(x.line, x);
    return t(`Since ${clock(x.opened)}, current at ${value} of ${of} sockets`, `${clock(x.opened)} से, ${of} में से ${value} सॉकेट में करंट`);
  };
  return (
    <>
      <PageTop title={simulated(t("Control room", "कंट्रोल रूम"), state, t)} stream={stream} own={access} />
      <main className="control">
        <section>
          <h2>{t("Cases, most urgent first", "केस, सबसे ज़रूरी पहले")}</h2>
          {state && cases.length === 0 && (
            <p>{state.stations.every((s) => unheard(s.line)) ? t("Waiting for the batteries.", "बैटरियों की रिपोर्ट का इंतज़ार है।") : t("No case. Every station with room to charge draws current.", "कोई केस नहीं। जहाँ चार्ज की जगह है, वहाँ करंट है।")}</p>
          )}
          <ul className="cases">
            {cases.map((x) => (
              <li key={x.id}>
                <button aria-pressed={x === c} className={x.state} onClick={() => pick(x.id)}>
                  <strong>{name(x.station)}</strong>
                  <span>{stateName(x.state, t)}</span>
                  <span className="small">{since(x)}</span>
                </button>
              </li>
            ))}
          </ul>
        </section>

        {c && now && (
          <section className="case" aria-label={name(c.station)}>
            <div className="case-head">
              <div>
                <h2>{name(c.station)}</h2>
                <p>{stateName(c.state, t)}{t(". ", "। ")}{c.opened_by === "batteries" ? t("Opened by the batteries.", "बैटरियों ने खोला।") : t("Opened by a person.", "किसी व्यक्ति ने खोला।")}</p>
                <div className="case-do">
                  {c.state === "hazard" && <button className="rocker main" onClick={() => send("lift_hazard")}>{t("Lift the danger", "ख़तरा हटाइए")}</button>}
                  {c.state === "human" && <button className="rocker main" onClick={() => send("hand_back")}>{t("Hand back to Theek", "Theek को वापस दीजिए")}</button>}
                  {!["human", "hazard", "watching", "closed"].includes(c.state) && <button className="rocker" onClick={() => send("take_over")}>{t("Take over", "अपने हाथ में लीजिए")}</button>}
                  {retire !== null && !["watching", "closed"].includes(c.state) && (
                    <span className="retire">
                      <select aria-label={t("Socket", "सॉकेट")} value={retire} onChange={(e) => setSocket(Number(e.target.value))}>
                        {inUse.map((n) => <option key={n} value={n}>{t("Socket", "सॉकेट")} {n}</option>)}
                      </select>
                      <button className="rocker" onClick={() => close(retire)}>{t("Take out of service", "सेवा से हटाइए")}</button>
                    </span>
                  )}
                </div>
                {error && <p role="alert">{t(error.en, error.hi)}</p>}
              </div>
              <div className="case-meter">
                <Meter {...now} label={t("Current at the sockets of this case", "इस केस के सॉकेट में करंट")} />
                {claimed(c) && !["watching", "closed", "hazard"].includes(c.state) && <Claim side="left"><span>{t("says the partner", "पार्टनर ने कहा")}</span></Claim>}
              </div>
            </div>
            <div className="case-grid">
              <div>
                <h3>{t("Every step and its reason", "हर काम और उसकी वजह")}</h3>
                <TraceList trace={c.trace} />
              </div>
              <div>
                <h3>{t("Likely causes", "संभावित कारण")}</h3>
                <Causes c={c} />
                <div className="gap"><ProofTable c={c} /></div>
                <Options c={c} />
                <TechnicianLine c={c} />
              </div>
            </div>
          </section>
        )}

        {state && (
          <section className="learned">
            <h2>{t("Learned from proven cases", "साबित केसों से सीखा")}</h2>
            <div className="case-grid">
              <table>
                <caption>{t("What the fault really was", "असल में ख़राबी क्या थी")}</caption>
                <tbody>{state.learned.mix.map((m) => <tr key={m.cause}><th scope="row">{causeName(m.cause, t)}</th><td>{t(some(m.n, "case"), `${m.n} केस`)}</td></tr>)}</tbody>
              </table>
              <table>
                <caption>{t("How often a partner's word matched the current", "पार्टनर की बात करंट से कितनी बार मिली")}</caption>
                <tbody>{state.learned.partners.map((p) => <tr key={p.station}><th scope="row">{name(p.station)}</th><td>{t(`${p.right} of ${p.asked}`, `${p.asked} में से ${p.right}`)}</td></tr>)}</tbody>
              </table>
            </div>
          </section>
        )}
      </main>
    </>
  );
}
