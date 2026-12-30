import { type ReactNode, useState } from "react";
import type { Case, Line } from "./contract";
import { useLang } from "./lang";

export interface Needle {
  value: number;
  of: number;
  sockets: number[] | null; // Those that have a number. null: the whole station
}

/**
 * What the needle shows. While sockets are known to be down: how many of them carry current now. Otherwise, and while
 * nobody knows which sockets are down: the whole station. It reads what batteries reported. No word is an input.
 * `still` is a scale to keep: the same sockets, or the same number of them.
 */
export function needle(line: Line, c?: Case | null, still?: Needle | null): Needle {
  const open = c && c.state !== "closed" && c.state !== "watching" ? c.proof : [];
  const down = open.filter((p) => (still ? still.sockets?.includes(p.socket) : c!.affected.includes(p.socket)));
  if (down.length > 0) return { value: down.filter((p) => p.reports > 0).length, of: down.length, sockets: down.map((p) => p.socket) };
  const of = still?.of ?? Math.min(line.sockets, line.wanting);
  return { value: Math.min(line.drawing, of), of, sockets: null };
}
/** The same for a page on which his word hangs over the needle: until it goes, the scale stays as it was when it came. */
export function useNeedle(line: Line | undefined, c: Case | null, claim: boolean): Needle | undefined {
  const [still, keep] = useState<Needle | null>(null);
  const now = line && needle(line, c, claim ? still : null);
  if (claim && !still && now) keep(now);
  if (!claim && still) keep(null);
  return now;
}

/** No battery has reported from this station yet, so nothing is known: not that all is well, and not that it is down. */
export const unheard = (l: Line) => l.wanting + l.full + l.silent === 0;

const HALF = 52; // degrees from the middle to each end of the scale
const at = (deg: number, r: number) => {
  const a = ((deg - 90) * Math.PI) / 180;
  return [120 + r * Math.cos(a), 150 + r * Math.sin(a)] as const;
};
const line = (deg: number, from: number, to: number) => {
  const [x1, y1] = at(deg, from);
  const [x2, y2] = at(deg, to);
  return { x1, y1, x2, y2 };
};
const arc = (r: number) => {
  const [x1, y1] = at(-HALF, r);
  const [x2, y2] = at(HALF, r);
  return `M${x1} ${y1}A${r} ${r} 0 0 1 ${x2} ${y2}`;
};

/** The panel meter. `claim` is what somebody says; it points at the full end of the scale, where the needle would have to be. */
export function Meter({ value, of, label, claim }: { value: number; of: number; label: string; claim?: ReactNode }) {
  const { t } = useLang();
  const share = of > 0 ? Math.min(1, value / of) : 0;
  const n = of > 0 ? of : 1;
  const step = n > 6 ? 3 : 1;
  const small = n > 6 ? n : n * (n > 2 ? 2 : 10);
  const deg = (s: number) => -HALF + s * 2 * HALF;
  return (
    <div className="meter-wrap">
      {claim}
      <svg
        className="meter"
        viewBox="0 0 240 196"
        role="meter"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={n}
        aria-valuenow={value}
        aria-valuetext={of > 0 ? t(`${value} of ${of}`, `${of} में से ${value}`) : t("No reading", "कोई माप नहीं")}
      >
        <rect x="1.5" y="1.5" width="237" height="193" rx="3" fill="var(--face)" stroke="var(--ink)" strokeWidth="3" />
        <path d={arc(104)} fill="none" stroke="var(--ink)" strokeWidth="1.5" />
        <path className="meter-flow" d={arc(98.5)} pathLength={1} strokeDasharray={`${share} 2`} fill="none" stroke="var(--flow)" strokeWidth="9" opacity={share > 0 ? 1 : 0} />
        {Array.from({ length: small + 1 }, (_, i) => (
          <line key={i} {...line(deg(i / small), 104, 95)} stroke="var(--ink)" strokeWidth="1.2" />
        ))}
        {Array.from({ length: Math.floor(n / step) + 1 }, (_, i) => {
          const [x, y] = at(deg((i * step) / n), i === 0 || i * step === n ? 111 : 118);
          return (
            <g key={i}>
              <line {...line(deg((i * step) / n), 107, 88)} stroke="var(--ink)" strokeWidth="2.6" />
              <text x={x} y={y + 6} textAnchor={i === 0 ? "end" : i * step === n ? "start" : "middle"} fontSize="17" fontWeight="600" fill="var(--ink)">
                {i * step}
              </text>
            </g>
          );
        })}
        <g className="needle" style={{ transform: `rotate(${deg(share)}deg)` }}>
          <path d="M116.8 150 119.2 50h1.6L123.2 150Z" fill="var(--ink)" />
        </g>
        <path d="M1.5 150H238.5V191.5a3 3 0 0 1-3 3H4.5a3 3 0 0 1-3-3Z" fill="var(--ink)" />
        <circle cx="120" cy="150" r="11" fill="var(--ink)" stroke="var(--face)" strokeWidth="1.5" />
        <path d="M113 146.500 127 153.500" stroke="var(--face)" strokeWidth="2" />
        <text x="16" y="183" fontSize="27" fontWeight="800" fill="var(--face)" className="wide">
          {of > 0 ? value : "–"}
        </text>
        <text x="224" y="183" fontSize="17" fontWeight="600" textAnchor="end" fill="var(--face)">
          {of > 0 ? t(<>of {of}<tspan className="unit"> {of > 1 ? "sockets" : "socket"}</tspan></>, <>{of}<tspan className="unit"> सॉकेट</tspan> में से</>) : t("no reading", "कोई माप नहीं")}
        </text>
      </svg>
    </div>
  );
}

export function Claim({ side = "down", children }: { side?: "down" | "left"; children?: ReactNode }) {
  return (
    <div className={`claim claim-${side}`}>
      <strong lang="hi">ठीक है</strong>
      {children}
    </div>
  );
}
