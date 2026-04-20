"use client";

import { BarChart, Bar, XAxis, YAxis, ResponsiveContainer, Cell, Tooltip } from "recharts";
import type { Attention } from "@/lib/api";
import { fmtUsd, fmtPct } from "@/lib/format";

const COLORS = ["#6366f1", "#22d3ee", "#34d399", "#fbbf24", "#f43f5e", "#a78bfa", "#818cf8", "#fb923c", "#38bdf8", "#4ade80"];

export default function AttentionChart({ data }: { data: Attention[] }) {
  return (
    <div className="grid lg:grid-cols-2 gap-6">
      {/* Volume share bar chart */}
      <div className="glass rounded-xl p-5 h-80">
        <h4 className="text-xs text-text-muted uppercase tracking-wider mb-3">Volume Distribution</h4>
        <ResponsiveContainer width="100%" height="90%" minWidth={0}>
          <BarChart data={data} layout="vertical" margin={{ left: 80, right: 20, top: 5, bottom: 5 }}>
            <XAxis type="number" tickFormatter={(v: number) => fmtPct(v)} tick={{ fill: "#94a3b8", fontSize: 11 }} axisLine={false} tickLine={false} />
            <YAxis type="category" dataKey="category" tick={{ fill: "#e2e8f0", fontSize: 12 }} axisLine={false} tickLine={false} width={75} />
            <Tooltip
              contentStyle={{ background: "#1e293b", border: "1px solid #334155", borderRadius: 8, fontSize: 12, color: "#e2e8f0" }}
              formatter={(v) => [fmtPct(Number(v)), "Share"]}
            />
            <Bar dataKey="vol_share" radius={[0, 6, 6, 0]} barSize={16}>
              {data.map((_, i) => (
                <Cell key={i} fill={COLORS[i % COLORS.length]} fillOpacity={0.8} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>

      {/* Stats table */}
      <div className="glass rounded-xl p-5 overflow-auto">
        <h4 className="text-xs text-text-muted uppercase tracking-wider mb-3">Category Stats</h4>
        <table className="w-full text-sm">
          <thead>
            <tr className="text-text-faint text-xs">
              <th className="text-left pb-2">Category</th>
              <th className="text-right pb-2">Events</th>
              <th className="text-right pb-2">Volume</th>
              <th className="text-right pb-2">Avg Move</th>
              <th className="text-right pb-2">Share</th>
            </tr>
          </thead>
          <tbody>
            {data.map((a, i) => (
              <tr key={i} className="border-t border-border/30">
                <td className="py-2 font-medium">{a.category}</td>
                <td className="py-2 text-right text-text-muted">{a.events}</td>
                <td className="py-2 text-right font-mono text-text-muted">{fmtUsd(a.volume_24h)}</td>
                <td className={`py-2 text-right font-mono ${a.avg_move > 0.03 ? "text-accent-amber" : "text-text-muted"}`}>
                  {fmtPct(a.avg_move)}
                </td>
                <td className="py-2 text-right font-mono">
                  <div className="flex items-center justify-end gap-1.5">
                    <div className="w-12 h-1.5 bg-bg-elevated rounded overflow-hidden">
                      <div
                        className="h-full rounded"
                        style={{ width: `${a.vol_share * 100}%`, background: COLORS[i % COLORS.length] }}
                      />
                    </div>
                    <span className="text-text-muted">{fmtPct(a.vol_share)}</span>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
