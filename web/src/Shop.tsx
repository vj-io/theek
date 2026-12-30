import { type CSSProperties, type KeyboardEvent, type PointerEvent, type ReactNode, useEffect, useRef, useState } from "react";
import type { Hand, TrueBattery, TrueSocket, TrueStation } from "./contract";
import { Battery, Breaker, Charger, Plug, phaseOf, SocketPlate, Tube } from "./drawings";
import { causeName, useLang } from "./lang";
import { Refused, world } from "./live";

type Place = number | "shelf" | "aside";
const short = (b: string) => b.replace(/^B-0*/, "").slice(-2).padStart(2, "0");
const placeOf = (el: Element | null | undefined): Place | null => {
  const d = el?.closest<HTMLElement>("[data-drop]")?.dataset.drop;
  return d === undefined ? null : d === "shelf" || d === "aside" ? d : Number(d);
};

function Wire({ x, y, to, down, row, live, flow }: { x: number; y: number; to?: number; down?: boolean; row: number; live: boolean; flow?: boolean }) {
  const style = { "--x": x, "--y": y, "--phase": phaseOf(row), ...(to === undefined ? {} : { "--to": to }) } as CSSProperties;
  return <i className={`wire${down ? " down" : ""}${to === undefined ? " long" : ""}${live ? " live" : ""}${flow ? " flow" : ""}`} style={style} />;
}

/** The judge's hands in the world. It shows the truth, so nothing in here may reach the rest of the page. */
export function Shop({ room, rows, truth, onAct, children }: { room: string; rows: number[][]; truth: TrueStation; onAct: () => void; children: ReactNode }) {
  const { t } = useLang();
  const [held, setHeld] = useState<string | null>(null);
  const [over, setOver] = useState<Place | null>(null);
  const [note, setNote] = useState<{ text: string; at: string; n: number } | null>(null);
  const drag = useRef<{ x: number; y: number; moved: boolean } | null>(null);
  const focus = useRef<string | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const last = useRef(truth);
  useEffect(() => {
    last.current = truth;
    if (focus.current && document.activeElement === document.body) {
      root.current?.querySelector<HTMLElement>(`[data-battery="${focus.current}"]`)?.focus();
      focus.current = null;
    }
  }, [truth]);

  const refuse = (at: string, text: string) => setNote((o) => ({ at, text, n: (o?.n ?? 0) + 1 }));
  const hand = (h: Hand, at: string) => {
    setNote(null);
    world(`/rooms/${room}/hands`, { station: truth.id, ...h }).then(
      () => {
        onAct();
        if (h.act === "lever" && h.args.up)
          setTimeout(() => {
            const s = last.current;
            if (h.args.which === "main" ? !s.main_up : !s.rows_up[h.args.which - 1]) refuse(at, t("The lever falls down again.", "लीवर फिर गिर गया।"));
          }, 900);
      },
      (e: Refused) => refuse(at, t(e.en, e.hi)),
    );
  };
  const drop = (battery: string, to: Place | null) => {
    setHeld(null);
    setOver(null);
    const from: Place = truth.sockets.find((s) => s.battery === battery)?.socket ?? (truth.batteries.find((b) => b.battery === battery)?.place === "aside" ? "aside" : "shelf");
    if (to === null || to === from) return;
    focus.current = battery;
    if (to === "aside") return hand({ act: "take_out", args: { battery } }, battery);
    const there = typeof to === "number" ? truth.sockets[to - 1]?.battery : null;
    if (there) return refuse(battery, t(`Socket ${to} already holds battery ${short(there)}. Take that one out first.`, `सॉकेट ${to} में बैटरी ${short(there)} है। पहले उसे निकालिए।`));
    hand({ act: "move_battery", args: { battery, socket: to } }, battery);
  };

  const down = (e: PointerEvent<HTMLElement>) => {
    if (e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId); // At once: a fast hand is over the next battery already
    drag.current = { x: e.clientX, y: e.clientY, moved: false };
  };
  const move = (e: PointerEvent<HTMLElement>, battery: string) => {
    const d = drag.current;
    if (!d) return;
    const [dx, dy] = [e.clientX - d.x, e.clientY - d.y];
    if (!d.moved) {
      if (Math.hypot(dx, dy) < 6) return;
      d.moved = true;
      e.currentTarget.dataset.drag = "";
      setHeld(battery);
      setNote(null);
    }
    e.currentTarget.style.translate = `${dx}px ${dy}px`;
    setOver(placeOf(document.elementFromPoint(e.clientX, e.clientY)));
  };
  const up = (e: PointerEvent<HTMLElement>, battery: string) => {
    const d = drag.current;
    if (!d) return;
    e.currentTarget.style.translate = "";
    delete e.currentTarget.dataset.drag;
    if (d.moved) drop(battery, e.type === "pointercancel" ? null : placeOf(document.elementFromPoint(e.clientX, e.clientY)));
    else drag.current = null;
  };
  const click = (battery: string, at: Place) => {
    if (drag.current?.moved) return void (drag.current = null); // The end of a drag, not a press
    setNote(null);
    if (held && held !== battery && typeof at === "number") return drop(held, at);
    setHeld(held === battery ? null : battery);
  };
  const keys = (e: KeyboardEvent) => {
    if (e.key === "Escape") setHeld(null);
  };

  const knock = (at: string) => (note?.at === at ? ` knock-${note.n % 2}` : "");
  const box = (b: TrueBattery, at: Place) => (
    <button
      key={b.battery}
      data-battery={b.battery}
      className={`battery${held === b.battery ? " held" : ""}${knock(b.battery)}`}
      aria-pressed={held === b.battery}
      aria-label={
        typeof at === "number"
          ? t(`Battery ${short(b.battery)} in socket ${at}, ${Math.round(b.soc * 100)} percent`, `बैटरी ${short(b.battery)}, सॉकेट ${at}, ${Math.round(b.soc * 100)} प्रतिशत`)
          : t(`Battery ${short(b.battery)}, ${at === "shelf" ? "on the shelf" : "out of use"}, ${Math.round(b.soc * 100)} percent`, `बैटरी ${short(b.battery)}, ${at === "shelf" ? "शेल्फ़ पर" : "अलग रखी"}, ${Math.round(b.soc * 100)} प्रतिशत`)
      }
      onPointerDown={down}
      onPointerMove={(e) => move(e, b.battery)}
      onPointerUp={(e) => up(e, b.battery)}
      onPointerCancel={(e) => up(e, b.battery)}
      onClick={() => click(b.battery, at)}
    >
      <svg viewBox={typeof at === "number" ? "0 0 118 50" : "0 0 50 50"} aria-hidden="true">
        <Battery code={short(b.battery)} soc={b.soc} w={typeof at === "number" ? 118 : 50} size={typeof at === "number" ? 24 : 21} />
      </svg>
    </button>
  );

  const fed = truth.light && truth.main_up;
  const cell = (s: TrueSocket, row: number, i: number, all: TrueSocket[]) => {
    const live = fed && !!truth.rows_up[row];
    const flowing = s.current_a > 0;
    const b = truth.batteries.find((x) => x.battery === s.battery);
    const seat = { in: t("in", "लगा है"), loose: t("half out", "आधा निकला"), out: t("out", "निकला") }[s.plug];
    return (
      <div className="cell" key={s.socket}>
        <Wire x={0} y={12} row={row} live={live} flow={live && all.slice(i).some((x) => x.current_a > 0)} />
        <Wire x={17} y={12} to={14} down row={row} live={live} />
        <svg className="cell-art" viewBox="0 0 132 142" aria-hidden="true">
          <path className="cable" d="M24 64V76q0 7 7 7H93q7 0 7-7V70M112 74V94" />
          {flowing && <path className="cable-flow" d="M24 64V76q0 7 7 7H93q7 0 7-7V70M112 74V94" />}
          <g transform="translate(4 24)"><SocketPlate on={s.switch_on} /></g>
          <text x="101" y="45" textAnchor="middle" fontSize="25" fontWeight="800" fill="var(--ink)">{s.socket}</text>
          <g transform="translate(78 51)"><Charger lamp={s.lamp} covered={s.covered} /></g>
          {!b && <rect x="7.5" y="98" width="115" height="38" rx="3" fill="none" stroke="var(--edge)" strokeWidth="1.5" strokeDasharray="5 4" />}
        </svg>
        <button
          className={`hit plug${knock(`plug${s.socket}`)}`}
          aria-label={t(`Plug ${s.socket}: ${seat}`, `प्लग ${s.socket}: ${seat}`)}
          title={s.plug === "in" ? t("Pull it out", "निकालिए") : t("Push it in", "लगाइए")}
          onClick={() => hand({ act: s.plug === "in" ? "unplug" : "plug", args: { socket: s.socket } }, `plug${s.socket}`)}
        >
          <svg viewBox="0 0 44 62" aria-hidden="true"><Plug seat={s.plug} /></svg>
        </button>
        <button
          className={`hit switch${knock(`switch${s.socket}`)}`}
          role="switch"
          aria-checked={s.switch_on}
          aria-label={t(`Charger switch ${s.socket}`, `चार्जर स्विच ${s.socket}`)}
          onClick={() => hand({ act: "charger_switch", args: { socket: s.socket, on: !s.switch_on } }, `switch${s.socket}`)}
        />
        {s.covered && (
          <button className="hit cover" aria-label={t(`Take the cloth off charger ${s.socket}`, `चार्जर ${s.socket} से कपड़ा हटाइए`)} title={t("Take the cloth off", "कपड़ा हटाइए")} onClick={() => hand({ act: "clear_air", args: { socket: s.socket } }, `cover${s.socket}`)} />
        )}
        <div className={`bay${held && !b ? " open" : ""}${over === s.socket ? " over" : ""}`} data-drop={s.socket}>
          {b ? (
            box(b, s.socket)
          ) : (
            <button
              className="bay-empty"
              aria-label={held ? t(`Put battery ${short(held)} into socket ${s.socket}`, `बैटरी ${short(held)} सॉकेट ${s.socket} में लगाइए`) : t(`Socket ${s.socket}: no battery`, `सॉकेट ${s.socket}: बैटरी नहीं`)}
              onClick={() => (held ? drop(held, s.socket) : refuse(`bay${s.socket}`, t("Pick up a battery first, then press here.", "पहले एक बैटरी उठाइए, फिर यहाँ दबाइए।")))}
            />
          )}
        </div>
      </div>
    );
  };
  const lever = (which: "main" | 1 | 2 | 3, isUp: boolean, name: string) => (
    <button className={`hit lever-hit${knock(`lever${which}`)}`} role="switch" aria-checked={isUp} aria-label={name} onClick={() => hand({ act: "lever", args: { which, up: !isUp } }, `lever${which}`)}>
      <svg viewBox="0 0 40 62" aria-hidden="true"><Breaker up={isUp} colour={which === "main" ? undefined : phaseOf(which - 1)} /></svg>
    </button>
  );
  const hidden = truth.faults.map((f) => causeName(f.id, t)).join(", ");
  const place = (p: "shelf" | "aside", name: string) => (
    <div className={`place ${p}${held ? " open" : ""}${over === p ? " over" : ""}`} data-drop={p}>
      {held ? <button className="put" aria-label={t(`${name}: put the battery here`, `${name}: बैटरी यहाँ रखिए`)} onClick={() => drop(held, p)}>{name}</button> : <span className="place-name">{name}</span>}
      {p === "shelf" && hidden && <span className="hidden">{t("Hidden fault", "छिपी ख़राबी")}: <b>{hidden}</b></span>}
      <div>{truth.batteries.filter((b) => b.place === p).map((b) => box(b, p))}</div>
    </div>
  );
  const colours = [t("red row", "लाल लाइन"), t("yellow row", "पीली लाइन"), t("blue row", "नीली लाइन")];
  return (
    // Escape puts the battery back, wherever the focus is.
    // oxlint-disable-next-line jsx-a11y/no-static-element-interactions
    <div className="shop" ref={root} onKeyDown={keys}>
      <div className="board">
        {rows.map((_, i) => (
          <span key={i}>
            <Wire x={20 - i * 7} y={24 + i * 11} to={14 + i * 7} row={i} live={fed} />
            <Wire x={20 - i * 7} y={24 + i * 11} down row={i} live={fed} />
          </span>
        ))}
        {lever("main", truth.main_up, t("Main lever", "मेन लीवर"))}
      </div>
      <div className="shop-head">
        {children}
        <svg viewBox="0 0 120 30" role="img" aria-label={truth.light ? t("The room light is on", "कमरे की लाइट जल रही है") : t("The room light is off", "कमरे की लाइट बंद है")}><Tube on={truth.light} /></svg>
        <p className={note ? "hand bad" : "hand"} role="status">
          {note
            ? note.text
            : held
              ? t(`Battery ${short(held)} is in your hand. Press a place to put it down.`, `बैटरी ${short(held)} आपके हाथ में है। जहाँ रखनी हो, वहाँ दबाइए।`)
              : t("Only you see this. Drag a battery, press a plug, tilt a lever.", "यह सिर्फ़ आप देखते हैं। बैटरी खींचिए, प्लग दबाइए, लीवर उठाइए।")}
        </p>
      </div>
      {rows.map((sockets, r) => {
        const all = sockets.map((n) => truth.sockets[n - 1]!);
        return (
          <div className="rack-row" key={r}>
            <div className="board">
              {rows.map((_, i) => i >= r && <Wire key={i} x={20 - i * 7} y={0} to={i === r ? 16 : undefined} down row={i} live={fed} />)}
              <Wire x={20 - r * 7} y={12} to={14 + r * 7} row={r} live={fed} />
              {lever((r + 1) as 1 | 2 | 3, !!truth.rows_up[r], t(`Lever ${r + 1}, ${colours[r]}`, `लीवर ${r + 1}, ${colours[r]}`))}
              <Wire x={74} y={12} to={18} row={r} live={fed && !!truth.rows_up[r]} flow={all.some((s) => s.current_a > 0)} />
            </div>
            {all.map((s, i) => cell(s, r, i, all))}
          </div>
        );
      })}
      {place("aside", t("Out of use", "अलग रखी"))}
      {place("shelf", t("Shelf", "शेल्फ़"))}
    </div>
  );
}
