import { type ReactNode, useEffect, useState } from "react";
import { Battery, Plug, Rickshaw, SocketPlate } from "./drawings";
import { LangButton, useLang } from "./lang";
import { Claim, Meter } from "./Meter";

const Line = ({ art, title, children }: { art: ReactNode; title: string; children: string }) => (
  <li>
    <svg viewBox="0 0 130 64" aria-hidden="true">{art}</svg>
    <h3>{title}</h3>
    <p>{children}</p>
  </li>
);

/** Page: #/ */
export function StartPage() {
  const { t } = useLang();
  // The idea, played once: the current stops, somebody says that all is well, the needle stays. Without motion: its end.
  const [scene, setScene] = useState(() => (matchMedia("(prefers-reduced-motion: reduce)").matches ? 2 : 0));
  useEffect(() => {
    if (scene === 2) return;
    const next = setTimeout(() => setScene(scene + 1), scene === 0 ? 700 : 1200);
    return () => clearTimeout(next);
  }, [scene]);
  return (
    <div className="start">
      <header className="top">
        <a className="home" href="#/">Theek</a>
        <span className="rest"><LangButton /></span>
      </header>
      <main>
        <section className="hero">
          <div>
            <h1 className="wide">{t<ReactNode>(<>“<span lang="hi">ठीक है</span>” is not a measurement.</>, "“ठीक है” कोई माप नहीं है।")}</h1>
            <p>
              {t("A battery swap station went dark. The shopkeeper says “it is fine”.", "बैटरी बदलने का एक स्टेशन बंद हो गया। दुकानदार कहता है, ठीक है।")}
              <br />
              {t("Theek asks the batteries.", "Theek बैटरियों से पूछता है।")}
            </p>
            <div className="doors">
              <a className="rocker main" href="#/stage">{t("Break a station", "एक स्टेशन बिगाड़िए")}</a>
              <a className="rocker" href="#/dock">{t("Make this laptop a socket", "इस लैपटॉप को सॉकेट बनाइए")}</a>
            </div>
            <a href="#/results">{t("How it was measured", "यह कैसे मापा गया")}</a>
          </div>
          <div>
            <Meter value={scene === 0 ? 12 : 0} of={12} label={t("Sockets with current at the dark station", "बंद स्टेशन के कितने सॉकेट में करंट है")} claim={scene === 2 && <Claim />} />
            <p className="second small">{t("A simulated station: 12 sockets, no current.", "नकली स्टेशन: 12 सॉकेट, करंट कहीं नहीं।")}</p>
          </div>
        </section>

        <section className="how">
          <h2>{t("How it works", "यह कैसे काम करता है")}</h2>
          <ol>
            <Line art={<g transform="translate(6 8)"><Battery code="47" soc={0.35} /></g>} title={t("The batteries report the fault", "ख़राबी बैटरियाँ बताती हैं")}>
              {t("A battery that should charge and does not opens the case. Nobody has to call.", "जो बैटरी चार्ज होनी चाहिए और नहीं हो रही, वही केस खोलती है। फ़ोन की ज़रूरत नहीं।")}
            </Line>
            <Line art={<g transform="translate(30 6)"><SocketPlate /><Plug seat="loose" /></g>} title={t("One safe step at a time", "एक बार में एक सुरक्षित काम")}>
              {t("The partner presses a plug or lifts a lever. No covers, no wires.", "पार्टनर प्लग दबाता है या लीवर उठाता है। न ढक्कन खोलना, न तार छूना।")}
            </Line>
            <Line art={<><path d="M20 50a48 48 0 0 1 90 0" fill="none" stroke="var(--ink)" strokeWidth="2" /><path d="M65 60 99 27" stroke="var(--ink)" strokeWidth="2.5" /><circle cx="65" cy="58" r="5" fill="var(--ink)" /></>} title={t("The current answers", "जवाब करंट देता है")}>
              {t("A case closes when current has flowed at every socket that had stopped. No word can close it.", "केस तब बंद होता है जब हर रुके सॉकेट में करंट चला हो। कहने से बंद नहीं होता।")}
            </Line>
            <Line art={<g transform="translate(30 8) scale(1.2)"><Rickshaw /></g>} title={t("Drivers hear it before they arrive", "ड्राइवर को पहले ही पता चलता है")}>
              {t("Come, a pair is held for you, or go to another station.", "आइए, जोड़ी रखी है, या दूसरे स्टेशन जाइए।")}
            </Line>
          </ol>
        </section>

        <section className="honest">
          <div>
            <h2>{t("Simulated", "नकली")}</h2>
            <p>{t("The stations, the drivers, the faults and how often each fault happens. No figure for real stations is public, so ours are assumptions.", "स्टेशन, ड्राइवर, ख़राबियाँ, और कौन सी ख़राबी कितनी बार आती है। असली स्टेशनों के आँकड़े सार्वजनिक नहीं हैं, इसलिए ये हमारे अनुमान हैं।")}</p>
          </div>
          <div>
            <h2>{t("Real", "असली")}</h2>
            <p>{t("The program that notices, asks, measures and closes. And your own laptop or phone on its charger, when you make it a socket.", "वह प्रोग्राम जो देखता, पूछता, मापता और बंद करता है। और चार्जर पर लगा आपका लैपटॉप या फ़ोन, जब आप उसे सॉकेट बनाते हैं।")}</p>
          </div>
        </section>
      </main>
    </div>
  );
}
