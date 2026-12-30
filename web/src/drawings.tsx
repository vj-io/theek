// Every drawing in the product, in one hand: 1.5 px ink, flat fill. The shop and the instructions use the same parts.
import type { Step } from "./contract";

export const PHASE = ["var(--phase-r)", "var(--phase-y)", "var(--phase-b)"];
export const phaseOf = (row: number) => PHASE[row] ?? "var(--ink-2)";
const INK = { stroke: "var(--ink)", strokeWidth: 1.5, strokeLinejoin: "round", strokeLinecap: "round" } as const;

/** Indian three-pin socket with its rocker switch. 64 x 52. The switch is down when it is on. */
export function SocketPlate({ on = true, edge = "var(--ink)" }: { on?: boolean; edge?: string }) {
  return (
    <g {...INK} stroke={edge}>
      <rect x="1" y="1" width="62" height="50" rx="3" fill="var(--face)" />
      <circle cx="20" cy="13" r="4.6" fill="var(--ink)" stroke="none" />
      <circle cx="12" cy="30" r="3.6" fill="var(--ink)" stroke="none" />
      <circle cx="28" cy="30" r="3.6" fill="var(--ink)" stroke="none" />
      <rect x="43" y="11" width="14" height="30" rx="2" fill="var(--enamel)" />
      <rect x="43" y={on ? 26 : 11} width="14" height="15" rx="2" fill={on ? "var(--ink)" : "var(--face)"} />
    </g>
  );
}

/** The plug from the front. 40 x 46, its place over the holes starts at 0,0. */
export function Plug({ seat }: { seat: "in" | "loose" | "out" }) {
  const move = { in: "", loose: "translate(3 11) rotate(13 20 24)", out: "translate(5 31) rotate(24 20 24)" }[seat];
  return (
    <g transform={move} {...INK}>
      {seat !== "in" && (
        <g strokeWidth="3.4" stroke="var(--edge)">
          <path d="M20 5V-6M12 7V0M28 7V0" />
        </g>
      )}
      <path d="M14 3h12c3 0 4.5 1.5 5.2 4.500L36 30c1.3 6-1 8.5-5.5 8.500h-21C5 38.5 2.7 36 4 30L8.8 7.500C9.5 4.5 11 3 14 3Z" fill="var(--ink)" />
      <path d="M12.5 24h15M11.5 29.500h17" stroke="var(--face)" strokeWidth="1.6" />
    </g>
  );
}

/** One small breaker with its lever. 40 x 62. */
export function Breaker({ up, middle, colour }: { up: boolean; middle?: boolean; colour?: string }) {
  return (
    <g {...INK}>
      <rect x="1" y="1" width="38" height="60" rx="3" fill="var(--face)" />
      {colour && <rect x="1" y="48" width="38" height="13" rx="3" fill={colour} />}
      <rect x="11" y="9" width="18" height="32" rx="2" fill="var(--enamel)" />
      <g className="lever" style={{ transform: up ? "none" : middle ? "translateY(8px)" : "translateY(17px)" }}>
        <rect x="8" y="7" width="24" height="13" rx="2" fill="var(--ink)" />
        <path d="M13 13.500h14" stroke="var(--face)" />
      </g>
    </g>
  );
}

/** Flat battery box with a handle. The bar is its charge. Height 50, any width from 50. */
export function Battery({ code, soc, w = 118, size = 24 }: { code: string; soc: number; w?: number; size?: number }) {
  return (
    <g {...INK}>
      <path d={`M${w / 2 - 16} 10V5a3 3 0 0 1 3-3h26a3 3 0 0 1 3 3v5`} fill="none" strokeWidth="2.5" />
      <rect x="1" y="10" width={w - 2} height="39" rx="3" fill="var(--face)" />
      <rect x="5" y="39" width={w - 10} height="6" fill="none" strokeWidth="1" />
      <rect x="5" y="39" width={Math.max(0, (w - 10) * soc)} height="6" fill="var(--ink)" stroke="none" />
      <text x={w / 2} y="33" textAnchor="middle" fontSize={size} fontWeight="700" fill="var(--ink)" stroke="none">
        {code}
      </text>
    </g>
  );
}

/** Charger with its lamp. 46 x 28. */
export function Charger({ lamp, covered }: { lamp: boolean; covered?: boolean }) {
  return (
    <g {...INK}>
      <rect x="1" y="1" width="44" height="26" rx="3" fill="var(--face)" />
      <path d="M24 8h15M24 14h15M24 20h15" strokeWidth="1.2" />
      <circle cx="12" cy="14" r="5" fill={lamp ? "var(--ink)" : "var(--face)"} />
      {lamp && <circle cx="12" cy="14" r="2.2" fill="var(--face)" stroke="none" />}
      {covered && <path d="M-3 9C5 2 12 8 22 3s20 0 27 5l2 21c-9 4-15-2-26 1S6 33-4 28Z" fill="var(--line)" />}
    </g>
  );
}

export function Tube({ on }: { on: boolean }) {
  return (
    <g {...INK}>
      <rect x="7" y="7" width="106" height="9" rx="3" fill={on ? "var(--face)" : "var(--line)"} />
      <rect x="1" y="4" width="8" height="15" rx="2" fill="var(--ink)" />
      <rect x="111" y="4" width="8" height="15" rx="2" fill="var(--ink)" />
      {on && <path d="M25 21v5M60 21v7M95 21v5" />}
    </g>
  );
}

/** Three-wheeler from the side, driving right: canopy, open side, one wheel in front. 60 x 42. */
export function Rickshaw() {
  return (
    <g {...INK}>
      <path d="M4 32V21h11v5h20V12h7l6 10 7 3v7Z" fill="var(--face)" />
      <path d="M4 21V11c0-4 2-7 7-7h24c4 0 6 2 8 6l1 2H11v9Z" fill="var(--ink)" />
      <path d="M35 12v14M42 12l6 10" />
      <circle cx="14" cy="34" r="5.5" fill="var(--face)" strokeWidth="3" />
      <circle cx="51" cy="35" r="4.5" fill="var(--face)" strokeWidth="3" />
    </g>
  );
}

const Skull = ({ fill = "var(--danger)" }: { fill?: string }) => (
  <g>
    <path d="M8 74 92 104M92 74 8 104" stroke={fill} strokeWidth="9" strokeLinecap="round" />
    <path d="M8 74l-3-5M8 74l-7 1M92 74l3-5M92 74l7 1M8 104l-3 5M8 104l-7-1M92 104l3 5M92 104l7-1" stroke={fill} strokeWidth="8" strokeLinecap="round" />
    <path d="M50 4c25 0 37 16 37 35 0 12-5 20-13 25v12c0 4-3 6-6 6H32c-3 0-6-2-6-6V64C18 59 13 51 13 39 13 20 25 4 50 4Z" fill={fill} stroke="#fff" strokeWidth="4" />
    <ellipse cx="34" cy="43" rx="10" ry="11" fill="#fff" />
    <ellipse cx="66" cy="43" rx="10" ry="11" fill="#fff" />
    <path d="M50 55l5 10H45ZM39 70v11M50 70v11M61 70v11" fill="#fff" stroke="#fff" strokeWidth="3" />
  </g>
);
export const DangerSkull = () => (
  <svg viewBox="-6 0 112 116" className="skull" aria-hidden="true">
    <Skull />
  </svg>
);

const num = (step: Step, i = 0) => (step.args[i] ?? "").replace(/^B-/, "").slice(-2);
const Big = ({ x, y, children }: { x: number; y: number; children: string }) => (
  <text x={x} y={y} fontSize="34" fontWeight="800" fill="var(--ink)" textAnchor="middle">
    {children.replace(/^0(?=\d$)/, "")}
  </text>
);
const Arrow = ({ d }: { d: string }) => <path d={d} {...INK} strokeWidth="4" fill="none" />;

function picture(step: Step) {
  const n = num(step);
  switch (step.action) {
    case "REPLUG":
      return (
        <>
          <g transform="translate(96 12) scale(2.1)">
            <SocketPlate />
            <Plug seat="loose" />
            <path d="M24 49q2 14-14 16h-40" {...INK} strokeWidth="2.5" fill="none" />
          </g>
          <Arrow d="M84 92V44M72 57 84 43 96 57" />
          <Big x={268} y={76}>{n}</Big>
        </>
      );
    case "POWER_CYCLE":
      return (
        <>
          <g transform="translate(40 24) scale(2.1)"><SocketPlate on={false} /><Plug seat="in" /></g>
          <text x="196" y="88" fontSize="30" fontWeight="800" fill="var(--ink)">10</text>
          <Arrow d="M232 78a26 26 0 1 1-8-19M225 46v14h-14" />
          <Big x={286} y={90}>{n}</Big>
        </>
      );
    case "LOOK_BREAKER":
    case "RESET": {
      const main = step.args[0] === "main";
      const rows = main ? [undefined] : PHASE;
      return (
        <>
          {rows.map((colour, i) => {
            const mine = main || String(i + 1) === step.args[0];
            return (
              <g key={i} transform={`translate(${main ? 120 : 52 + i * 78} 16) scale(${main ? 2 : 1.7})`} opacity={mine ? 1 : 0.350}>
                <Breaker up={!mine} colour={colour} />
              </g>
            );
          })}
          {step.action === "RESET" && <Arrow d={main ? "M222 110V40M208 55l14-16 14 16" : `M${42 + 78 * (Number(step.args[0]) - 1)} 104V38m-9 11 9-12 9 12`} />}
        </>
      );
    }
    case "MOVE":
    case "WHERE":
    case "SET_ASIDE":
      return (
        <>
          <g transform="translate(16 40) scale(1.150)"><Battery code={n} soc={0.4} w={96} size={26} /></g>
          <Arrow d="M142 76h40M169 63l14 13-14 13" />
          {step.action === "SET_ASIDE" ? (
            <path d="M204 112h100M204 112V52M304 112V52" {...INK} strokeWidth="3" fill="none" />
          ) : (
            <g transform="translate(204 30) scale(1.550)"><SocketPlate /></g>
          )}
          {step.action === "WHERE" && <Big x={253} y={144}>?</Big>}
          {step.action === "MOVE" && <Big x={253} y={144}>{num(step, 1)}</Big>}
        </>
      );
    case "LOOK_LAMP":
      return (
        <>
          <g transform="translate(70 34) scale(2.9)"><Charger lamp={false} /></g>
          <circle cx="104.8" cy="74.6" r="27" {...INK} strokeWidth="4" fill="none" />
          <Big x={256} y={88}>{n}</Big>
        </>
      );
    case "COOL":
      return (
        <>
          <g transform="translate(70 34) scale(2.9)"><Charger lamp /></g>
          <Arrow d="M58 46H24m10-9L23 46l11 9M58 96H24m10-9-11 9 11 9M218 46h34m-10-9 11 9-11 9M218 96h34m-10-9 11 9-11 9" />
          <Big x={286} y={82}>{n}</Big>
        </>
      );
    case "LOOK_LIGHTS":
      return <g transform="translate(40 40) scale(2)"><Tube on /></g>;
    case "SMELL_HEAT":
      return (
        <>
          <g transform="translate(92 66) scale(1.250)"><Battery code="" soc={0.6} w={110} /></g>
          <Arrow d="M124 58c-12-14 12-22 0-40M161 58c-12-14 12-22 0-40M198 58c-12-14 12-22 0-40" />
        </>
      );
    default:
      return null;
  }
}

/** The drawing beside an instruction. The words say the same, so readers skip it. */
export const StepPicture = ({ step }: { step: Step }) => (
  <svg viewBox="0 0 320 150" className="step-picture" aria-hidden="true">
    {picture(step)}
  </svg>
);

/** The rack at a glance: a socket without current is hollow. */
export const RackPicture = ({ sockets, missing }: { sockets: number; missing: number[] }) => (
  <svg viewBox="0 0 320 150" className="step-picture" aria-hidden="true">
    {Array.from({ length: Math.ceil(sockets / 4) }, (_, r) => (
      <path key={r} d={`M30 ${29 + r * 48}H290`} stroke={phaseOf(r)} strokeWidth="6" />
    ))}
    {Array.from({ length: sockets }, (_, i) => {
      const empty = missing.includes(i + 1);
      return (
        <g key={i} transform={`translate(${46 + (i % 4) * 62} ${10 + Math.floor(i / 4) * 48})`} {...INK}>
          <rect width="46" height="38" rx="3" fill={empty ? "var(--face)" : "var(--ink)"} strokeWidth="2" />
          <text x="23" y="26" textAnchor="middle" fontSize="20" fontWeight="700" stroke="none" fill={empty ? "var(--ink)" : "var(--face)"}>{i + 1}</text>
        </g>
      );
    })}
  </svg>
);
