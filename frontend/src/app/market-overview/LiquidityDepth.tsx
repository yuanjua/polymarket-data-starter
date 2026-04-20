"use client";

import { ScatterChart, Scatter, XAxis, YAxis, ZAxis, ResponsiveContainer, Tooltip, ReferenceLine, Cell } from "recharts";
import type { Market } from "@/lib/api";
import { fmtUsd } from "@/lib/format";

function CustomTooltip({ active, payload }: { active?: boolean; payload?: Array<{ payload: Record<string, unknown> }> }) {
  if (!active || !payload?.length) return null;
  const d = payload[0].payload;
  const isStressed = (d.y as number) > (d.x as number);
  return (
    <div className="rounded-lg border px-3 py-2.5 text-xs shadow-xl"
      style={{ background: "#1e293b", borderColor: "#334155", color: "#e2e8f0", maxWidth: 280 }}>
      <p className="font-semibold text-sm mb-1.5 leading-tight" style={{ color: "#f1f5f9" }}>
        {d.name as string}
      </p>
      <div className="space-y-0.5">
        <p><span className="text-slate-400">Liquidity:</span> <span className="font-mono">{fmtUsd(d.x as number)}</span></p>
        <p><span className="text-slate-400">24h Volume:</span> <span className="font-mono">{fmtUsd(d.y as number)}</span></p>
        <p><span className="text-slate-400">Spread:</span> <span className="font-mono">{((d.z as number) / 10).toFixed(2)}%</span></p>
      </div>
      <div className="mt-1.5 pt-1.5 border-t border-slate-600">
        <span className="text-[10px] font-medium px-1.5 py-0.5 rounded"
          style={{
            background: isStressed ? "rgba(244,63,94,0.2)" : "rgba(52,211,153,0.2)",
            color: isStressed ? "#f43f5e" : "#34d399",
          }}>
          {isStressed ? "High Turnover" : "Healthy"}
        </span>
      </div>
    </div>
  );
}

export default function LiquidityDepth({ data }: { data: Market[] }) {
  const points = data
    .filter((m) => m.liquidity > 0 && m.volume_24h > 0)
    .slice(0, 60)
    .map((m) => ({
      x: m.liquidity,
      y: m.volume_24h,
      z: m.spread * 1000,
      name: m.question?.substring(0, 60),
      category: m.category,
    }));

  const healthy = points.filter((p) => p.y <= p.x);
  const stressed = points.filter((p) => p.y > p.x);

  return (
    <div className="glass rounded-xl p-5 h-96">
      <ResponsiveContainer width="100%" height="100%" minWidth={0}>
        <ScatterChart margin={{ top: 10, right: 30, bottom: 10, left: 10 }}>
          <XAxis
            type="number" dataKey="x" name="Liquidity"
            tickFormatter={(v: number) => fmtUsd(v)}
            tick={{ fill: "#94a3b8", fontSize: 11 }} axisLine={false} tickLine={false}
          />
          <YAxis
            type="number" dataKey="y" name="24h Volume"
            tickFormatter={(v: number) => fmtUsd(v)}
            tick={{ fill: "#94a3b8", fontSize: 11 }} axisLine={false} tickLine={false}
          />
          <ZAxis type="number" dataKey="z" range={[40, 180]} />
          <Tooltip content={<CustomTooltip />} cursor={{ strokeDasharray: "3 3", stroke: "#475569" }} />
          <ReferenceLine stroke="#fbbf2440" strokeDasharray="6" segment={[{ x: 0, y: 0 }, { x: 1e8, y: 1e8 }]} />
          <Scatter name="Healthy" data={healthy}>
            {healthy.map((_, i) => (
              <Cell key={i} fill="#34d399" fillOpacity={0.65} stroke="#34d399" strokeOpacity={0.3} />
            ))}
          </Scatter>
          <Scatter name="High Turnover" data={stressed}>
            {stressed.map((_, i) => (
              <Cell key={i} fill="#f43f5e" fillOpacity={0.65} stroke="#f43f5e" strokeOpacity={0.3} />
            ))}
          </Scatter>
        </ScatterChart>
      </ResponsiveContainer>
    </div>
  );
}
