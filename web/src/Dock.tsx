import { useEffect, useState } from "react";
import type { BatteryReport, Live } from "./contract";
import { Plug, SocketPlate } from "./drawings";
import { StreamLine } from "./Control";
import { clock, LangButton, useLang } from "./lang";
import { ingest, liveUrl, type Refused, useRoom, useStream } from "./live";
import { openCase } from "./Phone";
import { Links, pageLink } from "./Stage";

interface BatteryManager extends EventTarget {
  charging: boolean;
  level: number;
  dischargingTime: number;
}
type Reader = Navigator & { getBattery?: () => Promise<BatteryManager>; brave?: unknown };

/** Why this browser cannot be a socket, or null when it can. */
function obstacle(): "http" | "brave" | "browser" | null {
  const n = navigator as Reader;
  if (!window.isSecureContext) return "http";
  if (n.brave) return "brave";
  return n.getBattery ? null : "browser";
}

function useBattery() {
  const [b, set] = useState<{ mains: boolean; level: number } | null>(null);
  useEffect(() => {
    if (obstacle()) return;
    let battery: BatteryManager | undefined;
    const read = () => battery && set({ mains: battery.charging, level: battery.level });
    void (navigator as Reader).getBattery!().then((x) => {
      battery = x;
      read();
      x.addEventListener("chargingchange", read);
      x.addEventListener("levelchange", read);
    });
    return () => {
      battery?.removeEventListener("chargingchange", read);
      battery?.removeEventListener("levelchange", read);
    };
  }, []);
  return b;
}

function Copy({ text }: { text: string }) {
  const { t } = useLang();
  const [done, setDone] = useState(false);
  // Over plain http there is no clipboard for a page. One press on the command selects all of it.
  if (!navigator.clipboard) return null;
  return <button className="rocker" onClick={() => void navigator.clipboard.writeText(text).then(() => setDone(true))}>{done ? t("Copied", "कॉपी हो गया") : t("Copy", "कॉपी कीजिए")}</button>;
}

/** Page: #/dock or #/dock/ROOM/TOKEN for a second device in the same room */
export function DockPage({ args: [code, token] }: { args: string[] }) {
  const { t } = useLang();
  const own = useRoom("table", !token);
  const room = code && token ? { code, dock: token } : own.room && { code: own.room.code, dock: own.room.tokens.dock };
  const stream = useStream<Live>(liveUrl(room?.code), room?.dock);
  const battery = useBattery();
  const [socket, setSocket] = useState<number | null>(null);
  const [error, setError] = useState<Refused | null>(null);
  const why = obstacle();
  const station = stream.data?.stations[0];
  const c = station ? openCase(stream.data, station.id) : null;

  const [dock, id] = [room?.dock, station?.id];
  const { mains, level } = battery ?? {};
  useEffect(() => {
    if (!dock || !id || socket === null || mains === undefined || level === undefined) return;
    const send = () => {
      const report: BatteryReport = { battery: `B-${String(socket).padStart(4, "0")}`, station: id, ts: new Date().toISOString(), current_a: null, voltage_v: null, soc: level, temp_c: null, source: "browser", mains };
      ingest(dock, { reports: [report], drivers: [] }).then(() => setError(null), setError);
    };
    send();
    const every = setInterval(send, 1000);
    return () => clearInterval(every);
  }, [dock, id, socket, mains, level]);
  useEffect(() => {
    // A phone that goes to sleep stops reporting. The browser drops the lock with every look at another tab.
    if (socket === null) return;
    const hold = () => document.visibilityState === "visible" && void navigator.wakeLock?.request("screen").catch(() => {});
    hold();
    document.addEventListener("visibilitychange", hold);
    return () => document.removeEventListener("visibilitychange", hold);
  }, [socket]);

  const on = !!mains && socket !== null;
  const news = stream.gone ? null : error ? (
    <p role="alert">{t(error.en, error.hi)}</p>
  ) : !c ? (
    <h2>{t("Now pull the plug. Press nothing.", "अब प्लग निकालिए। कुछ मत दबाइए।")}</h2>
  ) : c.state === "watching" || c.state === "closed" ? (
    <h2>{t("Power measured. The case closed by itself.", "बिजली मापी गई। केस अपने आप बंद हुआ।")}</h2>
  ) : (
    <>
      <h2>{t(`A case opened at ${clock(c.opened)}. Nobody reported it.`, `${clock(c.opened)} पर केस खुला। किसी ने बताया नहीं।`)}</h2>
      {c.step && <p>{t("Theek asks the partner", "Theek पार्टनर से कहता है")}: <b>{t(c.step.say_en, c.step.say_hi)}</b></p>}
    </>
  );
  // The reader program takes the station, the battery and the key from this link. The battery's number is the socket.
  const command = dock && id && `python3 tools/laptop_dock.py '${window.location.origin}${window.location.pathname}#/dock?station=${id}&battery=B-0001&token=${dock}'`;
  return (
    <div className={on ? "dock on" : "dock"}>
      <header className="top">
        <a className="home" href="#/">Theek</a>
        <span className="rest"><LangButton /></span>
      </header>
      <StreamLine stream={stream} own={token ? undefined : own} />
      <main>
        {why ? (
          <section className="dock-ask">
            <h1 className="wide">{t("This browser cannot be a socket", "यह ब्राउज़र सॉकेट नहीं बन सकता")}</h1>
            <p>
              {why === "http"
                ? t("Over plain http, a browser on another device does not tell any page about its battery.", "सादे http पर दूसरे फ़ोन या लैपटॉप का ब्राउज़र बैटरी की जानकारी नहीं देता।")
                : why === "brave"
                  ? t("Brave hides the real battery from every page.", "Brave असली बैटरी की जानकारी हर पेज से छिपाता है।")
                  : t("Firefox and Safari do not tell a page about the battery.", "Firefox और Safari बैटरी की जानकारी नहीं देते।")}
            </p>
            <h2>{t("Two ways that work", "दो तरीके जो चलते हैं")}</h2>
            <ul className="ways">
              <li>{t("Open this page in Chrome or Edge, on a laptop or an Android phone, over https or on this computer itself.", "यह पेज Chrome या Edge में खोलिए, लैपटॉप या Android फ़ोन पर, https से या इसी कंप्यूटर पर।")}</li>
              <li>
                {t("On a Mac or a Linux laptop, run this in the project folder. It reads the battery without a browser and is socket 1.", "Mac या Linux लैपटॉप पर प्रोजेक्ट फ़ोल्डर में यह चलाइए। यह बिना ब्राउज़र के बैटरी पढ़ता है और सॉकेट 1 बनता है।")}
                {command && <code className="command">{command}</code>}
                {command && <Copy text={command} />}
              </li>
            </ul>
            {stream.data?.clock && <div className="dock-case">{news}</div>}
          </section>
        ) : socket === null ? (
          <section className="dock-ask">
            <h1 className="wide">{t("Which socket is this device?", "यह कौन सा सॉकेट है?")}</h1>
            <p>{t("Put the device on its charger, then press a number. It reports two things: whether power arrives, and its charge.", "चार्जर लगाइए, फिर एक नंबर दबाइए। यह दो बातें बताता है: बिजली आ रही है या नहीं, और कितना चार्ज है।")}</p>
            <div className="numbers">
              {[1, 2, 3, 4].map((n) => <button key={n} className="rocker" disabled={!station} onClick={() => setSocket(n)}>{n}</button>)}
            </div>
            {battery?.mains && battery.level === 1 && <p className="note">{t("This device says: full, and on power. A computer without a battery says the same. Pull the plug to find out.", "यह कहता है: पूरा चार्ज, बिजली पर। बिना बैटरी वाला कंप्यूटर भी यही कहता है। प्लग निकालकर देखिए।")}</p>}
          </section>
        ) : (
          <section className="dock-live" aria-live="polite">
            <svg viewBox="0 0 66 74" aria-hidden="true"><SocketPlate edge="var(--edge)" /><Plug seat={on ? "in" : "out"} /></svg>
            <div>
              <h1 className="wide">{on ? t("Power", "बिजली है") : t("No power", "बिजली नहीं")}</h1>
              <p className="dock-level">{Math.round((level ?? 0) * 100)}%</p>
              <p>{t(`Socket ${socket}. Measured, not simulated: Theek reads this device once a second.`, `सॉकेट ${socket}। यह मापा हुआ है, नकली नहीं: Theek इसे हर सेकंड पढ़ता है।`)}</p>
            </div>
            <div className="dock-case">
              {news}
            </div>
            {own.room && !token && (
              <details>
                <summary>{t("Add a phone or another laptop", "एक फ़ोन या दूसरा लैपटॉप जोड़िए")}</summary>
                <Links
                  links={[
                    [t("The partner's phone", "पार्टनर का फ़ोन"), pageLink("partner", own.room.code, own.room.layout.stations[0]!.id, own.room.tokens.partner)],
                    [t("Another socket", "एक और सॉकेट"), pageLink("dock", own.room.code, own.room.tokens.dock)],
                  ]}
                />
              </details>
            )}
          </section>
        )}
      </main>
    </div>
  );
}
