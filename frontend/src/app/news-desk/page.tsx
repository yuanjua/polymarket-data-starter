export const dynamic = "force-dynamic";

import { api } from "@/lib/api";
import { fmtUsd, fmtPct, fmtNum } from "@/lib/format";
import KPICard from "@/components/KPICard";
import Section from "@/components/Section";
import Badge from "@/components/Badge";
import AttentionChart from "./AttentionChart";
import SignalsChart from "./SignalsChart";
import VolatileLeaderboard from "./VolatileLeaderboard";
import PreResChart from "./PreResChart";

const catColors: Record<string, "primary" | "cyan" | "emerald" | "amber" | "rose" | "purple"> = {
  Sports: "cyan",
  Politics: "rose",
  Crypto: "amber",
  Finance: "emerald",
  Tech: "purple",
  Geopolitics: "rose",
  Culture: "primary",
};

export default async function NewsDesk() {
  const [briefing, narratives, signals, attention, preRes, volatile] = await Promise.all([
    api.briefing(),
    api.narratives(),
    api.signals(),
    api.attention(),
    api.preResolution(),
    api.volatile(),
  ]);

  const totalVol = briefing.reduce((s, b) => s + b.volume_24h, 0);

  return (
    <div className="max-w-7xl mx-auto">
      <div className="mb-6">
        <h1 className="text-2xl font-bold">News Desk</h1>
        <p className="text-text-muted text-sm mt-1">
          Editorial intelligence — live streaming, breaking signals, narrative clusters
        </p>
      </div>

      {/* KPIs */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-8">
        <KPICard label="Overnight Movers" value={fmtNum(briefing.length)} accent="#22d3ee" />
        <KPICard label="Mover Volume" value={fmtUsd(totalVol)} accent="#6366f1" />
        <KPICard label="Active Narratives" value={fmtNum(narratives.length)} accent="#fbbf24" />
        <KPICard label="Breaking Signals" value={fmtNum(signals.length)} accent="#f43f5e" />
      </div>

      {/* Current Activities — real-time volatile events with mid-price streaming */}
      <Section
        title="Current Activities"
        subtitle="Most volatile events ranked by tick frequency — mid-prices stream every 3 seconds"
      >
        <VolatileLeaderboard initial={volatile} />
      </Section>

      {/* Narratives */}
      <Section title="Trending Narratives" subtitle="Event clusters driving market movement">
        <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-4">
          {narratives.slice(0, 9).map((n, i) => (
            <div key={i} className="glass rounded-xl p-5 hover:glow-cyan transition-shadow duration-300">
              <div className="flex items-center justify-between mb-3">
                <Badge text={n.category} color={catColors[n.category] || "primary"} />
                <span className="text-xs text-text-faint">{n.markets.length} outcomes</span>
              </div>
              <h3 className="text-sm font-semibold text-text mb-2 line-clamp-2">{n.title}</h3>
              <div className="flex items-center gap-4 text-xs text-text-muted">
                <span>{fmtUsd(n.total_vol)} vol</span>
                <span className={n.max_abs_move > 0.05 ? "text-accent-amber" : ""}>
                  Max move: {fmtPct(n.max_abs_move)}
                </span>
              </div>
              <div className="mt-3 space-y-1.5">
                {n.markets.slice(0, 3).map((m, j) => (
                  <div key={j} className="flex items-center justify-between text-xs">
                    <span className="text-text-muted truncate mr-2">{m.question?.substring(0, 40)}</span>
                    <span
                      className={`font-mono flex-shrink-0 ${
                        m.change > 0 ? "text-accent-emerald" : m.change < 0 ? "text-accent-rose" : "text-text-faint"
                      }`}
                    >
                      {fmtPct(m.change, true)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </Section>

      {/* Breaking Signals (sub-hour) */}
      <Section title="Breaking Signals" subtitle="Markets with significant sub-hour moves">
        <SignalsChart data={signals} />
      </Section>

      {/* Pre-Resolution Countdown */}
      <Section title="Expiring Markets" subtitle="Markets approaching resolution with recent price moves — time-sensitive intelligence">
        <PreResChart data={preRes} />
      </Section>

      {/* Morning Briefing Table */}
      <Section title="Morning Briefing" subtitle="Biggest overnight movers (>3% change, >$10K volume)">
        <div className="glass rounded-xl overflow-hidden">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border text-text-muted text-xs uppercase tracking-wider">
                <th className="text-left p-3 pl-5">Market</th>
                <th className="text-left p-3">Category</th>
                <th className="text-right p-3">Prob</th>
                <th className="text-right p-3">Change</th>
                <th className="text-right p-3 pr-5">Volume</th>
              </tr>
            </thead>
            <tbody>
              {briefing.slice(0, 15).map((b, i) => (
                <tr key={i} className="border-b border-border/50 hover:bg-bg-hover transition-colors">
                  <td className="p-3 pl-5 max-w-xs truncate">{b.question?.substring(0, 60)}</td>
                  <td className="p-3">
                    <Badge text={b.category} color={catColors[b.category] || "primary"} />
                  </td>
                  <td className="p-3 text-right font-mono">{fmtPct(b.yes_price)}</td>
                  <td
                    className={`p-3 text-right font-mono ${
                      b.change_1d > 0 ? "text-accent-emerald" : "text-accent-rose"
                    }`}
                  >
                    {fmtPct(b.change_1d, true)}
                  </td>
                  <td className="p-3 pr-5 text-right font-mono">{fmtUsd(b.volume_24h)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>

      {/* Attention Distribution */}
      <Section title="Attention Tracker" subtitle="Where trading attention is concentrated by category">
        <AttentionChart data={attention} />
      </Section>
    </div>
  );
}
