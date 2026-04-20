"""
Regulator / Compliance Analyst Toolkit

Answers:
  - Which markets show manipulation signals?
  - Where are suspicious move-to-volume ratios?
  - What resolved recently and how?
  - Anomaly scoring across all markets
  - Structured compliance report generation
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from data_layer import (
    fetch_market_meta, fetch_price_histories, build_price_matrix,
    take_snapshot, load_snapshots, classify, _session, GAMMA, CLOB,
)


def surveillance_scan(meta: pd.DataFrame) -> pd.DataFrame:
    """Score every market for manipulation risk. Returns markets with anomaly flags."""
    df = meta.copy()

    df["move_vol_ratio"] = df.apply(
        lambda r: abs(r["change_1d"]) / max(r["volume_24h"], 1) * 1e6, axis=1
    )

    df["flags"] = ""
    flags_list = []
    for _, r in df.iterrows():
        f = []
        if abs(r["change_1d"]) >= 0.10 and r["volume_24h"] < 10_000:
            f.append("LARGE_MOVE_LOW_VOL")
        if abs(r["change_1d"]) >= 0.30:
            f.append("EXTREME_MOVE")
        if r["spread"] >= 0.05 and r["volume_24h"] > 50_000:
            f.append("WIDE_SPREAD_HIGH_VOL")
        if r["liquidity"] > 0 and r["volume_24h"] > r["liquidity"] * 3:
            f.append("VOL_EXCEEDS_LIQUIDITY")
        if abs(r["change_1h"]) >= 0.10:
            f.append("HOUR_SPIKE")
        flags_list.append("|".join(f))

    df["flags"] = flags_list
    flagged = df[df["flags"] != ""].sort_values("move_vol_ratio", ascending=False)
    return flagged


def fetch_recently_resolved(n: int = 50) -> pd.DataFrame:
    """Get recently resolved markets for audit trail."""
    r = _session.get(f"{GAMMA}/markets", params={
        "closed": "true", "limit": min(n, 500),
        "order": "updatedAt", "ascending": "false",
    }, timeout=20)
    r.raise_for_status()
    raw = r.json()

    rows = []
    for m in raw:
        prices = json.loads(m.get("outcomePrices") or "[]")
        rows.append({
            "question": m.get("question", ""),
            "end_date": m.get("endDateIso", ""),
            "resolution_source": m.get("resolutionSource", ""),
            "final_price": float(prices[0]) if prices else None,
            "volume_total": float(m.get("volume") or 0),
            "liquidity": float(m.get("liquidity") or 0),
            "slug": m.get("slug", ""),
        })
    return pd.DataFrame(rows)


def pre_resolution_analysis(
    meta: pd.DataFrame,
    hours_threshold: int = 168,
    min_move: float = 0.02,
) -> pd.DataFrame:
    """Find markets about to resolve (within N hours) that had large recent moves.
    Defaults to 7-day window with 2% move threshold."""
    now = datetime.now(timezone.utc)
    upcoming = []
    for _, r in meta.iterrows():
        end = r["end_date"]
        if not end or str(end).strip() == "":
            continue
        try:
            end_str = str(end).replace("Z", "+00:00")
            end_dt = datetime.fromisoformat(end_str)
            if end_dt.tzinfo is None:
                end_dt = end_dt.replace(tzinfo=timezone.utc)
            hours_left = (end_dt - now).total_seconds() / 3600
            if 0 < hours_left < hours_threshold and abs(r["change_1d"]) >= min_move:
                upcoming.append({
                    **r.to_dict(),
                    "hours_until_resolution": round(hours_left, 1),
                })
        except Exception:
            continue
    return pd.DataFrame(upcoming).sort_values("hours_until_resolution") if upcoming else pd.DataFrame()


def generate_compliance_report(
    flagged: pd.DataFrame,
    resolved: pd.DataFrame,
    pre_res: pd.DataFrame,
    output_path: str | None = None,
) -> str:
    """Generate a structured compliance report in markdown."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "# Compliance Surveillance Report",
        f"_Generated: {now}_\n",
        f"## Executive Summary",
        f"- **{len(flagged)}** markets flagged for anomalous activity",
        f"- **{len(resolved)}** recently resolved markets reviewed",
        f"- **{len(pre_res)}** markets approaching resolution with recent price moves\n",
    ]

    if not flagged.empty:
        lines.append("## Flagged Markets\n")
        lines.append("| Market | Flags | 1d Change | Volume | Liquidity | Move/Vol Ratio |")
        lines.append("|--------|-------|-----------|--------|-----------|----------------|")
        for _, r in flagged.head(30).iterrows():
            lines.append(
                f"| {r['question'][:50]} | `{r['flags']}` | "
                f"{r['change_1d']:+.1%} | ${r['volume_24h']:,.0f} | "
                f"${r['liquidity']:,.0f} | {r['move_vol_ratio']:.1f} |"
            )

    if not pre_res.empty:
        lines.append("\n## Pre-Resolution Alerts\n")
        lines.append("Markets approaching resolution with significant price moves:\n")
        lines.append("| Market | Hours Left | 1d Change | Volume |")
        lines.append("|--------|-----------|-----------|--------|")
        for _, r in pre_res.head(20).iterrows():
            lines.append(
                f"| {r['question'][:55]} | {r['hours_until_resolution']:.0f}h | "
                f"{r['change_1d']:+.1%} | ${r['volume_24h']:,.0f} |"
            )

    if not resolved.empty:
        lines.append("\n## Recently Resolved (Audit Trail)\n")
        lines.append("| Market | Resolution Source | Final Price | Total Volume |")
        lines.append("|--------|-------------------|-------------|--------------|")
        for _, r in resolved.head(20).iterrows():
            fp = f"{r['final_price']:.0%}" if r["final_price"] is not None else "?"
            lines.append(
                f"| {r['question'][:50]} | {str(r['resolution_source'])[:30]} | "
                f"{fp} | ${r['volume_total']:,.0f} |"
            )

    report = "\n".join(lines) + "\n"
    if output_path:
        Path(output_path).write_text(report)
    return report


def run(output_dir: str = ".") -> str:
    """Full regulator workflow."""
    print("=" * 78)
    print("  REGULATOR COMPLIANCE SCAN")
    print("=" * 78)

    print("\n  Fetching market data...", end=" ", flush=True)
    meta = fetch_market_meta(2000)
    print(f"{len(meta)} markets")

    print("  Running surveillance scan...", end=" ", flush=True)
    flagged = surveillance_scan(meta)
    print(f"{len(flagged)} flagged")

    print("  Checking recently resolved...", end=" ", flush=True)
    resolved = fetch_recently_resolved(50)
    print(f"{len(resolved)} resolved")

    print("  Checking pre-resolution alerts...", end=" ", flush=True)
    pre_res = pre_resolution_analysis(meta)
    print(f"{len(pre_res)} upcoming")

    # Summary to stdout
    if not flagged.empty:
        print(f"\n  TOP FLAGGED MARKETS:")
        for _, r in flagged.head(10).iterrows():
            print(f"    [{r['flags'][:30]:30s}] {r['change_1d']:+.1%}  "
                  f"Vol=${r['volume_24h']:>10,.0f}  {r['question'][:45]}")

    if not pre_res.empty:
        print(f"\n  PRE-RESOLUTION ALERTS (resolving within 48h, moved >3%):")
        for _, r in pre_res.head(8).iterrows():
            print(f"    [{r['hours_until_resolution']:5.0f}h left] "
                  f"{r['change_1d']:+.1%}  {r['question'][:50]}")

    path = f"{output_dir}/compliance_report.md"
    report = generate_compliance_report(flagged, resolved, pre_res, path)
    print(f"\n  Report → {path}")
    return report


if __name__ == "__main__":
    run()
