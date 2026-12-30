import { createContext, type ReactNode, use, useEffect, useState } from "react";

export type Lang = "en" | "hi";
export type T = <X>(en: X, hi: X) => X;

const Ctx = createContext<{ lang: Lang; t: T; swap: () => void }>({ lang: "en", t: (en) => en, swap: () => {} });
export const useLang = () => use(Ctx);

export function LangProvider({ children }: { children: ReactNode }) {
  const [lang, set] = useState<Lang>(() => (localStorage.getItem("theek-lang") === "hi" ? "hi" : "en"));
  useEffect(() => {
    document.documentElement.lang = lang;
    localStorage.setItem("theek-lang", lang);
  }, [lang]);
  return (
    <Ctx value={{ lang, t: (en, hi) => (lang === "hi" ? hi : en), swap: () => set(lang === "hi" ? "en" : "hi") }}>
      {children}
    </Ctx>
  );
}

/** A part of the page with its own first language, such as the partner's phone. */
export const LangScope = ({ lang, children }: { lang: Lang; children: ReactNode }) => (
  <Ctx value={{ lang, t: (en, hi) => (lang === "hi" ? hi : en), swap: () => {} }}>{children}</Ctx>
);

export function LangButton() {
  const { lang, swap } = useLang();
  return (
    <button className="rocker" lang={lang === "hi" ? "en" : "hi"} onClick={swap}>
      {lang === "hi" ? "English" : "हिन्दी"}
    </button>
  );
}

const CAUSES: Record<string, [string, string]> = {
  GRID_CUT: ["Power cut in the area", "इलाके में बिजली नहीं"],
  LOW_VOLTAGE: ["Voltage too low", "वोल्टेज कम"],
  MAIN_TRIP: ["Main breaker down", "मेन ब्रेकर गिरा"],
  ROW_TRIP: ["Breaker down, row #", "ब्रेकर गिरा, लाइन #"],
  PLUG_LOOSE: ["Loose plug, socket #", "ढीला प्लग, सॉकेट #"],
  CHARGER_STUCK: ["Charger stuck, socket #", "चार्जर अटका, सॉकेट #"],
  CHARGER_HOT: ["Charger too hot, socket #", "चार्जर गरम, सॉकेट #"],
  CHARGER_DEAD: ["Dead charger, socket #", "चार्जर ख़राब, सॉकेट #"],
  BATTERY_LOCKED: ["Battery # has locked itself", "बैटरी # लॉक है"],
  SILENT: ["Only the radio is silent", "सिर्फ़ रेडियो बंद"],
  UNKNOWN: ["Something Theek does not know", "कुछ जो Theek नहीं जानता"],
  NONE: ["No fault", "कोई ख़राबी नहीं"],
};
const ACTIONS: Record<string, [string, string]> = {
  SMELL_HEAT: ["Ask about smoke and heat", "धुएँ और गर्मी का पूछना"],
  LOOK_LIGHTS: ["Look at the room lights", "कमरे की लाइट देखना"],
  LOOK_BREAKER: ["Look at lever #", "लीवर # देखना"],
  LOOK_LAMP: ["Look at charger lamp #", "चार्जर # की बत्ती देखना"],
  WHERE: ["Ask where battery # is", "बैटरी # कहाँ है, पूछना"],
  REPLUG: ["Press in plug #", "प्लग # दबाना"],
  POWER_CYCLE: ["Restart charger #", "चार्जर # बंद-चालू करना"],
  COOL: ["Let charger # cool", "चार्जर # ठंडा होने देना"],
  MOVE: ["Move battery # to socket #", "बैटरी # को सॉकेट # में लगाना"],
  RESET: ["Push lever # up, once", "लीवर # एक बार उठाना"],
  SET_ASIDE: ["Take out battery #", "बैटरी # अलग रखना"],
  NEIGHBOURS: ["Compare the neighbours", "पड़ोसी स्टेशन देखना"],
  WAIT_POWER: ["Wait for the power", "बिजली का इंतज़ार"],
  DISPATCH: ["Send a technician", "तकनीशियन भेजना"],
  CANCEL_DISPATCH: ["Call the technician off", "तकनीशियन को रोकना"],
  VERIFY: ["Measure again", "फिर से मापना"],
  HUMAN: ["Hand to the control room", "कंट्रोल रूम को देना"],
};
/** What is printed large on a battery, and what people say: its last two digits. */
export const short = (battery: string) => battery.replace(/^B-0*/, "").slice(-2).padStart(2, "0");
export const some = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;
const fill = (names: Record<string, [string, string]>, text: string, t: T) => {
  const [head = "", ...args] = text.split(":");
  const pair = names[head];
  if (!pair) return text;
  if (args.length === 0) return t(...pair).split(",")[0]!.replace(" #", "");
  return args.reduce((s, a) => s.replace("#", a === "main" ? t("main", "मेन") : a.startsWith("B-") ? short(a) : a), t(...pair));
};
export const causeName = (cause: string, t: T) => cause.split("+").map((c) => fill(CAUSES, c, t)).join(" + ");
export const actionName = (action: string, t: T) => fill(ACTIONS, action, t);
export const clock = (iso: string | Date | null) =>
  iso ? new Date(iso).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: false }) : "";
