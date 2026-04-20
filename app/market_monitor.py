#!/usr/bin/env python3
"""
Full-Market Monitor — covers all active Polymarket events across every category.

Produces analyst-grade stdout + markdown reports with:
  - Category breakdown (Sports, Politics, Geopolitics, Crypto, Culture, …)
  - Top events per category with leading outcomes
  - Cross-category movers and alert system
  - Data quality summary
  - Statistical highlights (concentration, liquidity, contested bets)

Usage:
    python market_monitor.py                     # single snapshot
    python market_monitor.py --watch             # continuous (60s default)
    python market_monitor.py --report report.md  # write markdown
"""
from __future__ import annotations

import argparse
import json
import re
import time
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

import requests
from tabulate import tabulate

GAMMA_API = "https://gamma-api.polymarket.com"

session = requests.Session()
session.headers.update({"Accept": "application/json"})


# ── Classification ────────────────────────────────────────────────────

CATEGORY_RULES: list[tuple[str, list[str]]] = [
    ("Sports", [
        "nba", "nfl", "mlb", "nhl", "soccer", "football", "basketball",
        "la liga", "premier league", "champions league", "fifa", "world cup",
        "masters", "golf", "tennis", "ufc", "mma", "boxing", "f1 ", "formula",
        "grand prix", "pga", "ryder cup", "wimbledon", "serie a", "bundesliga",
        "ligue 1", "carabao", "europa league", "copa ", "epl", "mls",
        "stanley cup", "super bowl", "concacaf", "afc ", "ballon d'or",
        "cricket", "ipl", "t20", " fc ", "wrexham", "relegat",
        "top goalscorer", "top 4 finish", "mvp", "rookie of the year",
        "6th man", "dpoy", "cy young", "heisman", "ncaa", "süper lig",
    ]),
    ("Esports", [
        "lol:", "league of legends", "dota", "cs2", "csgo", "valorant",
        "lpl playoffs", "lck playoffs", " lec ", "esport",
    ]),
    ("Culture", [
        "elon", "musk", "tweet", "tiktok", "youtube", "twitter",
        "influencer", "oscar", "grammy", "emmy", "super bowl ad",
        "taylor swift", "kanye", "james bond", "net worth",
        "pregnant", "married", "dating",
    ]),
    ("Crypto", [
        "bitcoin", "btc ", "ethereum", "eth ", "solana", "xrp", "crypto",
        "token", "defi", "nft", "airdrop", "memecoin", "pump.fun",
        "hyperliquid", "megaeth", "fdv", "market cap",
    ]),
    ("Tech", [
        "ai ", "openai", "gpt", "claude", "grok", "gemini", "llama",
        "deepseek", "apple", "google", "microsoft", "nvidia", "tesla",
        "spacex", "semiconductor", "gta", "tiktok ban", "meta ", "amazon",
        "acquired",
    ]),
    ("Finance", [
        "s&p", "nasdaq", "dow ", "gdp", "inflation", "recession",
        "trade deficit", "stock", "bond", "yield", "cpi", "gold ",
        "largest company", "fed decision", "interest rate",
    ]),
    ("Politics", [
        "trump", "biden", "democrat", "republican", "president", "senate",
        "governor", "election", "congress", "nominee", "fed ",
        "tariff", "political", "irs", "fed chair", "speaker", "midterm",
        "cabinet", "scotus", "doge", "bernie", "primary", "ballot",
        "endorse", "impeach", "confirmation", "veto",
    ]),
    ("Geopolitics", [
        "iran", "israel", "ukraine", "russia", "china", "war", "strike",
        "ceasefire", "regime", "nato", "sanction", "strait", "hormuz",
        "iraq", "venezuela", "syria", "north korea", "xi jinping",
        "netanyahu", "erdogan", "macron", "starmer", "putin", "zelenskyy",
        "invasion", "annex", "prime minister", " pm ",
    ]),
    ("Weather", ["weather", "temperature", "climate", "hurricane", "storm",
                 "earthquake"]),
]


def classify(title: str, slug: str, tags: list[str] | None = None) -> str:
    text = f"{title} {slug}".lower()
    if tags:
        text += " " + " ".join(t.lower() for t in tags)
    for category, keywords in CATEGORY_RULES:
        if any(kw in text for kw in keywords):
            return category
    return "Other"


# ── Fetch ─────────────────────────────────────────────────────────────

def fetch_all_events(max_events: int = 5000) -> list[dict]:
    seen: set[str] = set()
    events: list[dict] = []
    offset = 0
    empty_streak = 0

    while len(events) < max_events:
        r = session.get(f"{GAMMA_API}/events", params={
            "active": "true", "closed": "false",
            "limit": 500, "offset": offset,
            "order": "volume24hr", "ascending": "false",
        }, timeout=30)
        r.raise_for_status()
        batch = r.json()
        if not batch:
            empty_streak += 1
            if empty_streak >= 2:
                break
            offset += 500
            continue

        new = 0
        for ev in batch:
            slug = ev.get("slug", "")
            if slug and slug not in seen:
                seen.add(slug)
                events.append(ev)
                new += 1

        if new == 0:
            empty_streak += 1
            if empty_streak >= 2:
                break
        else:
            empty_streak = 0

        offset += len(batch)

    return events


def parse_event(ev: dict) -> dict:
    title = ev.get("title", "")
    slug = ev.get("slug", "")
    raw_markets = ev.get("markets") or []

    tag_labels = []
    for t in (ev.get("tags") or []):
        if isinstance(t, dict):
            tag_labels.append(t.get("label", ""))
        else:
            tag_labels.append(str(t))

    outcomes = []
    for m in raw_markets:
        prices = json.loads(m.get("outcomePrices") or "[]")
        tokens = json.loads(m.get("clobTokenIds") or "[]")
        vol = float(m.get("volume24hr") or 0)
        liq = float(m.get("liquidity") or 0)
        outcomes.append({
            "question": m.get("question", ""),
            "yes_price": float(prices[0]) if prices else None,
            "volume": vol,
            "liquidity": liq,
            "spread": float(m.get("spread") or 0),
            "one_day_change": float(m.get("oneDayPriceChange") or 0),
            "one_week_change": float(m.get("oneWeekPriceChange") or 0),
            "yes_token": tokens[0] if tokens else None,
            "condition_id": m.get("conditionId", ""),
        })

    outcomes.sort(key=lambda o: o["volume"], reverse=True)
    end_date = ev.get("endDate", "")

    return {
        "title": title,
        "slug": slug,
        "category": classify(title, slug, tag_labels),
        "volume_24h": float(ev.get("volume24hr") or 0),
        "liquidity": float(ev.get("liquidity") or 0),
        "end_date": end_date,
        "n_outcomes": len(outcomes),
        "outcomes": outcomes,
        "is_ended": _is_ended(end_date),
    }


def _is_ended(end_date: str) -> bool:
    if not end_date:
        return False
    try:
        end = datetime.fromisoformat(end_date.replace("Z", "+00:00"))
        return end < datetime.now(timezone.utc)
    except Exception:
        return False


def _countdown(end_date: str) -> str:
    if not end_date:
        return "—"
    try:
        end = datetime.fromisoformat(end_date.replace("Z", "+00:00"))
        delta = end - datetime.now(timezone.utc)
        if delta.total_seconds() < 0:
            return "ended"
        if delta.days > 0:
            return f"{delta.days}d"
        hours = int(delta.total_seconds() // 3600)
        mins = int((delta.total_seconds() % 3600) // 60)
        return f"{hours}h {mins}m" if hours else f"{mins}m"
    except Exception:
        return "—"


def _short(question: str) -> str:
    q = re.sub(r"^Will\s+", "", question)
    q = re.sub(r"\s+win\s+the\s+\d{4}.*$", "", q, flags=re.I)
    q = re.sub(r"\s+be the next.*$", "", q, flags=re.I)
    q = re.sub(r"^the\s+", "", q, flags=re.I)
    return q.rstrip("? ").strip() or question[:40]


# ── Analysis ──────────────────────────────────────────────────────────

_prev: dict[str, dict[str, float]] = {}


MIN_ALERT_VOL = 10_000


def detect_alerts(events: list[dict]) -> list[dict]:
    global _prev
    alerts: list[dict] = []
    for ev in events:
        eid = ev["slug"]
        prev = _prev.get(eid, {})
        curr: dict[str, float] = {}

        for o in ev["outcomes"]:
            p = o["yes_price"]
            if p is None:
                continue
            curr[o["question"]] = p

            d1 = o["one_day_change"]
            vol = o["volume"]
            ev_vol = ev["volume_24h"]

            if abs(d1) >= 0.03 and ev_vol >= MIN_ALERT_VOL:
                alerts.append({
                    "sev": "HIGH" if abs(d1) >= 0.10 else "MED",
                    "type": "24H_MOVE",
                    "cat": ev["category"],
                    "event": ev["title"][:40],
                    "outcome": _short(o["question"])[:45],
                    "detail": f"{d1:+.1%} → {p:.1%}",
                    "vol": vol,
                    "ev_vol": ev_vol,
                })

            if o["spread"] >= 0.03 and vol > 50_000:
                alerts.append({
                    "sev": "LOW",
                    "type": "WIDE_SPREAD",
                    "cat": ev["category"],
                    "event": ev["title"][:40],
                    "outcome": _short(o["question"])[:45],
                    "detail": f"spread={o['spread']:.4f}",
                    "vol": vol,
                    "ev_vol": ev_vol,
                })

            if o["question"] in prev:
                delta = p - prev[o["question"]]
                if abs(delta) >= 0.02 and ev_vol >= MIN_ALERT_VOL:
                    alerts.append({
                        "sev": "HIGH" if abs(delta) >= 0.05 else "MED",
                        "type": "LIVE_MOVE",
                        "cat": ev["category"],
                        "event": ev["title"][:40],
                        "outcome": _short(o["question"])[:45],
                        "detail": f"{delta:+.3f} → {p:.3f}",
                        "vol": vol,
                        "ev_vol": ev_vol,
                    })

        _prev[eid] = curr

    alerts.sort(key=lambda a: ({"HIGH": 0, "MED": 1, "LOW": 2}[a["sev"]], -a.get("ev_vol", 0)))
    return alerts


# ── Output ────────────────────────────────────────────────────────────

SEV = {"HIGH": "🔴", "MED": "🟡", "LOW": "⚪"}


def print_header():
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    print()
    print("=" * 78)
    print("  📊  Polymarket Full-Market Monitor")
    print(f"  {now}")
    print("=" * 78)


def print_overview(events: list[dict]):
    by_cat: dict[str, dict] = {}
    total_mkts = 0
    for ev in events:
        c = ev["category"]
        if c not in by_cat:
            by_cat[c] = {"events": 0, "markets": 0, "volume": 0, "liquidity": 0}
        by_cat[c]["events"] += 1
        by_cat[c]["markets"] += ev["n_outcomes"]
        by_cat[c]["volume"] += ev["volume_24h"]
        by_cat[c]["liquidity"] += ev["liquidity"]
        total_mkts += ev["n_outcomes"]

    total_vol = sum(d["volume"] for d in by_cat.values())
    print(f"\n  {len(events)} events  │  {total_mkts} markets  │  ${total_vol:,.0f} 24h volume\n")

    rows = []
    for cat, d in sorted(by_cat.items(), key=lambda x: -x[1]["volume"]):
        pct = d["volume"] / total_vol * 100 if total_vol else 0
        rows.append([cat, d["events"], d["markets"], f"${d['volume']:,.0f}",
                      f"${d['liquidity']:,.0f}", f"{pct:.1f}%"])
    print(tabulate(rows, headers=["Category", "Events", "Markets", "24h Vol",
                                   "Liquidity", "Share"], tablefmt="simple_outline"))


def print_top_events(events: list[dict]):
    by_cat: dict[str, list[dict]] = defaultdict(list)
    for ev in events:
        by_cat[ev["category"]].append(ev)

    for cat in sorted(by_cat, key=lambda c: -sum(e["volume_24h"] for e in by_cat[c])):
        evs = sorted(by_cat[cat], key=lambda e: -e["volume_24h"])
        print(f"\n  ┌─ {cat} ({len(evs)} events)")
        for ev in evs[:4]:
            cd = _countdown(ev["end_date"])
            print(f"  │")
            print(f"  │  {ev['title'][:60]}")
            print(f"  │  Vol: ${ev['volume_24h']:,.0f}  │  {ev['n_outcomes']} outcomes  │  Ends: {cd}")

            top = [o for o in ev["outcomes"] if o["yes_price"] and o["yes_price"] > 0.005]
            top.sort(key=lambda o: o["yes_price"], reverse=True)
            for o in top[:4]:
                d = o["one_day_change"]
                delta = f"  ({d:+.1%})" if d else ""
                label = _short(o["question"])
                print(f"  │    {label[:35]:<35s} {o['yes_price']:6.1%}{delta}")

        print(f"  └{'─' * 75}")


def print_movers(events: list[dict]):
    movers = []
    for ev in events:
        for o in ev["outcomes"]:
            d = o["one_day_change"]
            if d and abs(d) >= 0.005:
                movers.append({
                    "cat": ev["category"],
                    "event": ev["title"][:25],
                    "outcome": _short(o["question"]),
                    "price": o["yes_price"],
                    "change": d,
                    "vol": o["volume"],
                })

    seen = set()
    deduped = []
    for m in movers:
        if m["outcome"] not in seen:
            seen.add(m["outcome"])
            deduped.append(m)
    deduped.sort(key=lambda m: abs(m["change"]), reverse=True)

    if not deduped:
        return
    print(f"\n🚀  Top Movers (24h)\n")
    rows = []
    for m in deduped[:15]:
        rows.append([m["cat"], m["outcome"][:32], m["event"],
                      f"{m['price']:.1%}" if m["price"] else "—",
                      f"{m['change']:+.1%}", f"${m['vol']:,.0f}"])
    print(tabulate(rows, headers=["Cat", "Outcome", "Event", "Prob", "24h Δ", "Vol"],
                   tablefmt="simple_outline"))


def print_data_quality(events: list[dict]):
    total = sum(ev["n_outcomes"] for ev in events)
    n_no_price = 0
    n_no_vol = 0
    n_no_liq = 0
    n_no_change = 0
    for ev in events:
        for o in ev["outcomes"]:
            if o["yes_price"] is None:
                n_no_price += 1
            if o["volume"] == 0:
                n_no_vol += 1
            if o["liquidity"] == 0:
                n_no_liq += 1
            if o["one_day_change"] == 0:
                n_no_change += 1

    print(f"\n📋  Data Quality ({total} markets)\n")
    rows = [
        ["Missing price", n_no_price, f"{n_no_price/total*100:.1f}%"],
        ["Zero 24h volume", n_no_vol, f"{n_no_vol/total*100:.1f}%"],
        ["Zero liquidity", n_no_liq, f"{n_no_liq/total*100:.1f}%"],
        ["No 1d change data", n_no_change, f"{n_no_change/total*100:.1f}%"],
    ]
    print(tabulate(rows, headers=["Issue", "Count", "% of total"], tablefmt="simple_outline"))


def print_concentration(events: list[dict]):
    vols = sorted([ev["volume_24h"] for ev in events], reverse=True)
    total = sum(vols)
    if not total:
        return
    cumulative = 0
    n80 = 0
    for v in vols:
        cumulative += v
        n80 += 1
        if cumulative >= total * 0.8:
            break
    print(f"\n📈  Concentration: top {n80} of {len(events)} events hold 80% of volume")


MAX_ALERTS_DISPLAY = 30


def print_alerts(alerts: list[dict]):
    if not alerts:
        print("\n✅  No alerts.\n")
        return
    deduped = []
    seen = set()
    for a in alerts:
        key = (a["type"], a["outcome"])
        if key not in seen:
            seen.add(key)
            deduped.append(a)
    high = sum(1 for a in deduped if a["sev"] == "HIGH")
    med = sum(1 for a in deduped if a["sev"] == "MED")
    low = sum(1 for a in deduped if a["sev"] == "LOW")
    print(f"\n⚡  {len(deduped)} Alert(s)  [🔴 {high}  🟡 {med}  ⚪ {low}]\n")
    for a in deduped[:MAX_ALERTS_DISPLAY]:
        icon = SEV[a["sev"]]
        ev_vol = a.get("ev_vol", 0)
        vol_str = f"(ev ${ev_vol:,.0f})" if ev_vol else ""
        print(f"  {icon} [{a['sev']:4s}] [{a['type']:12s}] [{a['cat']:12s}] {a['event']}")
        print(f"          {a['outcome']}: {a['detail']}  {vol_str}")
    if len(deduped) > MAX_ALERTS_DISPLAY:
        print(f"\n  … and {len(deduped) - MAX_ALERTS_DISPLAY} more")


# ── Markdown ──────────────────────────────────────────────────────────

def write_report(events: list[dict], alerts: list[dict], path: str):
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    total_mkts = sum(ev["n_outcomes"] for ev in events)
    total_vol = sum(ev["volume_24h"] for ev in events)

    lines = [
        "# Polymarket Full-Market Monitor Report",
        f"_Generated: {now}_\n",
        "## Summary",
        f"- **{len(events)}** active events, **{total_mkts}** outcome markets",
        f"- **${total_vol:,.0f}** total 24h volume",
        f"- **{len(alerts)}** alerts\n",
    ]

    by_cat: dict[str, list[dict]] = defaultdict(list)
    for ev in events:
        by_cat[ev["category"]].append(ev)

    lines.append("## Category Breakdown\n")
    lines.append("| Category | Events | Markets | 24h Volume |")
    lines.append("|----------|--------|---------|------------|")
    for cat in sorted(by_cat, key=lambda c: -sum(e["volume_24h"] for e in by_cat[c])):
        evs = by_cat[cat]
        vol = sum(e["volume_24h"] for e in evs)
        mkts = sum(e["n_outcomes"] for e in evs)
        lines.append(f"| {cat} | {len(evs)} | {mkts} | ${vol:,.0f} |")

    for cat in sorted(by_cat, key=lambda c: -sum(e["volume_24h"] for e in by_cat[c])):
        evs = sorted(by_cat[cat], key=lambda e: -e["volume_24h"])
        lines.append(f"\n## {cat}\n")
        for ev in evs[:5]:
            cd = _countdown(ev["end_date"])
            lines.append(f"### {ev['title']}")
            lines.append(f"Vol: ${ev['volume_24h']:,.0f} | {ev['n_outcomes']} outcomes | Ends: {cd}\n")
            top = [o for o in ev["outcomes"] if o["yes_price"] and o["yes_price"] > 0.005]
            top.sort(key=lambda o: o["yes_price"], reverse=True)
            if top:
                lines.append("| Outcome | Prob | 24h Δ | 7d Δ | Volume |")
                lines.append("|---------|------|-------|------|--------|")
                for o in top[:8]:
                    d1 = f"{o['one_day_change']:+.1%}" if o["one_day_change"] else "—"
                    d7 = f"{o['one_week_change']:+.1%}" if o["one_week_change"] else "—"
                    lines.append(f"| {_short(o['question'])[:45]} | "
                                 f"{o['yes_price']:.1%} | {d1} | {d7} | ${o['volume']:,.0f} |")
            lines.append("")

    if alerts:
        lines.append("## Alerts\n")
        seen = set()
        for a in alerts[:30]:
            key = (a["type"], a["outcome"])
            if key in seen:
                continue
            seen.add(key)
            lines.append(f"- {SEV[a['sev']]} **[{a['sev']}]** `{a['type']}` "
                          f"[{a['cat']}] {a['event']} — {a['outcome']}: {a['detail']}")

    Path(path).write_text("\n".join(lines) + "\n")
    print(f"\n📝  Report → {path}")


# ── Main ──────────────────────────────────────────────────────────────

def run_once(report_path: str | None = None) -> tuple[list[dict], list[dict]]:
    print_header()
    print("Fetching events…", end=" ", flush=True)
    raw = fetch_all_events(5000)
    print(f"fetched {len(raw)} raw events, parsing…", end=" ", flush=True)
    events = [parse_event(ev) for ev in raw]
    active = [e for e in events if not e["is_ended"]]
    print(f"{len(active)} active events ({sum(e['n_outcomes'] for e in active)} markets)")

    print_overview(active)
    print_top_events(active)
    print_movers(active)
    print_data_quality(active)
    print_concentration(active)

    alerts = detect_alerts(active)
    print_alerts(alerts)

    if report_path:
        write_report(active, alerts, report_path)

    return active, alerts


def run_watch(interval: int = 60, report_path: str | None = None):
    print(f"Continuous monitor (every {interval}s). Ctrl+C to stop.\n")
    n = 0
    events, alerts = [], []
    while True:
        try:
            n += 1
            events, alerts = run_once(report_path if n % 10 == 1 else None)
            print(f"\n⏳  Next check in {interval}s  (#{n})")
            print("─" * 78)
            time.sleep(interval)
        except KeyboardInterrupt:
            print("\nStopped.")
            if report_path and events:
                write_report(events, alerts, report_path)
            break


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Polymarket Full-Market Monitor")
    ap.add_argument("--watch", action="store_true")
    ap.add_argument("--interval", type=int, default=60)
    ap.add_argument("--report", type=str, default=None)
    args = ap.parse_args()
    if args.watch:
        run_watch(args.interval, args.report)
    else:
        run_once(args.report)
