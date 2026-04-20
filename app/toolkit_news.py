"""
News Editor / Journalist Toolkit

Answers:
  - What moved overnight? (morning briefing)
  - What narrative is trending? (thematic clustering)
  - Auto-generate story briefs with historical context
  - Breaking signal detection (sub-hour movers)
  - Cross-reference related markets
  - Volume attention trends
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from data_layer import (
    fetch_market_meta, fetch_price_histories, build_price_matrix,
    take_snapshot, append_snapshot, load_snapshots,
    classify, _session, GAMMA, CLOB,
)


def morning_briefing(meta: pd.DataFrame, min_vol: float = 10_000, min_move: float = 0.03) -> pd.DataFrame:
    """Identify overnight movers for the morning editorial meeting."""
    mask = (meta["volume_24h"] >= min_vol) & (meta["change_1d"].abs() >= min_move)
    movers = meta[mask].copy()
    movers["abs_change"] = movers["change_1d"].abs()
    movers = movers.sort_values("abs_change", ascending=False)
    return movers


def narrative_clusters(meta: pd.DataFrame, min_vol: float = 10_000, min_move: float = 0.02) -> list[dict]:
    """Group movers by event to identify trending narratives."""
    mask = (meta["volume_24h"] >= min_vol) & (meta["change_1d"].abs() >= min_move)
    movers = meta[mask].copy()

    clusters = defaultdict(lambda: {
        "title": "", "category": "", "markets": [],
        "total_vol": 0.0, "max_abs_move": 0.0,
    })
    for _, r in movers.iterrows():
        key = r["event_slug"]
        c = clusters[key]
        c["title"] = r["event_title"] or r["question"][:40]
        c["category"] = r["category"]
        c["total_vol"] += r["volume_24h"]
        c["max_abs_move"] = max(c["max_abs_move"], abs(r["change_1d"]))
        c["markets"].append({
            "question": r["question"],
            "price": r["yes_price"],
            "change": r["change_1d"],
            "volume": r["volume_24h"],
        })

    result = sorted(clusters.values(), key=lambda x: -x["total_vol"])
    return result


def breaking_signals(meta: pd.DataFrame, min_move_1h: float = 0.05) -> pd.DataFrame:
    """Detect sub-hour movers (potential breaking news signals).
    Falls back to 1d change scaled by 1/6 when 1h data is missing."""
    df = meta.copy()
    df["effective_1h"] = df["change_1h"].fillna(0)
    no_1h = df["effective_1h"].abs() < 0.001
    df.loc[no_1h, "effective_1h"] = df.loc[no_1h, "change_1d"] / 6.0
    mask = df["effective_1h"].abs() >= min_move_1h
    signals = df[mask].copy()
    signals["abs_1h"] = signals["effective_1h"].abs()
    signals = signals.sort_values("abs_1h", ascending=False)
    return signals


def _resolve_slug(meta: pd.DataFrame, event_slug: str) -> pd.DataFrame:
    """Find markets for a slug, falling back to substring match."""
    exact = meta[meta["event_slug"] == event_slug]
    if not exact.empty:
        return exact
    partial = meta[meta["event_slug"].str.contains(event_slug, case=False, na=False)]
    if not partial.empty:
        return partial
    partial = meta[meta["question"].str.contains(event_slug.replace("-", " "), case=False, na=False)]
    return partial


def cross_reference(meta: pd.DataFrame, event_slug: str) -> pd.DataFrame:
    """Find markets related to a given event (same category, correlated themes)."""
    target = _resolve_slug(meta, event_slug)
    if target.empty:
        return pd.DataFrame()

    matched_slug = target.iloc[0]["event_slug"]
    cat = target.iloc[0]["category"]
    title_words = set(target.iloc[0]["event_title"].lower().split())
    stop_words = {"the", "a", "of", "in", "on", "by", "to", "and", "or", "will", "be", "is", "at"}
    title_words -= stop_words

    def relevance(row):
        score = 0.0
        if row["category"] == cat:
            score += 1.0
        row_words = set(row["event_title"].lower().split()) - stop_words
        overlap = len(title_words & row_words) / max(len(title_words), 1)
        score += overlap * 2
        if row["event_slug"] == matched_slug:
            score = -1
        return score

    meta = meta.copy()
    meta["relevance"] = meta.apply(relevance, axis=1)
    related = meta[meta["relevance"] > 0].sort_values("relevance", ascending=False)
    return related.drop_duplicates(subset=["event_slug"]).head(15)


def generate_story_brief(
    meta: pd.DataFrame,
    event_slug: str,
    histories: dict[str, pd.DataFrame] | None = None,
) -> str:
    """Generate an analyst-ready story brief for a narrative."""
    event_markets = _resolve_slug(meta, event_slug)
    if event_markets.empty:
        return "No data found for this event."

    title = event_markets.iloc[0]["event_title"]
    cat = event_markets.iloc[0]["category"]
    end_date = event_markets.iloc[0]["end_date"]
    total_vol = event_markets["volume_24h"].sum()
    total_liq = event_markets["liquidity"].sum()

    top = event_markets.sort_values("volume_24h", ascending=False)

    lines = [
        f"# {title}",
        f"_Category: {cat} | 24h Volume: ${total_vol:,.0f} | Liquidity: ${total_liq:,.0f}_\n",
    ]

    if end_date:
        try:
            end_str = str(end_date).replace("Z", "+00:00")
            end_dt = datetime.fromisoformat(end_str)
            if end_dt.tzinfo is None:
                end_dt = end_dt.replace(tzinfo=timezone.utc)
            delta = end_dt - datetime.now(timezone.utc)
            if delta.total_seconds() > 0:
                days = delta.days
                lines.append(f"**Resolution in {days} days** ({str(end_date)[:10]})\n")
        except Exception:
            pass

    lines.append("## Current Odds\n")
    lines.append("| Outcome | Probability | 24h Change | Volume |")
    lines.append("|---------|-------------|------------|--------|")
    for _, r in top.head(10).iterrows():
        p = f"{r['yes_price']:.1%}" if r["yes_price"] else "?"
        d = f"{r['change_1d']:+.1%}" if r["change_1d"] else "—"
        lines.append(f"| {r['question'][:50]} | {p} | {d} | ${r['volume_24h']:,.0f} |")

    biggest_mover = top.loc[top["change_1d"].abs().idxmax()] if not top["change_1d"].isna().all() else None
    if biggest_mover is not None and abs(biggest_mover["change_1d"]) > 0:
        direction = "up" if biggest_mover["change_1d"] > 0 else "down"
        lines.append(f"\n## Key Takeaway\n")
        lines.append(
            f"Markets are pricing **{title}** with the biggest move in "
            f"**{biggest_mover['question'][:50]}**, which moved "
            f"**{biggest_mover['change_1d']:+.1%}** ({direction}) to "
            f"**{biggest_mover['yes_price']:.0%}** probability. "
            f"Total 24h trading volume across all outcomes is "
            f"**${total_vol:,.0f}**."
        )

    if histories:
        lines.append("\n## Price History Available\n")
        for label, df in list(histories.items())[:5]:
            if not df.empty:
                start_p = df["price"].iloc[0]
                end_p = df["price"].iloc[-1]
                days_span = (df["timestamp"].iloc[-1] - df["timestamp"].iloc[0]).days
                lines.append(f"- **{label}**: {start_p:.1%} → {end_p:.1%} over {days_span} days")

    related = cross_reference(meta, event_slug)
    if not related.empty:
        lines.append("\n## Related Markets\n")
        for _, r in related.head(5).iterrows():
            lines.append(f"- [{r['category']}] {r['event_title'][:55]} (${r['event_volume_24h']:,.0f} vol)")

    return "\n".join(lines) + "\n"


def attention_tracker(meta: pd.DataFrame) -> pd.DataFrame:
    """Analyze where trading attention is concentrated by category and event."""
    by_cat = meta.groupby("category").agg(
        events=("event_slug", "nunique"),
        markets=("condition_id", "count"),
        volume_24h=("volume_24h", "sum"),
        liquidity=("liquidity", "sum"),
        avg_move=("change_1d", lambda x: x.abs().mean()),
    ).sort_values("volume_24h", ascending=False)

    by_cat["vol_share"] = by_cat["volume_24h"] / by_cat["volume_24h"].sum()
    return by_cat


def run(output_dir: str = ".") -> str:
    """Full news editor workflow."""
    print("=" * 78)
    print("  NEWS EDITOR — DAILY BRIEFING")
    print("=" * 78)

    print("\n  Fetching market data...", end=" ", flush=True)
    meta = fetch_market_meta(2000)
    print(f"{len(meta)} markets")

    # Take and store a snapshot for trend tracking
    snap = take_snapshot(meta)
    append_snapshot(snap)
    print(f"  Snapshot saved ({len(snap)} markets)")

    # Morning briefing
    movers = morning_briefing(meta)
    print(f"\n  OVERNIGHT MOVERS ({len(movers)} markets with >3% move, >$10K vol):\n")
    for _, r in movers.head(12).iterrows():
        arrow = "↑" if r["change_1d"] > 0 else "↓"
        p = f"{r['yes_price']:.0%}" if r["yes_price"] else "?"
        print(f"    {arrow} {r['change_1d']:+6.1%} → {p:>4s}  "
              f"${r['volume_24h']:>10,.0f}  {r['question'][:50]}")

    # Narrative clusters
    clusters = narrative_clusters(meta)
    print(f"\n  TRENDING NARRATIVES ({len(clusters)} moving stories):\n")
    for c in clusters[:8]:
        n = len(c["markets"])
        lead = max(c["markets"], key=lambda m: abs(m["change"]))
        print(f"    [{c['category']:12s}] ${c['total_vol']:>12,.0f}  {c['title'][:45]}")
        print(f"      {n} outcomes moving | lead: {lead['question'][:40]} ({lead['change']:+.1%})")

    # Breaking signals
    breaking = breaking_signals(meta)
    print(f"\n  BREAKING SIGNALS ({len(breaking)} markets moved >5% in last hour):\n")
    for _, r in breaking.head(8).iterrows():
        print(f"    ⚡ {r['change_1h']:+.1%} (1h)  {r['change_1d']:+.1%} (1d)  {r['question'][:50]}")

    # Attention
    attn = attention_tracker(meta)
    print(f"\n  ATTENTION DISTRIBUTION:\n")
    for cat, r in attn.iterrows():
        bar = "█" * int(r["vol_share"] * 40)
        print(f"    {cat:12s} {r['vol_share']:5.1%} {bar}  ${r['volume_24h']:>12,.0f}")

    # Generate story brief for top narrative
    if clusters:
        top_slug = meta[meta["event_title"] == clusters[0]["title"]].iloc[0]["event_slug"] \
            if not meta[meta["event_title"] == clusters[0]["title"]].empty else ""
        if top_slug:
            brief = generate_story_brief(meta, top_slug)
            path = f"{output_dir}/story_brief.md"
            Path(path).write_text(brief)
            print(f"\n  Story brief → {path}")

    return "done"


if __name__ == "__main__":
    run()
