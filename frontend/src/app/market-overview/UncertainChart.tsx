"use client";

import type { UncertainMarket } from "@/lib/api";
import { fmtPct, fmtUsd } from "@/lib/format";
import Badge from "@/components/Badge";

export default function UncertainChart({ data }: { data: UncertainMarket[] }) {
  return (
    <div className="glass rounded-xl p-5">
      <div className="space-y-3">
        {data.map((m, i) => (
          <div key={i} className="flex items-center gap-4 group">
            <div className="flex-1 min-w-0">
              <p className="text-sm text-text truncate">{m.question?.substring(0, 70)}</p>
              <div className="flex items-center gap-2 mt-1">
                <Badge text={m.category} color="primary" />
                <span className="text-xs text-text-faint">{fmtUsd(m.volume_24h)}</span>
              </div>
            </div>

            {/* Lollipop */}
            <div className="w-48 flex items-center gap-2 flex-shrink-0">
              <div className="flex-1 h-1 bg-bg-elevated rounded relative">
                <div
                  className="absolute top-1/2 -translate-y-1/2 w-2.5 h-2.5 rounded-full bg-primary-light shadow-lg shadow-primary/30"
                  style={{ left: `${m.yes_price * 100}%` }}
                />
                <div
                  className="absolute top-1/2 -translate-y-1/2 w-px h-4 bg-text-faint"
                  style={{ left: "50%" }}
                />
              </div>
              <span className="text-sm font-mono text-text w-12 text-right">{fmtPct(m.yes_price)}</span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
