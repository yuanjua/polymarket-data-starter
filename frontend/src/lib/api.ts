const API_SERVER = process.env.API_URL || process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const API_CLIENT = process.env.NEXT_PUBLIC_API_URL || "";

async function fetcher<T>(path: string): Promise<T> {
  const base = typeof window === "undefined" ? API_SERVER : API_CLIENT;
  const url = base ? `${base}${path}` : path;
  const res = await fetch(url, { next: { revalidate: 120 } });
  if (!res.ok) throw new Error(`API ${path}: ${res.status}`);
  return res.json();
}

async function safeFetch<T>(path: string, fallback: T): Promise<T> {
  try {
    return await fetcher<T>(path);
  } catch {
    return fallback;
  }
}

export interface Pulse {
  total_markets: number;
  total_volume_24h: number;
  total_liquidity: number;
  median_probability: number;
  competitive_markets: number;
  avg_spread: number;
  categories: number;
  events: number;
}

export interface Market {
  condition_id: string;
  question: string;
  slug: string;
  yes_price: number;
  no_price: number;
  volume_24h: number;
  volume_total: number;
  liquidity: number;
  spread: number;
  change_1d: number;
  change_1h: number;
  change_1w: number;
  change_1m: number;
  event_slug: string;
  event_title: string;
  category: string;
  end_date: string;
  image: string;
}

export interface Mover {
  question: string;
  category: string;
  yes_price: number;
  change_1d: number;
  volume_24h: number;
  image: string;
  event_title: string;
}

export interface TopEvent {
  event_title: string;
  volume_24h: number;
  market_count: number;
  category: string;
}

export interface UncertainMarket {
  question: string;
  yes_price: number;
  volume_24h: number;
  category: string;
  change_1d: number;
}

export interface BriefingItem {
  question: string;
  category: string;
  yes_price: number;
  change_1d: number;
  abs_change: number;
  volume_24h: number;
  event_title: string;
  image: string;
}

export interface Narrative {
  title: string;
  category: string;
  markets: { question: string; price: number; change: number; volume: number }[];
  total_vol: number;
  max_abs_move: number;
}

export interface Signal {
  question: string;
  category: string;
  effective_1h: number;
  change_1d: number;
  yes_price: number;
  volume_24h: number;
  event_title: string;
}

export interface Attention {
  category: string;
  events: number;
  markets: number;
  volume_24h: number;
  liquidity: number;
  avg_move: number;
  vol_share: number;
}

export interface FlaggedMarket {
  question: string;
  category: string;
  flags: string;
  change_1d: number;
  change_1h: number;
  volume_24h: number;
  liquidity: number;
  move_vol_ratio: number;
  spread: number;
}

export interface PreResolution {
  question: string;
  category: string;
  hours_until_resolution: number;
  change_1d: number;
  volume_24h: number;
  liquidity: number;
  yes_price: number;
}

export interface ResolvedMarket {
  question: string;
  end_date: string;
  resolution_source: string;
  final_price: number | null;
  volume_total: number;
  liquidity: number;
  slug: string;
}

export interface RegStats {
  flagged_total: number;
  extreme_moves: number;
  low_vol_anomalies: number;
  hour_spikes: number;
  pre_resolution_count: number;
}

export interface LiveTick {
  ts: string;
  type: string;
  asset_id: string;
  market: string;
  price: number | null;
  size: number | null;
  side: string | null;
  label: string;
}

export interface VolatileEvent {
  label: string;
  mid_price: number;
  high: number;
  low: number;
  spread: number;
  tick_count: number;
  trades: number;
  total_size: number;
}

const emptyRegStats: RegStats = { flagged_total: 0, extreme_moves: 0, low_vol_anomalies: 0, hour_spikes: 0, pre_resolution_count: 0 };

export const api = {
  pulse: () => fetcher<Pulse>("/api/markets/pulse"),
  markets: (n = 200) => safeFetch<Market[]>(`/api/markets?limit=${n}`, []),
  movers: (n = 10) => safeFetch<{ gainers: Mover[]; losers: Mover[] }>(`/api/markets/movers?limit=${n}`, { gainers: [], losers: [] }),
  topEvents: (n = 15) => safeFetch<TopEvent[]>(`/api/markets/events?limit=${n}`, []),
  uncertain: (n = 12) => safeFetch<UncertainMarket[]>(`/api/markets/uncertain?limit=${n}`, []),

  briefing: () => safeFetch<BriefingItem[]>("/api/news/briefing", []),
  narratives: () => safeFetch<Narrative[]>("/api/news/narratives", []),
  signals: () => safeFetch<Signal[]>("/api/news/signals", []),
  attention: () => safeFetch<Attention[]>("/api/news/attention", []),

  surveillance: () => safeFetch<FlaggedMarket[]>("/api/regulator/surveillance", []),
  preResolution: () => safeFetch<PreResolution[]>(`/api/regulator/pre-resolution`, []),
  resolved: () => safeFetch<ResolvedMarket[]>("/api/regulator/resolved", []),
  regStats: () => safeFetch<RegStats>("/api/regulator/stats", emptyRegStats),

  streamSnapshot: () => safeFetch<LiveTick[]>("/api/stream/snapshot", []),
  volatile: () => safeFetch<VolatileEvent[]>("/api/stream/volatile", []),
};
