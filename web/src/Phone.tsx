import { useCallback, useEffect, useRef, useState } from "react";
import type { Case, Live, Reply, Said, Step } from "./contract";
import { DangerSkull, RackPicture, StepPicture } from "./drawings";
import { clock, type Lang, LangScope, some } from "./lang";
import { liveUrl, product, Refused, type Stream, useAccess, useStream } from "./live";
import { Claim, Meter, needle, unheard } from "./Meter";

type Words = [hi: string, en: string];

/** Did somebody say "it is fine" in this case? Read from the record, so a second phone and the robot count too.
 *  The button "No, all fine" (नहीं, सब ठीक) answers the question about smoke and is no such claim. */
export const claimed = (c?: Case | null) => !!c?.trace.some((x) => x.claim?.kind === "fixed");

/** The case that needs somebody, else the one that is only being watched. */
export const openCase = (state: Live | null, station: string) => {
  const mine = state?.cases.filter((c) => c.station === station && c.state !== "closed") ?? [];
  return mine.findLast((c) => c.state !== "watching") ?? mine.at(-1) ?? null;
};

let touched = false; // Browsers stay silent until the first touch.
if (typeof window !== "undefined") window.addEventListener("pointerdown", () => (touched = true), { once: true });
let voice: HTMLAudioElement | null = null;
async function speak(clips: string[], lang: Lang) {
  voice?.pause();
  const mine = (voice = new Audio());
  for (const clip of clips) {
    mine.src = `./voice/${lang}/${clip}.m4a`;
    try {
      await mine.play();
      await new Promise((r) => (mine.onended = mine.onpause = r));
    } catch {
      return; // No clip: the sentence still stands on the screen.
    }
    if (voice !== mine) return;
  }
}

/** The words of `danger_stop` in phrases.yaml. They stand here because the plate must not wait for the network. */
const STOP: Words = ["रुक जाइए! अभी किसी भी चीज़ को हाथ मत लगाइए।", "Stop now! Please do not touch anything at all."];

function situation(c: Case | null, line: Live["stations"][number]["line"]): { big: Words; more?: Words } {
  const of = Math.min(line.sockets, line.wanting);
  switch (c?.state) {
    case undefined:
      if (unheard(line)) return { big: ["बैटरियों की रिपोर्ट का इंतज़ार है।", "Waiting for the batteries."] };
      return of > 0
        ? { big: [`${of} में से ${line.drawing} सॉकेट में करंट है।`, `Current flows in ${line.drawing} of ${of} sockets.`] }
        : { big: ["सब बैटरी भरी हैं।", "Every battery is full."] };
    case "watching":
    case "closed":
      return { big: ["करंट लौट आया। काम पूरा।", "Current is back. All done."], more: ["हम 48 घंटे नज़र रखेंगे।", "We keep watching for 48 hours."] };
    case "waiting_power":
      return { big: ["इलाके में बिजली नहीं है।", "The area has no power."], more: ["आपको कुछ नहीं करना है।", "There is nothing for you to do."] };
    case "waiting_technician": {
      const eta = c.technician?.eta_min;
      return {
        big: ["तकनीशियन आ रहा है।", "A technician is coming."],
        more: eta == null ? undefined : [`करीब ${eta} मिनट में। बाकी सॉकेट चलाते रहिए।`, `In about ${some(eta, "minute")}. Keep using the other sockets.`],
      };
    }
    case "human":
      return { big: ["अब कंट्रोल रूम देख रहा है।", "The control room has taken over."], more: ["वे आपसे बात करेंगे।", "They will speak to you."] };
    default:
      return { big: ["बैटरियाँ देख रहे हैं।", "Looking at the batteries."], more: ["थोड़ा रुकिए।", "One moment."] };
  }
}

const Two = ({ w: [hi, en], first }: { w: Words; first: Lang }) => (
  <>
    <span lang={first}>{first === "hi" ? hi : en}</span>
    <span className="second small" lang={first === "hi" ? "en" : "hi"}>{first === "hi" ? en : hi}</span>
  </>
);

export function Phone({
  code,
  token,
  station: id,
  stream,
  onAct,
}: {
  code: string;
  token: string;
  station: string;
  stream: Stream<Live>;
  onAct?: (what: "answer" | "fixed") => void;
}) {
  const [first, setFirst] = useState<Lang>("hi");
  const [said, setSaid] = useState<string | null>(null);
  const [reply, setReply] = useState<{ on: string; w: Words } | null>(null);
  const [answered, setAnswered] = useState<string | null>(null);
  // A danger that has not gone out yet outlives a reload.
  const unsent = `theek-danger-${code}-${id}`;
  const [danger, setDanger] = useState<"no" | "sending" | "failed">(() => (sessionStorage.getItem(unsent) ? "sending" : "no"));
  const [hears, setHears] = useState(false);
  const [listening, setListening] = useState(false);
  const root = useRef<HTMLElement>(null);

  const station = stream.data?.stations.find((s) => s.id === id);
  const c = openCase(stream.data, id);
  const step = c?.step ?? null;
  // A reply belongs to the moment in which it was given.
  const moment = [c?.id, c?.state, step?.id, stream.turn].join();
  const base = `/rooms/${code}/partner/${id}`;
  const both = useCallback((w: Words) => (first === "hi" ? w : ([w[1], w[0]] as Words)), [first]);
  const langs: Lang[] = first === "hi" ? ["hi", "en"] : ["en", "hi"];

  useEffect(() => {
    if (step && touched) void speak(step.clips, first);
    // Speak once for a new step, not again when the language is swapped.
    // oxlint-disable-next-line react/exhaustive-deps
  }, [step?.id]);

  // The microphone is offered only where a recogniser answers.
  useEffect(() => {
    if (!navigator.mediaDevices || !window.MediaRecorder) return;
    product("/hear", token, new Blob()).then(
      () => setHears(true),
      (e: Refused) => setHears(e.status === 400 || e.status === 422),
    );
  }, [token]);

  // Danger shows at once and stays. From the moment the server knows, only the control room can lift it.
  const known = c?.state === "hazard";
  if (known && danger !== "no") setDanger("no");
  const pressed = danger !== "no";
  useEffect(() => {
    if (pressed) sessionStorage.setItem(unsent, "yes");
    else sessionStorage.removeItem(unsent);
  }, [pressed, unsent]);
  useEffect(() => {
    if (!pressed) return;
    const tellThem = () =>
      product(`${base}/danger`, token, {}).then(
        () => setDanger((d) => (d === "failed" ? "sending" : d)),
        () => setDanger((d) => (d === "sending" ? "failed" : d)),
      );
    void tellThem();
    const again = setInterval(tellThem, 3000);
    return () => clearInterval(again);
  }, [pressed, base, token]);
  const hazard = known || pressed;
  useEffect(() => {
    if (!hazard) return;
    root.current?.focus();
    if (touched) void speak(["danger_stop"], first);
    // oxlint-disable-next-line react/exhaustive-deps
  }, [hazard]);

  const tell = (w: Words) => setReply({ on: moment, w });
  // The pressed button goes away. Without this the keyboard would start again at the top of the page.
  const stay = () => root.current?.focus({ preventScroll: true });
  const fail = (e: Refused) => {
    setAnswered(null);
    if (e.status !== 409) tell([e.hi, e.en]);
  };
  const send = (text: string, lang: Lang) =>
    product<Said>(`${base}/say`, token, { text, lang }).then((r) => {
      tell([r.reply_hi, r.reply_en]);
      const kinds = r.understood.map((u) => u.kind);
      if (kinds.includes("fixed")) setSaid(c?.id ?? null);
      onAct?.(kinds.includes("fixed") ? "fixed" : "answer");
    }, fail);
  /** The two buttons that are always there. "It is fine" is a word: it answers no question, so the question stays. */
  const always = (tap: "fixed" | "cannot") => {
    if (step && (tap === "cannot" || step.waits_for === "current")) setAnswered(step.id);
    product<Reply>(`${base}/answer`, token, { step: step?.id ?? null, tap }).then((r) => {
      tell([r.reply_hi, r.reply_en]);
      if (tap === "fixed") setSaid(c?.id ?? null);
      onAct?.(tap === "fixed" ? "fixed" : "answer");
    }, fail);
  };
  const answer = (s: Step, tap: string) => {
    if (s.action === "SMELL_HEAT" && tap === "yes") return setDanger("sending");
    setAnswered(s.id);
    stay();
    product(`${base}/answer`, token, { step: s.id, tap }).then(() => onAct?.("answer"), fail);
  };
  const report = () => {
    stay();
    product(`${base}/report`, token, {}).then(() => onAct?.("answer"), fail);
  };
  const listen = async () => {
    try {
      const mic = await navigator.mediaDevices.getUserMedia({ audio: true });
      const rec = new MediaRecorder(mic);
      const parts: Blob[] = [];
      rec.ondataavailable = (e) => parts.push(e.data);
      rec.onstop = () => {
        for (const track of mic.getTracks()) track.stop();
        setListening(false);
        product<{ text: string; lang: Lang }>(`/hear?lang=${first}`, token, new Blob(parts, { type: rec.mimeType })).then((h) => send(h.text, h.lang), fail);
      };
      rec.start();
      setListening(true);
      const stop = () => rec.state === "recording" && rec.stop();
      stopListening.current = stop;
      setTimeout(stop, 10_000); // This recording, not the next one
    } catch {
      tell(["माइक नहीं खुला। बटन दबाकर बताइए।", "The microphone did not open. Please use the buttons."]);
    }
  };
  const stopListening = useRef<() => void>(() => {});

  if (hazard) {
    const sent: Words =
      pressed && stream.gone
        ? ["संदेश नहीं जा सकता। कंट्रोल रूम को फ़ोन कीजिए।", "The message cannot be sent. Please phone the control room."]
        : danger === "failed"
        ? ["संदेश अभी नहीं गया। फिर भेज रहे हैं।", "The message has not gone out yet. Trying again."]
        : !known
          ? ["कंट्रोल रूम को बता रहे हैं।", "Telling the control room."]
          : ["कंट्रोल रूम को बता दिया है। वही इसे हटा सकता है।", "The control room knows. Only they can lift this."];
    return (
      <section className="phone danger" ref={root} tabIndex={-1} role="alert">
        <p className="danger-hi" lang="hi">ख़तरा</p>
        <DangerSkull />
        <p className="danger-en" lang="en">DANGER</p>
        <p className="say" lang={langs[0]}>{both(STOP)[0]}</p>
        <p className="say2" lang={langs[1]}>{both(STOP)[1]}</p>
        <p lang={langs[0]}>{both(sent)[0]}</p>
        <p className="small" lang={langs[1]}>{both(sent)[1]}</p>
      </section>
    );
  }
  // A dead link: what stands here is old, and no button would reach anybody.
  if (!station || stream.gone)
    return (
      <section className="phone">
        <p className="phone-wait"><Two first={first} w={stream.gone ? [stream.gone.hi, stream.gone.en] : ["स्टेशन से जुड़ रहे हैं।", "Connecting to the station."]} /></p>
      </section>
    );

  const waiting = step && answered === step.id;
  const now = needle(station.line, c);
  const busy = c && ["working", "verifying"].includes(c.state);
  const view = step && !waiting ? { big: [step.say_hi, step.say_en] as Words, more: undefined } : situation(c, station.line);
  const measured = busy ? c.trace.findLast((x) => x.kind === "measured") : undefined;
  const heard: Words | null = step?.heard && !waiting && !step.say_hi.includes(step.heard) ? [`हमने सुना: “${step.heard}”`, `We heard: “${step.heard}”`] : null;
  const saw = heard || (reply?.on === moment && reply.w) || (measured && step && !waiting ? [measured.text_hi, measured.text_en] : null);
  // He taps the socket itself. "I cannot" has its own button below, always.
  const numbers = step?.action === "WHERE" ? Array.from({ length: station.line.sockets }, (_, i) => String(i + 1)) : [];
  const taps = [...numbers.map((n) => ({ id: n, hi: n, en: n })), ...(step?.tap.filter((x) => x.id !== "cannot") ?? [])];
  const reported = !unheard(station.line);
  const claim = !!busy && (said === c.id || claimed(c));
  return (
    <section className="phone" lang={first} ref={root} tabIndex={-1} aria-label={both([`पार्टनर का फ़ोन, ${station.name}`, `Partner's phone, ${station.name}`])[0]}>
      <header className="phone-top">
        <LangScope lang={first}>
          <Meter {...now} label={both(["बैटरियों से मापा हुआ करंट", "Current measured by the batteries"])[0]} />
        </LangScope>
        {claim ? (
          <Claim side="left"><span lang="en">“It is fine”</span></Claim>
        ) : (
          <dl className="phone-line">
            <div><dt lang={langs[0]}>{both(["चालू सॉकेट", "Working sockets"])[0]}</dt><dd>{reported ? station.line.working : "–"}<small>/{station.line.sockets}</small></dd></div>
            <div><dt lang={langs[0]}>{both(["तैयार जोड़ी", "Pairs ready"])[0]}</dt><dd>{reported ? Math.floor(station.line.full / 2) : "–"}</dd></div>
          </dl>
        )}
      </header>
      {stream.lost && (
        <p className="lost small" role="status">
          <span lang={langs[0]}>{both([`कनेक्शन टूटा। ${clock(stream.at)} की स्थिति।`, `Connection lost. State from ${clock(stream.at)}.`])[0]}</span>
        </p>
      )}
      <div className="phone-body">
        <div className="phone-saw" aria-live="polite">{saw && <><strong lang={langs[0]}>{both(saw)[0]}</strong> {!heard && <span className="second small" lang={langs[1]}>{both(saw)[1]}</span>}</>}</div>
        <div className="phone-picture">
          {step && !waiting ? <StepPicture step={step} /> : <RackPicture sockets={station.line.sockets} missing={busy ? c.affected : []} />}
          {step && !waiting && (
            <button className="speaker" onClick={() => void speak(step.clips, first)} aria-label={both(["फिर से सुनिए", "Hear it again"])[0]}>
              <svg viewBox="0 0 40 40" aria-hidden="true"><path d="M6 15h7l10-8v26l-10-8H6Z" fill="var(--ink)" /><path d="M28 14c3 4 3 8 0 12M32 9c6 7 6 15 0 22" fill="none" stroke="var(--ink)" strokeWidth="2.5" strokeLinecap="round" /></svg>
            </button>
          )}
          <button className="swap" onClick={() => setFirst(first === "hi" ? "en" : "hi")} lang={langs[1]}>
            {first === "hi" ? "English" : "हिन्दी"}
          </button>
        </div>
        <div className="phone-say">
          {/* Read out when the step or the state changes. Without a case it holds a number that changes all the time. */}
          <p className="say" lang={langs[0]} aria-live={c ? "assertive" : "off"}>{both(view.big)[0]}</p>
          <p className="say2" lang={langs[1]}>{both(view.big)[1]}</p>
          {view.more && <p className="phone-more"><Two first={first} w={view.more} /></p>}
        </div>
        {step && !waiting && (
          <div className={step.action === "WHERE" ? "answers rack" : "answers"}>
            {taps.map((x) => (
              <button key={x.id} className="rocker main" onClick={() => answer(step, x.id)}>
                <span lang={langs[0]}>{both([x.hi, x.en])[0]}</span>
                {x.hi !== x.en && <span className="small" lang={langs[1]}>{both([x.hi, x.en])[1]}</span>}
              </button>
            ))}
          </div>
        )}
        {(!c || c.state === "watching") && (
          <div className="answers">
            <button className="rocker" onClick={report}>
              <Two first={first} w={["कुछ गड़बड़ है", "Something is wrong"]} />
            </button>
          </div>
        )}
      </div>
      <footer className="phone-always">
        <button className="rocker" onClick={() => always("fixed")}><Two first={first} w={["ठीक है", "It is fine"]} /></button>
        <button className="rocker" onClick={() => always("cannot")}><Two first={first} w={["नहीं होगा", "I cannot"]} /></button>
        <button className="rocker is-danger" onClick={() => setDanger("sending")}><Two first={first} w={["ख़तरा", "Danger"]} /></button>
        {hears && (
          <button className="rocker mic" aria-pressed={listening} onClick={() => (listening ? stopListening.current() : void listen())}>
            <Two first={first} w={listening ? ["सुन रहे हैं। रोकिए", "Listening. Stop"] : ["बोलकर बताइए", "Say it"]} />
          </button>
        )}
      </footer>
    </section>
  );
}

/** Page: #/partner/ROOM/STATION/TOKEN */
export function PartnerPage({ args: [code, station, token] }: { args: string[] }) {
  const access = useAccess("partner", code, token);
  const id = station ?? "S01"; // Without a link it is the first shop of this tab's own city
  const stream = useStream<Live>(liveUrl(access.code, id), access.token);
  return (
    <main className="phone-page">
      <h1 className="sr">Theek</h1>
      {access.error && <p className="phone-wait"><Two first="hi" w={[access.error.hi, access.error.en]} /></p>}
      {/* A table room has no power line, and its sockets are real devices. */}
      {stream.data?.stations[0]?.feeder && <p className="phone-note small"><Two first="hi" w={["नकली स्टेशन", "Simulated station"]} /></p>}
      {access.code && access.token && <Phone code={access.code} token={access.token} station={id} stream={stream} />}
    </main>
  );
}
