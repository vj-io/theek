import { type MouseEvent, useEffect, useMemo, useRef, useState } from "react";
import type { Driver, Live, Room } from "./contract";
import { PageTop } from "./Control";
import { Rickshaw } from "./drawings";
import { some, type T, useLang } from "./lang";
import { ingest, liveUrl, type Refused, useRoom, useStream, useTell, useWorld } from "./live";
import { unheard } from "./Meter";

const KM = { lat: 110.57, lon: 111.32 };
const W = 940;
const H = 760;

/** True relative places: kilometres on a flat plane around the middle of the city. */
function projection(stations: { lat: number; lon: number }[]) {
  const lat = stations.map((s) => s.lat);
  const lon = stations.map((s) => s.lon);
  const [north, west] = [Math.max(...lat), Math.min(...lon)];
  const squeeze = Math.cos((north * Math.PI) / 180) * KM.lon;
  const wide = Math.max((Math.max(...lon) - west) * squeeze, 1);
  const high = Math.max((north - Math.min(...lat)) * KM.lat, 1);
  const s = Math.min((W - 160) / wide, (H - 130) / high);
  const left = (W - wide * s) / 2;
  return {
    s,
    x: (l: number) => left + (l - west) * squeeze * s,
    y: (l: number) => 50 + (north - l) * KM.lat * s,
    back: (x: number, y: number) => ({ lon: west + (x - left) / s / squeeze, lat: north - (y - 50) / s / KM.lat }),
  };
}
const verdict = (d: Driver, name: (id: string) => string, t: T) => {
  const k = d.decision;
  if (!k) return t("No message yet", "अभी कोई संदेश नहीं");
  if (k.kind === "redirect") return t(`Go to ${name(k.station)}`, `${name(k.station)} जाइए`);
  return k.kind === "hold" ? t("Come, a pair is held", "आइए, जोड़ी रखी है") : t("Come", "आइए");
};

/** A driver whom the judge put on the map. This page reports the place and the range to the service, as a driver's phone would. */
interface Mine {
  driver: string;
  lat: number;
  lon: number;
  range_km: number;
}
const far = (a: { lat: number; lon: number }, b: { lat: number; lon: number }) => Math.hypot((a.lat - b.lat) * KM.lat, (a.lon - b.lon) * KM.lon * Math.cos((a.lat * Math.PI) / 180));
const NEED = { redirect: 0, hold: 1, keep: 2 };

const title = (t: T) => t("Drivers. Simulated city, invented people", "ड्राइवर। नकली शहर, बनाए हुए लोग");

/** Page: #/map */
export function MapPage() {
  const { t } = useLang();
  const own = useRoom("city");
  return own.room ? <City key={own.room.code} room={own.room} own={own} /> : <PageTop title={title(t)} own={own} />;
}

function City({ room, own }: { room: Room; own: ReturnType<typeof useRoom> }) {
  const { t } = useLang();
  const stream = useStream<Live>(liveUrl(room.code), room.tokens.control);
  const base = useWorld();
  const [picked, pick] = useState<string | null>(null);
  // They stay on the road when the page is loaded again.
  const saved = `theek-drivers-${room.code}`;
  const [mine, setMine] = useState<Mine[]>(() => JSON.parse(sessionStorage.getItem(saved) ?? "[]"));
  useEffect(() => sessionStorage.setItem(saved, JSON.stringify(mine)), [saved, mine]);
  const [placing, setPlacing] = useState(false);
  const [near, setNear] = useState("");
  const [refused, setRefused] = useState<Refused | null>(null);
  const state = stream.data;
  const layout = room.layout.stations;
  const p = useMemo(() => projection(layout), [layout]);

  useTell(room.code, !!base, useMemo(() => state?.drivers.filter((x) => !x.id.startsWith("D-9")), [state?.drivers]));

  // Every second, and at once when the hand rests.
  const clock = useRef("");
  useEffect(() => void (clock.current = state?.clock ?? ""), [state?.clock]);
  useEffect(() => {
    if (!mine.length) return;
    const report = () => {
      const drivers = mine.map((x) => {
        const to = layout.toSorted((a, b) => far(x, a) - far(x, b))[0]!;
        return { ...x, ts: clock.current, heading: to.id, eta_min: Math.round((far(x, to) / 18) * 60), needs: 2 };
      });
      ingest(room.tokens.ingest, { reports: [], drivers }).then(() => setRefused(null), setRefused);
    };
    const soon = setTimeout(report, 200);
    const again = setInterval(report, 1000);
    return () => (clearTimeout(soon), clearInterval(again));
  }, [mine, room, layout]);
  const put = (at: { lat: number; lon: number }) => {
    // The next free number. Another page may have put somebody into this city too.
    const taken = [...mine.map((x) => x.driver), ...(state?.drivers ?? []).map((x) => x.id)].filter((x) => x.startsWith("D-9"));
    const driver = `D-${Math.max(900, ...taken.map((x) => Number(x.slice(2)))) + 1}`;
    setMine([...mine, { driver, ...at, range_km: 6 }]);
    pick(driver);
  };

  const name = (id: string) => state?.stations.find((s) => s.id === id)?.name ?? id;
  // Those with a message first
  const all = (state?.drivers ?? []).toSorted((a, b) => NEED[a.decision?.kind ?? "keep"] - NEED[b.decision?.kind ?? "keep"] || a.id.localeCompare(b.id));
  const d = all.find((x) => x.id === picked) ?? all[0];
  const his = mine.find((x) => x.driver === d?.id);
  const km = his?.range_km ?? d?.range_km;
  const place = (e: MouseEvent<SVGSVGElement>) => {
    if (!placing) return;
    const at = new DOMPoint(e.clientX, e.clientY).matrixTransform(e.currentTarget.getScreenCTM()!.inverse());
    setPlacing(false);
    put(p.back(at.x, at.y));
  };
  const feeders = state ? Object.entries(Object.groupBy(state.stations.filter((s) => s.feeder), (s) => s.feeder!)) : [];
  const rows: [string, "arrived_ok" | "wasted" | "stranded"][] = [
    [t("Arrived and got a pair", "पहुँचे और जोड़ी मिली"), "arrived_ok"],
    [t("Came for nothing", "बेकार आए"), "wasted"],
    [t("Stranded on the road", "रास्ते में रुके"), "stranded"],
  ];
  return (
    <>
      <PageTop title={title(t)} stream={stream} own={own} />
      <main className="map">
        {state && (
          <>
            {/* The list beside the map does the same by keyboard. */}
            {/* oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex */}
            <div className="map-box" tabIndex={0} role="region" aria-label={t("Map", "नक्शा")}>
              {/* oxlint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-noninteractive-element-interactions */}
              <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={t("Stations at their true relative places, and the drivers", "स्टेशन अपनी सही दूरी पर, और ड्राइवर")} className={placing ? "placing" : undefined} onClick={place}>
                {d && km !== undefined && <circle cx={p.x(d.lon)} cy={p.y(d.lat)} r={km * p.s} fill="var(--face)" fillOpacity="0.55" stroke="var(--ink)" strokeWidth="2" />}
                {feeders.map(([f, list]) => {
                  const line = list!.toSorted((a, b) => a.lon - b.lon);
                  return (
                    <g key={f}>
                      <polyline points={line.map((s) => `${p.x(s.lon)},${p.y(s.lat)}`).join(" ")} fill="none" stroke="var(--edge)" strokeWidth="2" strokeDasharray={line.every((s) => s.status === "dark") ? "3 7" : undefined} />
                      <text x={(p.x(line[0]!.lon) + p.x(line[1]?.lon ?? line[0]!.lon)) / 2} y={(p.y(line[0]!.lat) + p.y(line[1]?.lat ?? line[0]!.lat)) / 2 - 8} fontSize="15" fill="var(--ink-2)">{t("Line", "लाइन")} {f.replace("F", "")}</text>
                    </g>
                  );
                })}
                {d?.decision && (() => {
                  const to = state.stations.find((s) => s.id === d.decision!.station);
                  return to && <line x1={p.x(d.lon)} y1={p.y(d.lat)} x2={p.x(to.lon)} y2={p.y(to.lat)} stroke="var(--ink)" strokeWidth="3" strokeDasharray="2 8" strokeLinecap="round" />;
                })()}
                {state.stations.map((s) => (
                  <g key={s.id} transform={`translate(${p.x(s.lon)} ${p.y(s.lat)})`}>
                    <rect x="-23" y="-17" width="46" height="34" rx="3" fill="var(--face)" stroke={s.status === "hazard" ? "var(--danger)" : "var(--ink)"} strokeWidth={s.status === "hazard" ? 5 : 2} />
                    {Array.from({ length: s.line.sockets }, (_, i) => (
                      <rect key={i} x={-19 + (i % 4) * 10} y={-13 + Math.floor(i / 4) * 9.5} width="8" height="7" fill={i < s.line.working && s.status !== "dark" ? "var(--ink)" : "none"} stroke="var(--ink)" strokeWidth="0.8" />
                    ))}
                  </g>
                ))}
                {all.toReversed().map((x) => (
                  // oxlint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-static-element-interactions
                  <g key={x.id} transform={`translate(${p.x(x.lon) - 24} ${p.y(x.lat) - 20})`} className="driver" onClick={() => !placing && pick(x.id)}>
                    <rect x="-3" y="-3" width="56" height="42" rx="3" fill={x === d ? "var(--face)" : "transparent"} stroke={x === d ? "var(--ink)" : "none"} strokeWidth="2" />
                    <g transform="scale(.82)"><Rickshaw /></g>
                    {/* One name only: many drivers stand at the same gate. The list has them all. */}
                    {x === d ? <text x="25" y="-8" textAnchor="middle" fontSize="15" fontWeight="600">{x.id}</text> : <title>{x.id}</title>}
                  </g>
                ))}
                {/* The names last, so that nobody drives over them. They go above a station when somebody is below it. */}
                {state.stations.map((s) => {
                  const above = all.some((x) => Math.abs(p.x(x.lon) - p.x(s.lon)) < 90 && Math.abs(p.y(x.lat) - p.y(s.lat) - 45) < 45);
                  return (
                    <g key={s.id} transform={`translate(${p.x(s.lon)} ${p.y(s.lat)})`} className="stop">
                      <text x="0" y={above ? -42 : 35} textAnchor="middle" fontSize="16" fontWeight="600">{s.name}</text>
                      <text x="0" y={above ? -24 : 53} textAnchor="middle" fontSize="15" fill="var(--ink-2)">{unheard(s.line) ? "–" : t(`${s.line.working} of ${s.line.sockets}, ${some(Math.floor(s.line.full / 2), "pair")}`, `${s.line.sockets} में ${s.line.working}, ${Math.floor(s.line.full / 2)} जोड़ी`)}</text>
                    </g>
                  );
                })}
              </svg>
            </div>
            <aside>
              {d && km !== undefined && (
                <div>
                  <h2 aria-live="polite">{d.id}: {verdict(d, name, t)}</h2>
                  <p>{d.decision && t(d.decision.reason_en, d.decision.reason_hi)}</p>
                  <p className="second">{d.heading && t(`Was on the way to ${name(d.heading)}, ${some(Math.round(d.eta_min), "minute")}. Needs ${d.needs}.`, `${name(d.heading)} जा रहे थे, ${Math.round(d.eta_min)} मिनट। ${d.needs} बैटरी चाहिए।`)}</p>
                  {his ? (
                    <label className="range">
                      {t("Range left", "बची रेंज")} <b>{km.toFixed(1)} {t("km", "किमी")}</b>
                      <input type="range" min="0.5" max="12" step="0.5" value={km} onChange={(e) => setMine(mine.map((x) => (x === his ? { ...x, range_km: Number(e.target.value) } : x)))} />
                    </label>
                  ) : (
                    <p>
                      {t("Range left", "बची रेंज")} <b>{km.toFixed(1)} {t("km", "किमी")}</b>
                    </p>
                  )}
                </div>
              )}
              <div className="new-driver">
                <button className="rocker" aria-pressed={placing} onClick={() => setPlacing(!placing)}>{placing ? t("Now press a place on the map", "अब नक्शे पर एक जगह दबाइए") : t("Put a new driver on the map", "नक्शे पर नया ड्राइवर रखिए")}</button>
                <span>
                  <select aria-label={t("Near which station", "किस स्टेशन के पास")} value={near} onChange={(e) => setNear(e.target.value)}>
                    <option value="">{t("or near a station", "या किसी स्टेशन के पास")}</option>
                    {state.stations.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                  </select>
                  <button className="rocker" disabled={!near} onClick={() => { const s = state.stations.find((x) => x.id === near)!; put({ lat: s.lat + 0.006, lon: s.lon + 0.006 }); }}>{t("Put", "रखिए")}</button>
                </span>
                {refused && <p role="alert">{t(refused.en, refused.hi)}</p>}
              </div>
              <h3>{t("Everybody on the road", "रास्ते में सब")}</h3>
              <ul className="drivers">
                {all.map((x) => (
                  <li key={x.id}><button aria-pressed={x === d} onClick={() => pick(x.id)}><b>{x.id}</b> <span>{verdict(x, name, t)}</span></button></li>
                ))}
              </ul>
            </aside>
            <table className="score">
              <caption>{t("Drivers so far", "अब तक के ड्राइवर")}</caption>
              <tbody>
                {rows.map(([label, key]) => <tr key={key}><th scope="row">{label}</th><td>{state.score[key]}</td></tr>)}
              </tbody>
            </table>
          </>
        )}
      </main>
    </>
  );
}
