"use client";

import { ScatterChart, Scatter, XAxis, YAxis, ZAxis, ResponsiveContainer, Tooltip, ReferenceLine, Cell } from "recharts";
import type { FlaggedMarket } from "@/lib/api";
import { fmtUsd, fmtPct } from "@/lib/format";

const FLAG_COLORS: Record<string, string> = {
  EXTREME_MOVE: "#f43f5e",
  LARGE_MOVE_LOW_VOL: "#fbbf24",
  HOUR_SPIKE: "#a78bfa",
};

function pickColor(flags: string): string {
  for (const [key, color] of Object.entries(FLAG_COLORS)) {
    if (flags?.includes(key)) return color;
  }
  return "#6366f1";
}

function CustomTooltip({ active, payload }: { active?: boolean; payload?: Array<{ payload: Record<string, unknown> }> }) {
  if (!active || !payload?.length) return null;
  const d = payload[0].payload;
  return (
    <div className="rounded-lg border px-3 py-2.5 text-xs shadow-xl"
      style={{ background: "#1e293b", borderColor: "#334155", color: "#e2e8f0", maxWidth: 260 }}>
      <p className="font-semibold text-sm mb-1.5 leading-tight" style={{ color: "#f1f5f9" }}>
        {d.name as string}
      </p>
      <div className="space-y-0.5">
        <p><span className="text-slate-400">Volume:</span> <span className="font-mono">{fmtUsd(d.x as number)}</span></p>
        <p><span className="text-slate-400">Move:</span> <span className="font-mono">{(d.y as number).toFixed(1)}%</span></p>
        <p><span className="text-slate-400">Move/Vol:</span> <span className="font-mono">{(d.z as number).toFixed(2)}</span></p>
      </div>
      {typeof d.flags === "string" && d.flags && (
        <div className="mt-1.5 pt-1.5 border-t border-slate-600">
          <span className="text-[10px] font-medium px-1.5 py-0.5 rounded"
            style={{ background: `${pickColor(d.flags)}30`, color: pickColor(d.flags) }}>
            {d.flags}
          </span>
        </div>
      )}
    </div>
  );
}

export default function VolatilityScatter({ data }: { data: FlaggedMarket[] }) {
  const points = data.slice(0, 40).map((f) => ({
    x: f.volume_24h,
    y: Math.abs(f.change_1d) * 100,
    z: f.move_vol_ratio,
    name: f.question?.substring(0, 60),
    flags: f.flags,
  }));

  const medianVol = [...points].sort((a, b) => a.x - b.x)[Math.floor(points.length / 2)]?.x || 0;
  const medianMove = [...points].sort((a, b) => a.y - b.y)[Math.floor(points.length / 2)]?.y || 0;

  return (
    <div className="glass rounded-xl p-5 h-96">
      <ResponsiveContainer width="100%" height="100%" minWidth={0}>
        <ScatterChart margin={{ top: 10, right: 30, bottom: 10, left: 10 }}>
          <XAxis
            type="number" dataKey="x" name="Volume" tickFormatter={(v: number) => fmtUsd(v)}
            tick={{ fill: "#94a3b8", fontSize: 11 }} axisLine={false} tickLine={false}
          />
          <YAxis
            type="number" dataKey="y" name="Move (%)" unit="%"
            tick={{ fill: "#94a3b8", fontSize: 11 }} axisLine={false} tickLine={false}
          />
          <ZAxis type="number" dataKey="z" range={[40, 250]} />
          <Tooltip content={<CustomTooltip />} cursor={{ strokeDasharray: "3 3", stroke: "#475569" }} />
          <ReferenceLine x={medianVol} stroke="#6366f140" strokeDasharray="4" />
          <ReferenceLine y={medianMove} stroke="#6366f140" strokeDasharray="4" />
          <Scatter data={points}>
            {points.map((p, i) => (
              <Cell key={i} fill={pickColor(p.flags)} fillOpacity={0.7} stroke={pickColor(p.flags)} strokeOpacity={0.3} />
            ))}
          </Scatter>
        </ScatterChart>
      </ResponsiveContainer>
    </div>
  );
}
