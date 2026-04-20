"use client";

import { BarChart, Bar, XAxis, YAxis, ResponsiveContainer, Cell, Tooltip } from "recharts";
import type { PreResolution } from "@/lib/api";
import { fmtPct } from "@/lib/format";

function severityColor(hours: number): string {
  if (hours <= 24) return "#f43f5e";
  if (hours <= 72) return "#fbbf24";
  return "#34d399";
}

export default function PreResChart({ data }: { data: PreResolution[] }) {
  const items = data.slice(0, 12).map((p) => ({
    name: p.question?.substring(0, 35),
    hours: p.hours_until_resolution,
    change: Math.abs(p.change_1d) * 100,
    changeRaw: p.change_1d,
  }));

  if (items.length === 0) {
    return <div className="glass rounded-xl p-8 text-center text-text-muted">No expiring markets detected</div>;
  }

  return (
    <div className="glass rounded-xl p-5 h-80">
      <ResponsiveContainer width="100%" height="100%" minWidth={0}>
        <BarChart data={items} layout="vertical" margin={{ left: 150, right: 30, top: 5, bottom: 5 }}>
          <XAxis
            type="number" unit="h"
            tick={{ fill: "#94a3b8", fontSize: 11 }} axisLine={false} tickLine={false}
          />
          <YAxis
            type="category" dataKey="name"
            tick={{ fill: "#e2e8f0", fontSize: 11 }} axisLine={false} tickLine={false} width={145}
          />
          <Tooltip
            contentStyle={{ background: "#1e293b", border: "1px solid #334155", borderRadius: 8, fontSize: 12, color: "#e2e8f0" }}
            formatter={(v, name) => {
              const val = Number(v);
              return String(name) === "hours" ? [`${val.toFixed(0)}h`, "Until resolution"] : [fmtPct(val / 100, true), "Change"];
            }}
          />
          <Bar dataKey="hours" radius={[0, 6, 6, 0]} barSize={14}>
            {items.map((item, i) => (
              <Cell key={i} fill={severityColor(item.hours)} fillOpacity={0.7} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
