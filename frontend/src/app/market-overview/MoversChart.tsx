"use client";

import { Mover } from "@/lib/api";
import { fmtPct, fmtUsd } from "@/lib/format";

function MoverBar({ items, positive }: { items: Mover[]; positive: boolean }) {
  const max = Math.max(...items.map((m) => Math.abs(m.change_1d)), 0.01);

  return (
    <div className="space-y-2">
      {items.map((m, i) => (
        <div key={i} className="flex items-center gap-3">
          <div className="w-40 text-xs text-text-muted truncate text-right flex-shrink-0">
            {m.question?.substring(0, 40)}
          </div>
          <div className="flex-1 h-7 relative rounded-md overflow-hidden bg-bg-elevated">
            <div
              className={`absolute top-0 h-full rounded-md transition-all duration-500 ${
                positive
                  ? "bg-gradient-to-r from-accent-emerald/30 to-accent-emerald/70 left-0"
                  : "bg-gradient-to-r from-accent-rose/70 to-accent-rose/30 right-0"
              }`}
              style={{ width: `${(Math.abs(m.change_1d) / max) * 100}%` }}
            />
            <span
              className={`absolute top-1 text-xs font-mono font-medium ${
                positive ? "left-2 text-accent-emerald" : "right-2 text-accent-rose"
              }`}
            >
              {fmtPct(m.change_1d, true)}
            </span>
          </div>
          <div className="w-16 text-xs text-text-faint text-right flex-shrink-0">
            {fmtUsd(m.volume_24h)}
          </div>
        </div>
      ))}
    </div>
  );
}

export default function MoversChart({ gainers, losers }: { gainers: Mover[]; losers: Mover[] }) {
  return (
    <div className="grid lg:grid-cols-2 gap-6">
      <div className="glass rounded-xl p-5">
        <h3 className="text-sm font-medium text-accent-emerald mb-3 flex items-center gap-2">
          <span className="w-2 h-2 rounded-full bg-accent-emerald" />
          Gainers
        </h3>
        <MoverBar items={gainers} positive />
      </div>
      <div className="glass rounded-xl p-5">
        <h3 className="text-sm font-medium text-accent-rose mb-3 flex items-center gap-2">
          <span className="w-2 h-2 rounded-full bg-accent-rose" />
          Losers
        </h3>
        <MoverBar items={losers} positive={false} />
      </div>
    </div>
  );
}
