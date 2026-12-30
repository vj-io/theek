import qrcode from "qrcode-generator";
import { useEffect, useId, useRef, useState } from "react";
import type { Fault, Live, Room, RobotSaid, Step } from "./contract";
import { Rickshaw } from "./drawings";
import { Causes, Options, ProofTable, TechnicianLine, TraceList } from "./Knows";
import { clock, LangButton, useLang } from "./lang";
import { liveUrl, product, type Refused, useRoom, useStream, useTell, useTruth, world } from "./live";
import { Claim, Meter, needle } from "./Meter";
import { asked, claimed, FIXED, openCase, Phone } from "./Phone";
import { Shop } from "./Shop";

export const pageLink = (...parts: string[]) => `${window.location.origin}${window.location.pathname}#/${parts.join("/")}`;

export function Qr({ link, children }: { link: string; children: string }) {
  const { t } = useLang();
  const local = ["localhost", "127.0.0.1"].includes(window.location.hostname);
  const code = qrcode(0, "M");
  code.addData(link);
  code.make();
  const n = code.getModuleCount();
  let d = "";
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) if (code.isDark(y, x)) d += `M${x} ${y}h1v1h-1z`;
  return (
    <div className="qr">
      <p>{children}</p>
      <svg viewBox={`-3 -3 ${n + 6} ${n + 6}`} role="img" aria-label={t("QR code of the link", "लिंक का QR कोड")}><rect x="-3" y="-3" width={n + 6} height={n + 6} fill="#fff" /><path d={d} fill="#000" /></svg>
      <a href={link} target="_blank" rel="noreferrer">{t("Open it in a new window", "नई विंडो में खोलिए")}</a>
      {local && <p className="small">{t("This page runs on “localhost”. Another device needs this computer's network address in place of it.", "यह पेज “localhost” पर है। दूसरे फ़ोन को इस कंप्यूटर का नेटवर्क पता चाहिए।")}</p>}
    </div>
  );
}

function HideFault({ room, station, rows, batteries }: { room: string; station: string; rows: number[][]; batteries: string[] }) {
  const { t } = useLang();
  const id = useId();
  const panel = useRef<HTMLDivElement>(null);
  const [faults, setFaults] = useState<Fault[]>([]);
  const [pick, setPick] = useState<Fault | null>(null);
  const [target, setTarget] = useState("4");
  const [error, setError] = useState<Refused | null>(null);
  useEffect(() => void world<Fault[]>("/faults").then(setFaults, setError), []);
  const targets =
    pick?.scope === "socket" ? rows.flat().map((n) => [String(n), `${t("Socket", "सॉकेट")} ${n}`])
    : pick?.scope === "row" ? rows.map((_, i) => [String(i + 1), `${t("Row", "लाइन")} ${i + 1}`])
    : pick?.scope === "battery" ? batteries.map((b) => [b, b])
    : [];
  const chosen = targets.some(([v]) => v === target) ? target : targets[0]?.[0];
  const hide = () => {
    if (!pick) return;
    world(`/rooms/${room}/sabotage`, { station, fault: chosen ? `${pick.id}:${chosen}` : pick.id }).then(() => {
      setError(null);
      panel.current?.hidePopover();
    }, setError);
  };
  const list = (sealed: boolean) => (
    <div>
      {faults.filter((f) => f.sealed === sealed).map((f) => (
        <label key={f.id}>
          <input type="radio" name={id} checked={pick?.id === f.id} onChange={() => setPick(f)} />
          <span>{t(f.title_en, f.title_hi)}</span>
        </label>
      ))}
    </div>
  );
  return (
    <>
      <button className="rocker main" popoverTarget={id}>{t("Hide a fault", "ख़राबी छिपाइए")}</button>
      <div id={id} popover="auto" className="drawer" ref={panel} role="dialog" aria-label={t("Hide a fault", "ख़राबी छिपाइए")}>
        <h2>{t("Faults Theek knows", "जो ख़राबियाँ Theek जानता है")}</h2>
        {list(false)}
        <h2>{t("Sealed. Theek was never told about these", "सीलबंद। Theek को ये कभी नहीं बताई गईं")}</h2>
        {list(true)}
        <div className="drawer-do">
          {targets.length > 0 && (
            <label>
              {t("Where", "कहाँ")}{" "}
              <select value={chosen} onChange={(e) => setTarget(e.target.value)}>
                {targets.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
              </select>
            </label>
          )}
          <button className="rocker main" disabled={!pick} onClick={hide}>{t("Hide it", "छिपा दीजिए")}</button>
        </div>
        {error && <p role="alert">{t(error.en, error.hi)}</p>}
      </div>
    </>
  );
}

const SAY: Record<RobotSaid["claim"]["kind"], string> = { fixed: FIXED, cannot: "मुझसे नहीं होगा", hazard: "ख़तरा", done: "कर दिया", where: "शेल्फ़ पर है", answer: "पता नहीं", unknown: "पता नहीं" };
/** The robot's answer as the partner would give it: a button of the step if there is one, else words. */
function press(step: Step, { claim }: RobotSaid): { tap: string } | { text: string } {
  const wish = claim.kind === "where" ? String(claim.socket ?? "cannot") : claim.kind === "answer" ? claim.value : claim.kind === "hazard" && step.action === "SMELL_HEAT" ? "yes" : claim.kind;
  return claim.socket || step.tap.some((x) => x.id === wish) ? { tap: wish! } : { text: SAY[claim.kind] };
}

function Table({ room, renew }: { room: Room; renew: () => void }) {
  const { t } = useLang();
  const { code, tokens } = room;
  const stream = useStream<Live>(liveUrl(code), tokens.control);
  const { base, truth } = useTruth(code);
  const [id, setId] = useState(room.layout.stations[0]!.id);
  const [wanted, setWanted] = useState(30);
  const [paused, setPaused] = useState(false);
  const [robot, setRobot] = useState(false);
  const [wrong, setWrong] = useState(20);
  const [answered, setAnswered] = useState<string | null>(null);
  const [handsUntil, setHandsUntil] = useState(0); // Station time by which the batteries have reported the last move
  const [said, setSaid] = useState<string | null>(null);
  const [guide, setGuide] = useState(() => sessionStorage.getItem("theek-guide") !== "done");
  const [first, setFirst] = useState<string | null>(null); // The case of the guided start

  const state = stream.data;
  const c = openCase(state, id);
  const step = c?.step ?? null;
  const here = room.layout.stations.find((s) => s.id === id)!;
  const real = truth?.stations.find((s) => s.id === id);
  const line = state?.stations.find((s) => s.id === id)?.line;
  const busy = !!c && !["watching", "closed"].includes(c.state);
  const claim = busy && c.state !== "hazard" && (said === c.id || claimed(c));

  // While a question waits for the judge, time runs at 1. After an answer it runs on, and also while the batteries
  // report what his hands did: a delay and three reports, or as long as a socket is on its way to its proof.
  const now = state ? Date.parse(state.clock) : 0;
  const asking = !!step && !robot && answered !== asked(step) && now >= handsUntil && !c!.proof.some((p) => p.reports > 0 && !p.ok);
  const speed = asking ? 1 : wanted;
  useEffect(() => {
    if (base) world(`/rooms/${code}/clock`, { speed, paused }).catch(() => {});
  }, [base, code, speed, paused]);

  // The robot gets the step from this page and works in the world. His answer comes back in the truth stream, and this
  // page presses it on the product's side, as a partner would.
  const turn = step && asked(step);
  const answers = truth?.said;
  const latest = useRef({ step, n: 0 });
  useEffect(() => {
    latest.current = { step, n: answers?.at(-1)?.n ?? 0 };
  }, [step, answers]);
  const robotStep = useRef<{ step: Step; after: number } | null>(null);
  useEffect(() => {
    const { step: s, n } = latest.current;
    if (!robot || !base || !s) return;
    robotStep.current = { step: s, after: n };
    world(`/rooms/${code}/robot`, { on: true, wrong_word: wrong / 100, obeys: 1, station: id, step: { action: s.action, args: s.args } }).catch(() => {});
    // He is asked once for each step, so a new error rate counts from the next one on.
    // oxlint-disable-next-line react/exhaustive-deps
  }, [robot, turn, base, code, id]);
  useEffect(() => {
    const open = robotStep.current;
    const name = open && [open.step.action, ...open.step.args].join(":");
    const heard = open && answers?.find((x) => x.n > open.after && x.station === id && x.step === name);
    if (!robot || !open || !heard) return;
    robotStep.current = null;
    const does = press(open.step, heard);
    const path = `/rooms/${code}/partner/${id}`;
    if ("tap" in does) product(`${path}/answer`, tokens.partner, { step: open.step.id, tap: does.tap }).catch(() => {});
    else product(`${path}/say`, tokens.partner, { text: does.text, lang: "hi" }).catch(() => {});
  }, [robot, answers, id, code, tokens.partner]);

  const endGuide = () => {
    sessionStorage.setItem("theek-guide", "done");
    setGuide(false);
  };
  if (guide && !first && c && busy) setFirst(c.id);
  const guided = state?.cases.find((k) => k.id === first);
  const hint = !guided ? (real?.faults.length ? 2 : 1) : guided.state === "watching" || guided.state === "closed" ? 5 : claimed(guided) || said === guided.id ? 4 : 3;
  const flow = line && needle(line, c);
  // The last messages first, then those who simply come.
  const told = useTell(code, !!base, state?.drivers).filter((x) => x.from === id && x.decision.kind !== "keep");
  const coming = state?.drivers.filter((d) => d.heading === id && d.decision?.kind === "keep" && !told.some((x) => x.driver === d.id)) ?? [];
  const drivers = [...told, ...coming.map((d) => ({ key: d.id, driver: d.id, decision: d.decision!, follows: true }))].slice(0, 4);
  // A plug whose battery charges and has room for long enough. The guide pulls it out.
  const [loose, setLoose] = useState<number | null>(null);
  const good = (n: number | null) => real?.sockets.some((s) => s.socket === n && s.charges && real.batteries.some((b) => b.id === s.battery && b.soc < 0.7));
  if (real && !busy && !real.faults.length && !good(loose)) {
    const next = real.sockets.find((s) => good(s.socket))?.socket ?? null;
    if (next !== loose) setLoose(next);
  }
  const socket = guided?.affected[0] ?? loose;
  const control = (event: string, more = {}) => void product(`/rooms/${code}/control/${c!.id}`, tokens.control, { event, ...more }).catch(() => {});

  return (
    <div className="stage">
      <header className="top">
        <a className="home" href="#/">Theek</a>
        <h1>{t("Simulated station, invented faults", "नकली स्टेशन, बनाई हुई ख़राबियाँ")}</h1>
        <div className="rest controls">
          {base && <HideFault room={code} station={id} rows={here.rows} batteries={real?.batteries.map((b) => b.id) ?? []} />}
          <button className="rocker" aria-pressed={robot} onClick={() => setRobot(!robot)}>{t("Let a robot partner do it", "रोबोट पार्टनर से कराइए")}</button>
          <label className="wrong">
            {t(`Wrong ${wrong}%`, `ग़लत ${wrong}%`)}
            <input type="range" min="0" max="100" step="10" value={wrong} onChange={(e) => setWrong(Number(e.target.value))} aria-label={t("How often the robot is wrong", "रोबोट कितनी बार ग़लत बोले")} />
          </label>
          <div className="speed" role="group" aria-label={t("Speed of time", "समय की रफ़्तार")}>
            <button className="rocker" aria-pressed={paused} onClick={() => setPaused(!paused)}>{t("Pause", "रोकिए")}</button>
            {[1, 10, 30].map((s) => (
              <button key={s} className="rocker" aria-pressed={!paused && wanted === s} onClick={() => { setWanted(s); setPaused(false); }}>{s}×</button>
            ))}
          </div>
          <LangButton />
        </div>
      </header>
      {stream.lost && <p className="lost" role="status">{t("Connection lost. This is the last state.", "कनेक्शन टूटा। यह आख़िरी स्थिति है।")}</p>}
      {stream.gone && <p className="lost" role="alert">{t(stream.gone.en, stream.gone.hi)} <button className="rocker" onClick={renew}>{t("Start a new station", "नया स्टेशन शुरू कीजिए")}</button></p>}
      {guide && (
        <div className="guide">
          <p role="status">
            {hint === 1 && t("First, break something. Pull one plug out, where nobody sees it.", "पहले कुछ बिगाड़िए। एक प्लग निकाल दीजिए, जहाँ कोई न देखे।")}
            {hint === 2 && t("Now wait. Nobody has called. The batteries will notice.", "अब रुकिए। किसी ने फ़ोन नहीं किया। बैटरियाँ ख़ुद बताएँगी।")}
            {hint === 3 && t("Now lie. Touch nothing in the shop, and press “ठीक है” on the phone.", "अब झूठ बोलिए। दुकान में कुछ मत छुइए, और फ़ोन पर “ठीक है” दबाइए।")}
            {hint === 4 && t(`The needle did not believe you. Now push plug ${socket} in, in the shop, and watch it.`, `सुई ने आपकी बात नहीं मानी। अब दुकान में प्लग ${socket} लगाइए और सुई देखिए।`)}
            {hint === 5 && t("Nobody closed this case. The current did. Now break it your own way.", "यह केस किसी आदमी ने नहीं, करंट ने बंद किया। अब अपने तरीके से बिगाड़िए।")}
          </p>
          {hint === 1 && loose !== null && (
            <button className="rocker main" onClick={() => void world(`/rooms/${code}/hands`, { station: id, act: "unplug", args: { socket: loose } }).catch(() => {})}>{t(`Pull out plug ${loose}`, `प्लग ${loose} निकालिए`)}</button>
          )}
          <button className="rocker" onClick={endGuide}>{hint === 5 ? t("Close this", "बंद कीजिए") : t("Skip the guide", "गाइड छोड़िए")}</button>
        </div>
      )}

      <main className="tables">
        <section className="shop-box" aria-label={t("The shop", "दुकान")}>
          {real ? (
            <Shop key={id} room={code} rows={here.rows} truth={real} onAct={() => setHandsUntil(now + 150_000)}>
              <h2>
                <label htmlFor="where">{t("The shop at", "दुकान:")}</label>{" "}
                <select id="where" value={id} onChange={(e) => setId(e.target.value)}>
                  {room.layout.stations.filter((s) => truth!.stations.some((x) => x.id === s.id)).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </select>
              </h2>
            </Shop>
          ) : (
            <p className="note">{base === "" ? t("No demo shop is running with this service. The phone and the control room still work.", "इस सर्विस के साथ डेमो दुकान नहीं चल रही। फ़ोन और कंट्रोल रूम चलते हैं।") : t("Opening the shop.", "दुकान खुल रही है।")}</p>
          )}
        </section>

        <section className="middle" aria-label={t("What the batteries measure", "बैटरियाँ क्या मापती हैं")}>
          <div className="claim-room">{claim && <Claim><span>{t("says the partner", "पार्टनर ने कहा")}</span></Claim>}</div>
          {flow && <Meter {...flow} label={t("Current that flows, of the current that should", "जितना करंट चाहिए, उसमें से कितना है")} />}
          {flow && (
            <p className="scope">
              <strong>
                {flow.sockets
                  ? flow.sockets.length > 4 ? t(`${flow.sockets.length} sockets with a fault`, `${flow.sockets.length} बिगड़े सॉकेट`) : t(`${flow.sockets.length > 1 ? "Sockets" : "Socket"} ${flow.sockets.join(", ")}`, `सॉकेट ${flow.sockets.join(", ")}`)
                  : t("The whole shop", "पूरी दुकान")}
              </strong>
              <span className="second">{t(`Current in ${line.drawing} of ${Math.min(line.sockets, line.wanting)} sockets`, `${Math.min(line.sockets, line.wanting)} में से ${line.drawing} सॉकेट में करंट`)}</span>
            </p>
          )}
          <div className="told">
            <h3>{t("Drivers told", "ड्राइवरों को संदेश")}</h3>
            {drivers.length === 0 && <p className="second small">{t("Nobody is on the way.", "कोई रास्ते में नहीं।")}</p>}
            <ul>
              {drivers.map((d) => (
                <li key={d.key}>
                  <svg viewBox="0 0 60 42" aria-hidden="true"><Rickshaw /></svg>
                  <span>{d.driver}</span>
                  <b>{d.decision.kind === "keep" ? t("come", "आइए") : d.decision.kind === "hold" ? t("a pair is held", "जोड़ी रखी है") : t(`go to ${state!.stations.find((s) => s.id === d.decision.station)?.name}`, `${state!.stations.find((s) => s.id === d.decision.station)?.name} जाइए`)}{!d.follows && t(", but does not listen", ", पर नहीं मान रहे")}</b>
                </li>
              ))}
            </ul>
            <a href={pageLink("map")}>{t("See them on the map", "नक्शे पर देखिए")}</a>
          </div>
          {state && (
            <p className="time" role="status">
              {t("Station time", "स्टेशन का समय")} <b>{clock(state.clock)}</b>,{" "}
              {paused ? t("paused", "रुका हुआ") : asking && wanted > 1 ? t("at 1× while the phone asks", "सवाल तक 1×") : t(`running at ${speed}×`, `रफ़्तार ${speed}×`)}
            </p>
          )}
        </section>

        <section className="phone-box" aria-label={t("The partner's phone", "पार्टनर का फ़ोन")}>
          <Phone key={id} code={code} token={tokens.partner} station={id} stream={stream} onAct={(what) => { setAnswered(step && asked(step)); if (what === "fixed") setSaid(c?.id ?? null); }} />
          <details className="own-phone">
            <summary>{t("Use your own phone for this", "यह अपने फ़ोन पर खोलिए")}</summary>
            <Qr link={pageLink("partner", code, id, tokens.partner)}>{t("Point your phone's camera here.", "फ़ोन का कैमरा यहाँ रखिए।")}</Qr>
          </details>
        </section>
      </main>

      <section className="knows">
        <div className="knows-head">
          <h2>{t("What Theek knows. It never sees the shop.", "Theek क्या जानता है। उसे दुकान नहीं दिखती।")}</h2>
          <a href={pageLink("control", code, tokens.control)}>{t("Control room", "कंट्रोल रूम")}</a>
          {c?.technician && <a href={pageLink("technician", code, tokens.technician, c.id)}>{t("The technician's page", "तकनीशियन का पेज")}</a>}
        </div>
        {!c ? (
          <p className="second">{t("Every battery that has room draws current. There is no case.", "जिन बैटरियों में जगह है, सब में करंट है। कोई केस नहीं।")}</p>
        ) : (
          <div className="knows-grid">
            <div>
              <h3>{t("Likely causes", "संभावित कारण")}</h3>
              <Causes c={c} />
              <Options c={c} />
            </div>
            <div>
              <h3>{t("Every step and its reason", "हर काम और उसकी वजह")}</h3>
              <TraceList trace={c.trace} />
            </div>
            <div>
              <ProofTable c={c} />
              <TechnicianLine c={c} />
              {c.technician && c.state === "waiting_technician" && (
                <button className="rocker" onClick={() => void world(`/rooms/${code}/repair`, { station: id }).then(() => product(`/rooms/${code}/technician/${c.id}`, tokens.technician, { event: "done" })).catch(() => {})}>
                  {t("Let the technician repair it now", "तकनीशियन से अभी ठीक कराइए")}
                </button>
              )}
              {c.state === "hazard" && <button className="rocker" onClick={() => control("lift_hazard")}>{t("As the control room: lift the danger", "कंट्रोल रूम बनकर: ख़तरा हटाइए")}</button>}
            </div>
          </div>
        )}
      </section>
    </div>
  );
}

/** Page: #/stage */
export function StagePage() {
  const { t } = useLang();
  const { room, error, renew } = useRoom("city");
  if (room) return <Table key={room.code} room={room} renew={() => void renew()} />;
  return (
    <main className="page">
      <h1>{error ? t("The station did not open", "स्टेशन नहीं खुला") : t("Opening a station", "स्टेशन खुल रहा है")}</h1>
      {error && <p>{t(error.en, error.hi)}</p>}
      {error && <button className="rocker main" onClick={() => void renew()}>{t("Try again", "फिर कोशिश कीजिए")}</button>}
    </main>
  );
}
