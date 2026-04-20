"use client";

import { BarChart, Bar, XAxis, YAxis, ResponsiveContainer, Cell, Tooltip } from "recharts";

interface Bucket {
  range: string;
  count: number;
}

export default function ProbDistChart({ data }: { data: Bucket[] }) {
  const max = Math.max(...data.map((d) => d.count));

  return (
    <div className="glass rounded-xl p-5 h-80">
      <ResponsiveContainer width="100%" height="100%" minWidth={0}>
        <BarChart data={data} margin={{ top: 5, right: 20, bottom: 5, left: 10 }}>
          <XAxis dataKey="range" tick={{ fill: "#94a3b8", fontSize: 11 }} axisLine={false} tickLine={false} />
          <YAxis tick={{ fill: "#94a3b8", fontSize: 11 }} axisLine={false} tickLine={false} />
          <Tooltip
            contentStyle={{ background: "#1e293b", border: "1px solid #334155", borderRadius: 8, fontSize: 12, color: "#e2e8f0" }}
          />
          <Bar dataKey="count" radius={[6, 6, 0, 0]} barSize={28}>
            {data.map((d, i) => {
              const intensity = d.count / max;
              const r = Math.round(99 + (34 - 99) * intensity);
              const g = Math.round(102 + (211 - 102) * intensity);
              const b = Math.round(241 + (238 - 241) * intensity);
              return <Cell key={i} fill={`rgb(${r},${g},${b})`} fillOpacity={0.85} />;
            })}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
