export const dynamic = "force-dynamic";

import { api } from "@/lib/api";
import { fmtUsd, fmtPct, fmtNum } from "@/lib/format";
import KPICard from "@/components/KPICard";
import Section from "@/components/Section";
import Badge from "@/components/Badge";
import MoversChart from "./MoversChart";
import EventTreemap from "./EventTreemap";
import UncertainChart from "./UncertainChart";
import ProbDistChart from "./ProbDistChart";
import VolatilityScatter from "./VolatilityScatter";
import LiquidityDepth from "./LiquidityDepth";

export default async function MarketOverview() {
  const [pulse, movers, events, uncertain, markets, flagged] = await Promise.all([
    api.pulse(),
    api.movers(8),
    api.topEvents(12),
    api.uncertain(12),
    api.markets(500),
    api.surveillance(),
  ]);

  const probBuckets = [
    { range: "0-10%", count: 0 }, { range: "10-20%", count: 0 },
    { range: "20-30%", count: 0 }, { range: "30-40%", count: 0 },
    { range: "40-50%", count: 0 }, { range: "50-60%", count: 0 },
    { range: "60-70%", count: 0 }, { range: "70-80%", count: 0 },
    { range: "80-90%", count: 0 }, { range: "90-100%", count: 0 },
  ];
  for (const m of markets) {
    const idx = Math.min(Math.floor(m.yes_price * 10), 9);
    if (idx >= 0 && idx < 10) probBuckets[idx].count += 1;
  }

  return (
    <div className="max-w-7xl mx-auto">
      <div className="mb-6">
        <h1 className="text-2xl font-bold">Market Overview</h1>
        <p className="text-text-muted text-sm mt-1">
          Live snapshot across {fmtNum(pulse.total_markets)} active prediction markets
        </p>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-8">
        <KPICard label="Markets" value={fmtNum(pulse.total_markets)} accent="#6366f1" />
        <KPICard label="24h Volume" value={fmtUsd(pulse.total_volume_24h)} accent="#22d3ee" />
        <KPICard label="Liquidity" value={fmtUsd(pulse.total_liquidity)} accent="#34d399" />
        <KPICard label="Competitive" value={fmtNum(pulse.competitive_markets)}
          delta={`Median prob: ${fmtPct(pulse.median_probability)}`} accent="#fbbf24" />
      </div>

      <Section title="Biggest Movers" subtitle="Top gainers and losers in the last 24 hours">
        <MoversChart gainers={movers.gainers} losers={movers.losers} />
      </Section>

      <Section title="Probability Distribution" subtitle="How market odds are distributed">
        <ProbDistChart data={probBuckets} />
      </Section>

      <Section title="Volatility vs Volume" subtitle="Move magnitude vs trading volume — outliers may indicate unusual activity">
        <VolatilityScatter data={flagged} />
      </Section>

      <Section title="Top Events" subtitle="Highest-volume events by trading activity">
        <EventTreemap data={events} />
      </Section>

      <Section title="Liquidity Depth" subtitle="Volume vs available liquidity — points above the line indicate high turnover">
        <LiquidityDepth data={markets} />
      </Section>

      <Section title="Most Uncertain Markets" subtitle="Closest to 50/50 — maximum information value">
        <UncertainChart data={uncertain} />
      </Section>

      <Section title="Market Rankings" subtitle="Top markets by 24-hour volume">
        <div className="glass rounded-xl overflow-hidden">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border text-text-muted text-xs uppercase tracking-wider">
                <th className="text-left p-3 pl-5">Market</th>
                <th className="text-left p-3">Category</th>
                <th className="text-right p-3">Prob</th>
                <th className="text-right p-3">24h Δ</th>
                <th className="text-right p-3 pr-5">Volume</th>
              </tr>
            </thead>
            <tbody>
              {markets.slice(0, 25).map((m, i) => (
                <tr key={m.condition_id || i} className="border-b border-border/50 hover:bg-bg-hover transition-colors">
                  <td className="p-3 pl-5 max-w-xs truncate font-medium text-text">{m.question?.substring(0, 65)}</td>
                  <td className="p-3"><Badge text={m.category} color="primary" /></td>
                  <td className="p-3 text-right font-mono">{fmtPct(m.yes_price)}</td>
                  <td className={`p-3 text-right font-mono ${
                    m.change_1d > 0 ? "text-accent-emerald" : m.change_1d < 0 ? "text-accent-rose" : "text-text-muted"
                  }`}>{fmtPct(m.change_1d, true)}</td>
                  <td className="p-3 pr-5 text-right font-mono">{fmtUsd(m.volume_24h)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>
    </div>
  );
}
