import type { ComponentType } from "react";
import { useState } from "react";
import type { Step } from "./contract";
import { Battery, Breaker, Charger, DangerSkull, Plug, Rickshaw, SocketPlate, StepPicture, Tube } from "./drawings";
import { Claim, Meter } from "./Meter";

const steps = ["SMELL_HEAT", "LOOK_LIGHTS", "LOOK_BREAKER:2", "RESET:2", "RESET:main", "LOOK_LAMP:4", "WHERE:B-0147", "REPLUG:4", "POWER_CYCLE:12", "COOL:7", "MOVE:B-0147:9", "SET_ASIDE:B-0147"].map((s) => {
  const [action = "", ...args] = s.split(":");
  return { action, args } as unknown as Step;
});
function Parts() {
  const [on, set] = useState(false);
  return (
    <main style={{ padding: 20 }}>
      <div style={{ display: "flex", gap: 40, alignItems: "end" }}>
        <div style={{ width: 280 }}><Meter value={on ? 1 : 0} of={1} label="x" claim={<Claim />} /></div>
        <div style={{ width: 280 }}><Meter value={9} of={12} label="x" /></div>
        <div style={{ width: 140 }}><Meter value={2} of={4} label="x" /></div>
        <button className="rocker" onClick={() => set(!on)}>Push the plug in</button>
        <button className="rocker main">Hide a fault</button>
        <div style={{ width: 100 }}><DangerSkull /></div>
      </div>
      <svg viewBox="0 0 900 110" width="1300">
        {(["in", "loose", "out"] as const).map((s, i) => <g key={s} transform={`translate(${10 + i * 90} 10)`}><SocketPlate on={i < 2} /><Plug seat={s} /></g>)}
        <g transform="translate(290 10)"><Breaker up colour="var(--phase-y)" /></g>
        <g transform="translate(350 10)"><Breaker up={false} colour="var(--phase-b)" /></g>
        <g transform="translate(410 10)"><Battery code="47" soc={0.6} /></g>
        <g transform="translate(550 10)"><Charger lamp /></g><g transform="translate(610 10)"><Charger lamp={false} covered /></g>
        <g transform="translate(680 10)"><Tube on /></g><g transform="translate(820 10)"><Rickshaw /></g>
      </svg>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(6, 1fr)", gap: 8 }}>
        {steps.map((s) => <div key={s.action + s.args} style={{ background: "var(--face)", border: "1.5px solid" }}><StepPicture step={s} />{s.action}</div>)}
      </div>
    </main>
  );
}
export const ROUTES: Record<string, ComponentType<{ args: string[] }>> = { "": Parts };
