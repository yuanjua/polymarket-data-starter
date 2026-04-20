"use client";

import { useEffect, useRef, useState } from "react";
import type { LiveTick } from "@/lib/api";

const MAX_DISPLAY = 40;

function formatTime(ts: string): string {
  if (!ts) return "";
  try {
    const d = new Date(parseInt(ts) < 1e12 ? parseInt(ts) * 1000 : parseInt(ts));
    return d.toLocaleTimeString("en-US", { hour12: false, hour: "2-digit", minute: "2-digit", second: "2-digit" });
  } catch {
    return ts.slice(11, 19);
  }
}

export default function LiveStream({ initial }: { initial: LiveTick[] }) {
  const [ticks, setTicks] = useState<LiveTick[]>(initial.slice(-MAX_DISPLAY));
  const [connected, setConnected] = useState(false);
  const [ticksPerSec, setTicksPerSec] = useState(0);
  const [totalCount, setTotalCount] = useState(initial.length);
  const counterRef = useRef(0);
  const totalRef = useRef(initial.length);
  const containerRef = useRef<HTMLDivElement>(null);
  const rateWindow = useRef<number[]>([]);

  useEffect(() => {
    const apiBase = process.env.NEXT_PUBLIC_API_URL || "";
    const url = `${apiBase}/api/stream/live`;
    let es: EventSource | null = null;
    let retryTimeout: ReturnType<typeof setTimeout>;
    let retryCount = 0;

    function connect() {
      es = new EventSource(url);
      es.onopen = () => {
        setConnected(true);
        retryCount = 0;
      };
      es.onmessage = (event) => {
        try {
          const batch: LiveTick[] = JSON.parse(event.data);
          if (batch.length > 0) {
            counterRef.current += batch.length;
            totalRef.current += batch.length;
            setTotalCount(totalRef.current);
            setTicks((prev) => [...prev, ...batch].slice(-MAX_DISPLAY));
          }
        } catch { /* ignore parse errors */ }
      };
      es.onerror = () => {
        setConnected(false);
        es?.close();
        const delay = Math.min(2000 * Math.pow(2, retryCount), 30000);
        retryCount++;
        retryTimeout = setTimeout(connect, delay);
      };
    }

    connect();

    const rateInterval = setInterval(() => {
      const window = rateWindow.current;
      window.push(counterRef.current);
      if (window.length > 30) window.shift();
      const sum = window.reduce((a, b) => a + b, 0);
      const avg = window.length > 0 ? Math.round(sum / window.length) : 0;
      setTicksPerSec(avg);
      counterRef.current = 0;
    }, 1000);

    return () => {
      es?.close();
      clearTimeout(retryTimeout);
      clearInterval(rateInterval);
    };
  }, []);

  return (
    <div className="glass rounded-xl overflow-hidden">
      {/* Header bar */}
      <div className="flex items-center justify-between px-5 py-3 border-b border-border/50">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2">
            <div className={`w-2 h-2 rounded-full ${connected ? "bg-accent-emerald animate-pulse" : "bg-accent-rose"}`} />
            <span className="text-xs font-medium text-text-muted">
              {connected ? "LIVE" : "RECONNECTING"}
            </span>
          </div>
          <span className="text-xs text-text-faint font-mono">
            {totalCount.toLocaleString()} total
          </span>
        </div>
        <div className="flex items-center gap-4 text-xs text-text-faint">
          <span className="font-mono tabular-nums">{ticksPerSec} ticks/s</span>
          <span className="font-mono">SSE 1s</span>
        </div>
      </div>

      {/* Tick stream — newest first */}
      <div ref={containerRef} className="max-h-[420px] overflow-y-auto">
        {ticks.length === 0 ? (
          <div className="p-8 text-center text-text-muted text-sm">
            Waiting for live market data...
          </div>
        ) : (
          <div className="divide-y divide-border/20">
            {[...ticks].reverse().map((tick, i) => (
              <div
                key={`${tick.ts}-${tick.asset_id}-${i}`}
                className={`flex items-center gap-3 px-5 py-2.5 text-xs transition-all duration-300 ${
                  i === 0 ? "bg-primary/8 border-l-2 border-l-primary" : "hover:bg-bg-hover"
                }`}
              >
                <span className="font-mono text-text-faint w-16 flex-shrink-0">
                  {formatTime(tick.ts)}
                </span>

                <span className={`w-14 text-center rounded px-1.5 py-0.5 font-medium flex-shrink-0 ${
                  tick.type === "trade"
                    ? "bg-accent-cyan/15 text-accent-cyan"
                    : "bg-accent-amber/15 text-accent-amber"
                }`}>
                  {tick.type === "trade" ? "TRADE" : "PRICE"}
                </span>

                <span className="text-text truncate flex-1 min-w-0">
                  {tick.label}
                </span>

                {tick.price != null && (
                  <span className="font-mono text-text font-medium w-16 text-right flex-shrink-0">
                    {tick.price.toFixed(3)}
                  </span>
                )}

                {tick.size != null && tick.size > 0 && (
                  <span className="font-mono text-text-muted w-14 text-right flex-shrink-0">
                    ${tick.size.toFixed(0)}
                  </span>
                )}

                {tick.side && (
                  <span className={`w-8 text-center font-medium flex-shrink-0 ${
                    tick.side === "BUY" ? "text-accent-emerald" : "text-accent-rose"
                  }`}>
                    {tick.side === "BUY" ? "B" : "S"}
                  </span>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
