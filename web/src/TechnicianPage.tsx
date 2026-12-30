import { useState } from "react";
import type { Live } from "./contract";
import { PageTop, simulated } from "./Control";
import { ProofTable } from "./Knows";
import { causeName, clock, some, useLang } from "./lang";
import { liveUrl, product, type Refused, useAccess, useStream } from "./live";

/** Page: #/technician/ROOM/TOKEN/CASE. One sheet of paper when printed. */
export function TechnicianPage({ args: [code, token, id] }: { args: string[] }) {
  const { t } = useLang();
  const access = useAccess("technician", code, token);
  const stream = useStream<Live>(liveUrl(access.code), access.token);
  const [error, setError] = useState<Refused | null>(null);
  const briefs = stream.data?.cases.filter((c) => c.technician) ?? [];
  const c = briefs.find((x) => x.id === id) ?? briefs.at(-1);
  const k = c?.technician;
  const place = stream.data?.stations.find((s) => s.id === c?.station)?.name;
  const top = c?.belief.toSorted((a, b) => b.p - a.p)[0];
  const known = !!top && top.p > (c.unknown_p ?? 0);
  const send = (event: string) => void product(`/rooms/${access.code}/technician/${c!.id}`, access.token, { event }).then(() => setError(null), setError);
  // Where the visit stands, and what he can still report: the service refuses everything else.
  const visiting = !!c && !!k && !["hazard", "closed"].includes(c.state) && ["sent", "arrived"].includes(k.state);
  const visit = !c || !k ? "" : c.state === "hazard" ? t("Danger. Touch nothing until the control room lifts it.", "ख़तरा। कंट्रोल रूम के कहने तक कुछ मत छुइए।")
    : !visiting && ["watching", "closed"].includes(c.state) ? t("Current is measured again. Nothing is left to do.", "करंट फिर मापा गया। अब कुछ नहीं करना है।")
    : k.state === "sent" ? t(`On the way, about ${some(k.eta_min ?? 0, "minute")}`, `रास्ते में, करीब ${k.eta_min ?? 0} मिनट`)
    : k.state === "arrived" ? t("At the station", "स्टेशन पर")
    : k.state === "done" ? t("Repair reported. Now the current decides.", "मरम्मत बता दी गई। अब करंट बताएगा।")
    : k.state === "cannot" ? t("Not repaired. The control room has the case.", "मरम्मत नहीं हुई। केस कंट्रोल रूम के पास है।")
    : t("Called off. The station recovered first.", "विज़िट रद्द। स्टेशन पहले ही ठीक हो गया।");
  const tried = c?.trace.filter((x) => ["asked", "measured", "heard"].includes(x.kind)) ?? [];
  return (
    <>
      <PageTop title={simulated(t("Technician's brief", "तकनीशियन का पर्चा"), stream.data, t)} stream={stream} own={access} />
      <main className="page brief">
        {stream.data && !c && <p>{t("No visit is planned. A brief appears here when a technician is sent.", "कोई विज़िट तय नहीं है। तकनीशियन भेजे जाने पर पर्चा यहाँ दिखेगा।")}</p>}
        {c && k && (
          <>
            <p className="second">{place}, {t(`case ${c.id}, open since ${clock(c.opened)}`, `केस ${c.id}, ${clock(c.opened)} से खुला`)}</p>
            <p role="status"><strong>{visit}</strong></p>
            <h2 className="wide brief-cause">
              {known ? causeName(top.cause, t) : t("Cause not known", "कारण पता नहीं")}
              {known && <span>{t(`${Math.round(top.p * 100)} percent sure`, `${Math.round(top.p * 100)} प्रतिशत भरोसा`)}</span>}
            </h2>
            <p className="note">{t(k.brief, k.brief_hi)}</p>
            <dl className="part">
              <dt>{t("Bring", "साथ लाइए")}</dt>
              <dd>{k.part}</dd>
            </dl>
            <div className="case-grid">
              <div>
                <h3>{t("Tried already", "पहले हो चुका")}</h3>
                <ol className="trace">
                  {tried.map((x) => <li key={x.n} className={x.kind}><time dateTime={x.ts}>{clock(x.ts)}</time><b>{{ asked: t("Asked", "पूछा"), heard: t("Heard", "सुना"), measured: t("Measured", "मापा") }[x.kind as "asked"]}</b><span>{t(x.text_en, x.text_hi)}</span></li>)}
                </ol>
              </div>
              <div>
                <ProofTable c={c} />
                <h3 className="gap">{t("Safety", "सुरक्षा")}</h3>
                <ul className="ways">
                  <li>{t("Switch the row's breaker off and test that the socket is dead before you open anything.", "कुछ भी खोलने से पहले उस लाइन का ब्रेकर गिराइए और जाँचिए कि सॉकेट में बिजली नहीं है।")}</li>
                  <li>{t("The partner opens no cover and touches no wire.", "पार्टनर न ढक्कन खोले, न तार छुए।")}</li>
                  <li>{t("Smoke, smell, swelling or water: stop, and tell the control room.", "धुआँ, गंध, फूली बैटरी या पानी: रुकिए और कंट्रोल रूम को बताइए।")}</li>
                </ul>
              </div>
            </div>
            <div className="brief-do">
              {visiting && k.state === "sent" && <button className="rocker main" onClick={() => send("arrived")}>{t("I have arrived", "मैं यहाँ हूँ")}</button>}
              {visiting && k.state === "arrived" && <button className="rocker main" onClick={() => send("done")}>{t("Repair done", "मरम्मत हो गई")}</button>}
              {visiting && <button className="rocker" onClick={() => send("cannot")}>{t("I cannot repair it", "मरम्मत नहीं हो सकती")}</button>}
              <button className="rocker" onClick={() => window.print()}>{t("Print", "प्रिंट कीजिए")}</button>
            </div>
            <p className="second">{visiting && k.state === "arrived" && t("“Repair done” starts the measuring. The case closes when current flows.", "“मरम्मत हो गई” से माप शुरू होता है। केस करंट आने पर बंद होता है।")}</p>
            {error && <p role="alert">{t(error.en, error.hi)}</p>}
          </>
        )}
      </main>
    </>
  );
}
