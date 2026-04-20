"use client";

import type { TopEvent } from "@/lib/api";
import { fmtUsd } from "@/lib/format";

const COLORS = ["#6366f1", "#22d3ee", "#34d399", "#fbbf24", "#f43f5e", "#a78bfa", "#818cf8", "#fb923c"];

export default function EventTreemap({ data }: { data: TopEvent[] }) {
  const total = data.reduce((s, d) => s + d.volume_24h, 0);
  if (total === 0) return null;

  return (
    <div className="glass rounded-xl p-5">
      <div className="flex flex-wrap gap-1.5">
        {data.map((ev, i) => {
          const pct = (ev.volume_24h / total) * 100;
          if (pct < 1) return null;
          return (
            <div
              key={i}
              className="rounded-lg flex flex-col justify-between p-3 min-h-[80px] transition-all hover:brightness-110 cursor-default"
              style={{
                flexBasis: `${Math.max(pct * 1.5, 8)}%`,
                flexGrow: pct > 15 ? 2 : 1,
                background: `${COLORS[i % COLORS.length]}20`,
                borderLeft: `3px solid ${COLORS[i % COLORS.length]}`,
              }}
            >
              <p className="text-xs font-medium text-text leading-tight line-clamp-2">
                {ev.event_title?.substring(0, 55)}
              </p>
              <div className="flex items-center justify-between mt-2">
                <span className="text-xs text-text-muted">{ev.market_count} mkts</span>
                <span className="text-xs font-mono text-text-muted">{fmtUsd(ev.volume_24h)}</span>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
