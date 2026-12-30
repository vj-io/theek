import qrcode from "qrcode-generator";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import type { Case, Fault, Live, Room, RobotSaid, Step } from "./contract";
import { StreamLine } from "./Control";
import { Rickshaw } from "./drawings";
import { Causes, Options, ProofTable, TechnicianLine, TraceList } from "./Knows";
import { causeName, clock, LangButton, short, useLang } from "./lang";
import { liveUrl, product, type Refused, useRoom, useStream, useTell, useTruth, world } from "./live";
import { Claim, Meter, unheard, useNeedle } from "./Meter";
import { claimed, openCase, Phone } from "./Phone";
import { Shop } from "./Shop";

export const pageLink = (...parts: string[]) => `${window.location.origin}${window.location.pathname}#/${parts.join("/")}`;

/** Links for a second device. Under "localhost" a QR code would send the phone to itself. */
export function Links({ links }: { links: [name: string, link: string][] }) {
  const { t } = useLang();
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(window.location.hostname);
  return (
    <div className="codes">
      {local && <p>{t("To use a phone in the same network, start with", "उसी नेटवर्क का फ़ोन जोड़ने के लिए ऐसे शुरू कीजिए:")} <code>uv run theek --lan</code></p>}
      {links.map(([name, link]) => (
        <div className="qr" key={name}>
          <p>{name}</p>
          {!local && <Qr link={link} />}
          <a href={link} target="_blank" rel="noreferrer">{t("Open it in a new window", "नई विंडो में खोलिए")}</a>
        </div>
      ))}
    </div>
  );
}

function Qr({ link }: { link: string }) {
  const { t } = useLang();
  const code = qrcode(0, "M");
  code.addData(link);
  code.make();
  const n = code.getModuleCount();
  let d = "";
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) if (code.isDark(y, x)) d += `M${x} ${y}h1v1h-1z`;
  return <svg viewBox={`-3 -3 ${n + 6} ${n + 6}`} role="img" aria-label={t("QR code of the link", "लिंक का QR कोड")}><rect x="-3" y="-3" width={n + 6} height={n + 6} fill="#fff" /><path d={d} fill="#000" /></svg>;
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
    : pick?.scope === "battery" ? batteries.map((b) => [b, `${t("Battery", "बैटरी")} ${short(b)}`])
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

/** The robot's answer as the partner would press it: the button of the step, or one of those that are always there. */
function press({ claim }: RobotSaid): string {
  if (claim.kind === "where") return String(claim.socket ?? "shelf");
  if (claim.kind === "answer" && claim.value) return claim.value;
  return claim.kind === "answer" || claim.kind === "unknown" ? "cannot" : claim.kind;
}

function Table({ room, own }: { room: Room; own: ReturnType<typeof useRoom> }) {
  const { t } = useLang();
  const { code, tokens } = room;
  const stream = useStream<Live>(liveUrl(code), tokens.control);
  const { base, truth, stream: shop } = useTruth(code);
  const [id, setId] = useState(room.layout.stations[0]!.id);
  const [robot, setRobot] = useState(false);
  const [wrong, setWrong] = useState(20);
  const [free, setFree] = useState<string | null>(null); // The question during which he chose a speed himself
  const [handsUntil, setHandsUntil] = useState(0); // Station time by which the batteries have reported the last move
  const [said, setSaid] = useState<string | null>(null);
  const [guide, setGuide] = useState(() => sessionStorage.getItem("theek-guide") ?? ""); // Its case, or "done"
  useEffect(() => sessionStorage.setItem("theek-guide", guide), [guide]);
  // One line for every control of this page that failed. The next one that works takes it away.
  const [failed, setFailed] = useState<Refused | null>(null);
  const run = useCallback((call: Promise<unknown>) => void call.then(() => setFailed(null), setFailed), []);

  const state = stream.data;
  const c = openCase(state, id);
  const step = c?.step ?? null;
  const here = room.layout.stations.find((s) => s.id === id)!;
  const real = truth?.stations.find((s) => s.id === id);
  const line = state?.stations.find((s) => s.id === id)?.line;
  const busy = !!c && !["watching", "closed"].includes(c.state);
  const claim = busy && c.state !== "hazard" && (said === c.id || claimed(c));

  const flow = useNeedle(line, c, claim);
  const top = c?.belief.filter((b) => b.cause !== "UNKNOWN").sort((a, b) => b.p - a.p)[0];

  // The clock belongs to the room, so this page shows it and does not set it on its own, with one exception: while a
  // question waits for the judge, time runs at 1. Then the speed that was found comes back. It also runs on while the
  // batteries report what his hands did: a delay and three reports, or as long as a socket is on its way to its proof.
  // A page on which nobody has pressed anything only watches.
  const { speed, paused } = truth ?? { speed: room.speed, paused: false };
  const setClock = useCallback((to: { speed?: number; paused?: boolean }) => run(world(`/rooms/${code}/clock`, to)), [code, run]);
  const now = state?.clock ? Date.parse(state.clock) : 0;
  const mended = c?.opened_by === "batteries" && real?.faults.length === 0; // The current will show it, with or without an answer
  const open = c?.trace.findLast((x) => x.kind === "asked" || x.kind === "heard")?.kind === "asked";
  const asking =
    !!step && open && !robot && !mended && free !== step.id && now >= handsUntil && !c.proof.some((p) => p.reports > 0 && !p.ok) && navigator.userActivation.hasBeenActive;
  const known = !!state && !!truth;
  const found = `theek-speed-${code}`;
  useEffect(() => {
    if (!known) return;
    const before = sessionStorage.getItem(found);
    if (asking && !before && speed > 1) {
      sessionStorage.setItem(found, String(speed));
      setClock({ speed: 1 });
    }
    if (!asking && before) {
      sessionStorage.removeItem(found);
      setClock({ speed: Number(before) });
    }
  }, [known, asking, speed, found, setClock]);

  // The robot gets the step from this page and works in the world. His answer comes back in the truth stream, and this
  // page presses it on the product's side, as a partner would.
  const turn = step?.id;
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
    run(world(`/rooms/${code}/robot`, { on: true, wrong_word: wrong / 100, obeys: 1, station: id, step: { action: s.action, args: s.args } }));
    // He is asked once for each step, so a new error rate counts from the next one on.
    // oxlint-disable-next-line react/exhaustive-deps
  }, [robot, turn, base, code, id]);
  useEffect(() => {
    const ask = robotStep.current;
    const name = ask && [ask.step.action, ...ask.step.args].join(":");
    const heard = ask && answers?.find((x) => x.n > ask.after && x.station === id && x.step === name);
    if (!robot || !ask || !heard) return;
    robotStep.current = null;
    product(`/rooms/${code}/partner/${id}/answer`, tokens.partner, { step: ask.step.id, tap: press(heard) }).catch((e: Refused) => {
      if (e.status !== 409) setFailed(e); // 409: the step was over before he answered
    });
  }, [robot, answers, id, code, tokens.partner]);

  const guided = state?.cases.find((k) => k.id === guide);
  if (guide !== "done" && !guided && c && busy) setGuide(c.id);
  const proven = (k?: Case | null) => k?.state === "watching" || k?.state === "closed";
  const hint = guide === "done" ? 0 : !guided ? (real?.faults.length ? 2 : 1) : proven(guided) ? 5 : mended || claimed(guided) || said === guided.id ? 4 : 3;
  const last = c ?? state?.cases.findLast((k) => k.station === id); // openCase leaves out the closed ones
  // The last messages first, then those who simply come.
  const told = useTell(code, !!base, state?.drivers).filter((x) => x.from === id && x.decision.kind !== "keep");
  const coming = state?.drivers.filter((d) => d.heading === id && d.decision?.kind === "keep" && !told.some((x) => x.driver === d.id)) ?? [];
  const drivers = [...told, ...coming.map((d) => ({ key: d.id, driver: d.id, decision: d.decision!, follows: true }))].slice(0, 4);
  // The guide waits until every battery that charges has said so: one that never did cannot be seen to stop.
  const reported = !!real && !!line && line.drawing >= real.sockets.filter((s) => s.charges).length;

  const choose = (to: number) => {
    sessionStorage.removeItem(found);
    setFree(step?.id ?? null);
    setClock({ speed: to, paused: false });
  };
  const silent = (shop.lost || shop.gone) && !stream.lost && !stream.gone;
  const trouble = silent ? t("The demo shop does not answer. This is its last state.", "डेमो दुकान जवाब नहीं दे रही। यह उसकी आख़िरी स्थिति है।") : failed && t(failed.en, failed.hi);

  return (
    <div className={hint > 0 && hint < 5 ? "stage guided" : "stage"} data-hint={hint || undefined}>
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
            <button className="rocker" aria-pressed={paused} onClick={() => setClock({ paused: !paused })}>{t("Pause", "रोकिए")}</button>
            {[1, 10, 30].map((s) => (
              <button key={s} className="rocker" aria-pressed={!paused && speed === s} onClick={() => choose(s)}>{s}×</button>
            ))}
          </div>
          <LangButton />
        </div>
      </header>
      <StreamLine stream={stream} own={own} />
      {trouble && <p className="lost" role="alert">{trouble}</p>}
      {hint > 0 && (
        <div className="guide">
          <div role="status">
            <p>
              {hint === 1 && t("Switch this shop off.", "इस दुकान की बिजली बंद कीजिए।")}
              {hint === 2 && t("Nobody has called. The batteries notice.", "किसी ने फ़ोन नहीं किया। बैटरियाँ ख़ुद बता रही हैं।")}
              {hint === 3 && t(<>Now lie. Press “<span lang="hi">ठीक है</span>” on the phone.</>, <>अब झूठ बोलिए। फ़ोन पर “ठीक है” दबाइए।</>)}
              {hint === 4 && (mended ? t("The shop works again.", "दुकान फिर चल रही है।") : t("The needle did not believe you.", "सुई ने आपकी बात नहीं मानी।"))}
              {hint === 5 && t("Nobody closed this case. The current did.", "यह केस किसी आदमी ने नहीं, करंट ने बंद किया।")}
            </p>
            <p className="small">
              {hint === 1 && t("Nobody will see you.", "कोई नहीं देख रहा।")}
              {hint === 3 && t("Touch nothing in the shop.", "दुकान में कुछ मत छुइए।")}
              {hint === 4 && !mended && t("Now be honest: do what the phone asks.", "अब सच बोलिए: जो फ़ोन कहे, वही कीजिए।")}
              {hint === 4 && mended && (step?.waits_for === "word" ? t("Now answer the question on the phone.", "अब फ़ोन के सवाल का जवाब दीजिए।") : t("Now the batteries measure.", "अब बैटरियाँ माप रही हैं।"))}
              {hint === 5 && t("Now break it your own way.", "अब अपने तरीके से बिगाड़िए।")}
            </p>
          </div>
          {hint === 1 && reported && (
            <button className="rocker main" onClick={() => run(world(`/rooms/${code}/hands`, { station: id, act: "lever", args: { which: "main", up: false } }))}>{t("Drop the main lever", "मेन लीवर गिराइए")}</button>
          )}
          <button className="rocker" onClick={() => setGuide("done")}>{hint === 5 ? t("Close this", "बंद कीजिए") : t("Skip the guide", "गाइड छोड़िए")}</button>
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
          <div className="claim-room">
            {claim && <Claim><span>{t("says the shopkeeper", "दुकानदार ने कहा")}</span></Claim>}
            <div role="status">{proven(last) && <strong className="proven">{t("Closed by the current", "करंट ने बंद किया")}</strong>}</div>
          </div>
          {flow && <Meter {...flow} label={t("Current that flows, of the current that should", "जितना करंट चाहिए, उसमें से कितना है")} />}
          {flow && line && (
            <p className="scope">
              <strong>
                {!flow.sockets
                  ? t("The whole shop", "पूरी दुकान")
                  : flow.of > 4 || flow.sockets.length < flow.of
                    ? t(`${flow.of} ${flow.of > 1 ? "sockets" : "socket"} with a fault`, `${flow.of} बिगड़े सॉकेट`)
                    : t(`${flow.of > 1 ? "Sockets" : "Socket"} ${flow.sockets.join(", ")}`, `सॉकेट ${flow.sockets.join(", ")}`)}
              </strong>
              <span className="second">{unheard(line) ? t("Waiting for the batteries.", "बैटरियों की रिपोर्ट का इंतज़ार है।") : flow.sockets && t(`Current in ${line.drawing} of ${Math.min(line.sockets, line.wanting)} sockets`, `${Math.min(line.sockets, line.wanting)} में से ${line.drawing} सॉकेट में करंट`)}</span>
            </p>
          )}
          {top && (
            <div className="thinks">
              <h3>{t("Theek thinks", "Theek का अनुमान")}</h3>
              <p>{top.p < 0.5 ? t("Theek is not sure yet", "Theek को अभी पक्का नहीं") : `${causeName(top.cause, t)}, ${Math.round(top.p * 100)}%`}</p>
            </div>
          )}
          {state && (
            <p className="time">
              {t("Station time", "स्टेशन का समय")} <b>{clock(state.clock)}</b>,{" "}
              {paused ? t("paused", "रुका हुआ") : asking && speed === 1 ? t("at 1× while the phone asks", "सवाल तक 1×") : t(`running at ${speed}×`, `रफ़्तार ${speed}×`)}
            </p>
          )}
        </section>

        <section className="phone-box" aria-label={t("The partner's phone", "पार्टनर का फ़ोन")}>
          <Phone key={id} code={code} token={tokens.partner} station={id} stream={stream} onAct={(what) => { if (what === "fixed") setSaid(c?.id ?? null); }} />
          <details className="own-phone">
            <summary>{t("Use your own phone for this", "यह अपने फ़ोन पर खोलिए")}</summary>
            <Links links={[[t("The partner's phone", "पार्टनर का फ़ोन"), pageLink("partner", code, id, tokens.partner)]]} />
          </details>
        </section>
      </main>

      <section className="knows">
        <div className="knows-head">
          <h2>{t("What Theek knows. It never sees the shop.", "Theek क्या जानता है। उसे दुकान नहीं दिखती।")}</h2>
          <a href={pageLink("control", code, tokens.control)}>{t("Control room", "कंट्रोल रूम")}</a>
          {c?.technician && <a href={pageLink("technician", code, tokens.technician, c.id)}>{t("The technician's page", "तकनीशियन का पेज")}</a>}
        </div>
        <div className="knows-grid">
          {!c ? (
            <p className="second no-case">{!line || unheard(line) ? t("Waiting for the batteries.", "बैटरियों की रिपोर्ट का इंतज़ार है।") : t("Every battery that has room draws current. There is no case.", "जिन बैटरियों में जगह है, सब में करंट है। कोई केस नहीं।")}</p>
          ) : (
            <>
              <div>
                <h3>{t("Likely causes", "संभावित कारण")}</h3>
                <Causes c={c} />
                <div className="gap"><ProofTable c={c} /></div>
              </div>
              <div>
                <h3>{t("Every step and its reason", "हर काम और उसकी वजह")}</h3>
                <TraceList trace={c.trace} />
              </div>
            </>
          )}
          <div>
            {c && <Options c={c} />}
            {c && <TechnicianLine c={c} />}
            {c?.technician && ["sent", "arrived"].includes(c.technician.state) && (
              <button className="rocker" onClick={() => run(world(`/rooms/${code}/repair`, { station: id }).then(() => product(`/rooms/${code}/technician/${c.id}`, tokens.technician, { event: "done" })))}>
                {t("Let the technician repair it now", "तकनीशियन से अभी ठीक कराइए")}
              </button>
            )}
            {c?.state === "hazard" && <button className="rocker" onClick={() => run(product(`/rooms/${code}/control/${c.id}`, tokens.control, { event: "lift_hazard" }))}>{t("As the control room: lift the danger", "कंट्रोल रूम बनकर: ख़तरा हटाइए")}</button>}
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
          </div>
        </div>
      </section>
    </div>
  );
}

/** Page: #/stage */
export function StagePage() {
  const { t } = useLang();
  const own = useRoom("city");
  const { room, error, renew } = own;
  if (room) return <Table key={room.code} room={room} own={own} />;
  return (
    <main className="page">
      <h1>{error ? t("The station did not open", "स्टेशन नहीं खुला") : t("Opening a station", "स्टेशन खुल रहा है")}</h1>
      {error && <p>{t(error.en, error.hi)}</p>}
      {error && <button className="rocker main" onClick={() => void renew()}>{t("Try again", "फिर कोशिश कीजिए")}</button>}
    </main>
  );
}
