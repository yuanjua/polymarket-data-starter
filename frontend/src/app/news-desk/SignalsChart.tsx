"use client";

import { useEffect, useState, useCallback, useRef } from "react";
import type { Signal } from "@/lib/api";
import { fmtPct, fmtUsd } from "@/lib/format";

export default function SignalsChart({ data: initial }: { data: Signal[] }) {
  const [signals, setSignals] = useState<Signal[]>(initial);
  const [timeStr, setTimeStr] = useState("");
  const mounted = useRef(false);

  useEffect(() => {
    mounted.current = true;
    setTimeStr(new Date().toLocaleTimeString("en-US", { hour12: false }));
  }, []);

  const refresh = useCallback(async () => {
    try {
      const apiBase = process.env.NEXT_PUBLIC_API_URL || "";
      const res = await fetch(`${apiBase}/api/news/signals`, { cache: "no-store" });
      if (res.ok) {
        const data: Signal[] = await res.json();
        setSignals(data);
        setTimeStr(new Date().toLocaleTimeString("en-US", { hour12: false }));
      }
    } catch { /* ignore */ }
  }, []);

  useEffect(() => {
    const interval = setInterval(refresh, 15_000);
    return () => clearInterval(interval);
  }, [refresh]);

  const top = signals.slice(0, 12);
  const max = Math.max(...top.map((s) => Math.abs(s.effective_1h)), 0.01);

  return (
    <div className="glass rounded-xl p-5">
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <div className="w-2 h-2 rounded-full bg-accent-emerald animate-pulse" />
          <span className="text-xs text-text-faint">Auto-refresh 15s</span>
        </div>
        {timeStr && (
          <span className="text-xs text-text-faint font-mono">{timeStr}</span>
        )}
      </div>
      <div className="space-y-2">
        {top.map((s, i) => {
          const pct = (Math.abs(s.effective_1h) / max) * 100;
          const isUp = s.effective_1h > 0;
          return (
            <div key={`${s.question}-${i}`} className="flex items-center gap-3">
              <div className="w-6 text-center text-xs font-mono text-text-faint">{i + 1}</div>
              <div className={`w-5 h-5 rounded flex items-center justify-center text-xs font-bold ${
                isUp ? "bg-accent-emerald/20 text-accent-emerald" : "bg-accent-rose/20 text-accent-rose"
              }`}>
                {isUp ? "↑" : "↓"}
              </div>
              <div className="w-44 text-xs text-text truncate flex-shrink-0" title={s.question}>
                {s.question?.substring(0, 45)}
              </div>
              <div className="flex-1 h-6 bg-bg-elevated rounded overflow-hidden relative">
                <div
                  className={`absolute top-0 h-full rounded transition-all duration-500 ${
                    isUp ? "bg-accent-emerald/40 left-0" : "bg-accent-rose/40 right-0"
                  }`}
                  style={{ width: `${pct}%` }}
                />
                <span className={`absolute top-0.5 text-xs font-mono font-medium ${
                  isUp ? "left-2 text-accent-emerald" : "right-2 text-accent-rose"
                }`}>
                  {fmtPct(s.effective_1h, true)}
                </span>
              </div>
              <div className="w-14 text-xs text-text-faint text-right">{fmtUsd(s.volume_24h)}</div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
