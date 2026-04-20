export const dynamic = "force-dynamic";

import Link from "next/link";
import { api } from "@/lib/api";
import { fmtUsd, fmtNum, fmtPct } from "@/lib/format";
import KPICard from "@/components/KPICard";
import { Activity, Newspaper } from "lucide-react";

const roles = [
  {
    href: "/market-overview",
    icon: Activity,
    title: "Market Overview",
    desc: "Live probabilities, movers, volatility scatter, liquidity depth, and rankings across 2000+ prediction markets.",
    accent: "#6366f1",
  },
  {
    href: "/news-desk",
    icon: Newspaper,
    title: "News Desk",
    desc: "1-second live stream, breaking signals, narrative clusters, expiring markets, and attention tracking.",
    accent: "#22d3ee",
  },
];

export default async function Home() {
  const pulse = await api.pulse();

  return (
    <div className="max-w-6xl mx-auto">
      <div className="relative mb-10 rounded-2xl overflow-hidden glass p-10">
        <div className="absolute inset-0 bg-gradient-to-br from-primary/20 via-transparent to-accent-cyan/10 pointer-events-none" />
        <div className="relative">
          <h1 className="text-4xl font-bold tracking-tight mb-2">
            Polymarket{" "}
            <span className="bg-gradient-to-r from-primary-light to-accent-cyan bg-clip-text text-transparent">
              Insights
            </span>
          </h1>
          <p className="text-text-muted text-lg max-w-xl">
            Enterprise data engineering pipeline for the world&apos;s largest prediction market.
            Real-time streaming across {fmtNum(pulse.total_markets)} markets.
          </p>
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-10">
        <KPICard label="24h Volume" value={fmtUsd(pulse.total_volume_24h)} accent="#6366f1" />
        <KPICard label="Total Liquidity" value={fmtUsd(pulse.total_liquidity)} accent="#22d3ee" />
        <KPICard label="Competitive" value={fmtNum(pulse.competitive_markets)} delta="Markets with 20-80% odds" accent="#34d399" />
        <KPICard label="Avg Spread" value={fmtPct(pulse.avg_spread)}
          delta={`${pulse.categories} categories`} accent="#fbbf24" />
      </div>

      <h2 className="text-lg font-semibold mb-4">Choose Your Desk</h2>
      <div className="grid md:grid-cols-3 gap-4">
        {roles.map((r) => (
          <Link key={r.href} href={r.href}>
            <div className="glass rounded-xl p-6 h-full group hover:glow-primary transition-all duration-300 cursor-pointer relative overflow-hidden">
              <div className="absolute top-0 left-0 w-full h-[2px]"
                style={{ background: `linear-gradient(90deg, ${r.accent}, transparent)` }} />
              <div className="flex items-center gap-3 mb-3">
                <div className="w-10 h-10 rounded-lg flex items-center justify-center"
                  style={{ background: `${r.accent}20` }}>
                  <r.icon className="w-5 h-5" style={{ color: r.accent }} />
                </div>
                <h3 className="font-semibold text-text group-hover:text-primary-light transition-colors">{r.title}</h3>
              </div>
              <p className="text-sm text-text-muted leading-relaxed">{r.desc}</p>
            </div>
          </Link>
        ))}
      </div>
    </div>
  );
}
