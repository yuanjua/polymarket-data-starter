"use client";

import { useEffect, useRef, useState, useCallback } from "react";
import type { VolatileEvent, LiveTick } from "@/lib/api";

const MAX_ROWS = 15;

function PriceCell({ price, prev }: { price: number; prev: number | null }) {
  const dir = prev === null ? 0 : price > prev ? 1 : price < prev ? -1 : 0;
  return (
    <span className={`font-mono font-medium tabular-nums transition-colors duration-700 ${
      dir > 0 ? "text-accent-emerald" : dir < 0 ? "text-accent-rose" : "text-text"
    }`}>
      {price.toFixed(3)}
    </span>
  );
}

export default function VolatileLeaderboard({ initial }: { initial: VolatileEvent[] }) {
  const [events, setEvents] = useState<VolatileEvent[]>(initial.slice(0, MAX_ROWS));
  const [connected, setConnected] = useState(false);
  const [ticksPerSec, setTicksPerSec] = useState(0);
  const [totalTicks, setTotalTicks] = useState(0);
  const prevPrices = useRef<Map<string, number>>(new Map());
  const counterRef = useRef(0);
  const totalRef = useRef(0);
  const rateWindow = useRef<number[]>([]);

  const refreshVolatile = useCallback(async () => {
    try {
      const apiBase = process.env.NEXT_PUBLIC_API_URL || "";
      const res = await fetch(`${apiBase}/api/stream/volatile`, { cache: "no-store" });
      if (res.ok) {
        const data: VolatileEvent[] = await res.json();
        const oldPrices = prevPrices.current;
        const newPrices = new Map<string, number>();
        for (const e of events) {
          newPrices.set(e.label, e.mid_price);
        }
        prevPrices.current = newPrices;
        setEvents(data.slice(0, MAX_ROWS));
      }
    } catch { /* ignore */ }
  }, [events]);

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
            setTotalTicks(totalRef.current);
          }
        } catch { /* ignore */ }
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

  useEffect(() => {
    const interval = setInterval(refreshVolatile, 3_000);
    return () => clearInterval(interval);
  }, [refreshVolatile]);

  return (
    <div className="glass rounded-xl overflow-hidden">
      {/* Header */}
      <div className="flex items-center justify-between px-5 py-3 border-b border-border/50">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2">
            <div className={`w-2 h-2 rounded-full ${connected ? "bg-accent-emerald animate-pulse" : "bg-accent-rose"}`} />
            <span className="text-xs font-medium text-text-muted">
              {connected ? "STREAMING" : "RECONNECTING"}
            </span>
          </div>
          <span className="text-xs text-text-faint font-mono tabular-nums">
            {totalTicks.toLocaleString()} ticks
          </span>
        </div>
        <div className="flex items-center gap-4 text-xs text-text-faint">
          <span className="font-mono tabular-nums">{ticksPerSec} ticks/s</span>
          <span className="font-mono">3s refresh</span>
        </div>
      </div>

      {/* Table */}
      {events.length === 0 ? (
        <div className="p-8 text-center text-text-muted text-sm">
          Waiting for live market data...
        </div>
      ) : (
        <table className="w-full text-xs">
          <thead>
            <tr className="border-b border-border/40 text-text-faint uppercase tracking-wider text-[10px]">
              <th className="text-left p-2.5 pl-5 w-8">#</th>
              <th className="text-left p-2.5">Market</th>
              <th className="text-right p-2.5">Mid Price</th>
              <th className="text-right p-2.5">High</th>
              <th className="text-right p-2.5">Low</th>
              <th className="text-right p-2.5">Range</th>
              <th className="text-right p-2.5">Ticks</th>
              <th className="text-right p-2.5 pr-5">Vol $</th>
            </tr>
          </thead>
          <tbody>
            {events.map((e, i) => {
              const prev = prevPrices.current.get(e.label) ?? null;
              return (
                <tr key={e.label}
                  className={`border-b border-border/20 transition-colors ${
                    i === 0 ? "bg-primary/5" : "hover:bg-bg-hover"
                  }`}
                >
                  <td className="p-2.5 pl-5 font-mono text-text-faint">{i + 1}</td>
                  <td className="p-2.5 text-text truncate max-w-[200px]" title={e.label}>
                    {e.label}
                  </td>
                  <td className="p-2.5 text-right">
                    <PriceCell price={e.mid_price} prev={prev} />
                  </td>
                  <td className="p-2.5 text-right font-mono text-accent-emerald/70">{e.high.toFixed(3)}</td>
                  <td className="p-2.5 text-right font-mono text-accent-rose/70">{e.low.toFixed(3)}</td>
                  <td className="p-2.5 text-right">
                    <span className={`font-mono ${e.spread > 0.01 ? "text-accent-amber" : "text-text-faint"}`}>
                      {(e.spread * 100).toFixed(1)}%
                    </span>
                  </td>
                  <td className="p-2.5 text-right font-mono text-text-muted">{e.tick_count}</td>
                  <td className="p-2.5 pr-5 text-right font-mono text-text-muted">
                    ${e.total_size >= 1000 ? `${(e.total_size / 1000).toFixed(1)}K` : e.total_size.toFixed(0)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </div>
  );
}
