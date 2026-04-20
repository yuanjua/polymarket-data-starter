#!/usr/bin/env python3
"""
Sports Market Monitor Agent  (v2)

Fetches active sports EVENTS from Polymarket, groups outcomes properly,
separates matchups (daily games) from futures (season/tournament bets),
tracks price movements, and outputs alerts + a markdown report.

Usage:
    python sports_monitor.py                 # single snapshot
    python sports_monitor.py --watch         # continuous monitoring (30s)
    python sports_monitor.py --report out.md # write markdown report
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

import requests
from tabulate import tabulate

GAMMA_API = "https://gamma-api.polymarket.com"

session = requests.Session()
session.headers.update({"Accept": "application/json"})


def _short_outcome(question: str, event_title: str) -> str:
    """Strip boilerplate from outcome question to get a concise label."""
    q = question
    q = re.sub(r"^Will\s+", "", q)
    q = re.sub(r"\s+win\s+the\s+\d{4}.*$", "", q, flags=re.IGNORECASE)
    q = re.sub(r"\s+be the next.*$", "", q, flags=re.IGNORECASE)
    q = q.rstrip("? ")
    # remove leading "the "
    q = re.sub(r"^the\s+", "", q, flags=re.IGNORECASE)
    return q.strip() or question[:40]

# ── Classification ────────────────────────────────────────────────────

SPORT_PATTERNS: list[tuple[str, str]] = [
    (r"\bnba\b|basketball|pacers|celtics|lakers|warriors|bucks|nuggets|rockets|cavaliers|knicks|grizzlies|timberwolves|pistons|magic|wizards|hornets|suns|nets|heat|bulls|raptors|spurs|hawks|clippers|pelicans|blazers|kings|thunder|mavericks|jazz|76ers",
     "NBA"),
    (r"\bnfl\b|super bowl|chiefs|eagles|bills|ravens|lions|49ers|cowboys|packers|steelers|bengals",
     "NFL"),
    (r"\bmlb\b|yankees|dodgers|astros|braves|padres|phillies|mets|orioles|cubs|rangers|red sox",
     "MLB"),
    (r"\bnhl\b|stanley cup|bruins|panthers|oilers|rangers|avalanche|hurricanes|maple leafs",
     "NHL"),
    (r"premier league|la liga|serie a|bundesliga|champions league|europa league|\bfifa\b|world cup|soccer|fc |united|madrid|barcelona|arsenal|man city|liverpool|bayern|juventus|inter milan|atletico|chelsea",
     "Soccer"),
    (r"\bufc\b|\bmma\b",
     "MMA"),
    (r"\bboxing\b",
     "Boxing"),
    (r"\bf1\b|formula 1|grand prix",
     "F1"),
    (r"\btennis\b|grand slam|wimbledon|us open tennis|french open|australian open",
     "Tennis"),
    (r"\bgolf\b|masters|pga|ryder cup",
     "Golf"),
    (r"march madness|\bncaa\b",
     "NCAAB"),
    (r"\bolympic\b",
     "Olympics"),
]

_compiled_patterns = [(re.compile(p, re.IGNORECASE), tag) for p, tag in SPORT_PATTERNS]


def classify_sport(text: str) -> str | None:
    for pattern, tag in _compiled_patterns:
        if pattern.search(text):
            return tag
    return None


def is_matchup(event: dict) -> bool:
    """Daily game matchups have near-term end dates and 'vs.' or date-stamped slugs."""
    slug = event.get("slug", "")
    title = event.get("title", "")
    end = event.get("endDate", "")

    if re.search(r"\d{4}-\d{2}-\d{2}", slug):
        return True
    if " vs" in title.lower() or " vs." in title.lower():
        return True
    if end:
        try:
            end_dt = datetime.fromisoformat(end.replace("Z", "+00:00"))
            if end_dt - datetime.now(timezone.utc) < timedelta(days=2):
                return True
        except Exception:
            pass
    return False


# ── Fetch ─────────────────────────────────────────────────────────────

def fetch_events(limit: int = 200) -> list[dict]:
    all_events: list[dict] = []
    offset = 0
    batch = 50
    while offset < limit:
        r = session.get(
            f"{GAMMA_API}/events",
            params={
                "active": "true", "closed": "false",
                "limit": min(batch, limit - offset),
                "offset": offset,
                "order": "volume24hr", "ascending": "false",
            },
            timeout=15,
        )
        r.raise_for_status()
        data = r.json()
        if not data:
            break
        all_events.extend(data)
        offset += len(data)
    return all_events


def parse_event(ev: dict) -> dict | None:
    title = ev.get("title", "")
    slug = ev.get("slug", "")
    text = f"{title} {slug}"
    sport = classify_sport(text)
    if not sport:
        return None

    raw_markets = ev.get("markets") or []
    outcomes = []
    for m in raw_markets:
        prices = json.loads(m.get("outcomePrices") or "[]")
        tokens = json.loads(m.get("clobTokenIds") or "[]")
        q = m.get("question", "")
        outcomes.append({
            "question": q,
            "yes_price": float(prices[0]) if prices else None,
            "volume": float(m.get("volume24hr") or 0),
            "liquidity": float(m.get("liquidity") or 0),
            "spread": float(m.get("spread") or 0),
            "best_bid": float(m.get("bestBid") or 0),
            "best_ask": float(m.get("bestAsk") or 0),
            "one_day_change": float(m.get("oneDayPriceChange") or 0),
            "yes_token": tokens[0] if tokens else None,
            "condition_id": m.get("conditionId", ""),
        })

    outcomes.sort(key=lambda o: o["volume"], reverse=True)

    return {
        "id": ev.get("id", ""),
        "title": title,
        "slug": slug,
        "sport": sport,
        "is_matchup": is_matchup(ev),
        "volume_24h": float(ev.get("volume24hr") or 0),
        "liquidity": float(ev.get("liquidity") or 0),
        "end_date": ev.get("endDate", ""),
        "outcomes": outcomes,
        "n_outcomes": len(outcomes),
    }


def _dedup_events(raw: list[dict]) -> list[dict]:
    seen: set[str] = set()
    out: list[dict] = []
    for ev in raw:
        slug = ev.get("slug", "")
        if slug in seen:
            continue
        seen.add(slug)
        out.append(ev)
    return out


def fetch_sports_events() -> tuple[list[dict], list[dict]]:
    """Returns (active_events, recently_ended_events)."""
    raw = _dedup_events(fetch_events(500))
    events = [e for e in (parse_event(ev) for ev in raw) if e is not None]

    now = datetime.now(timezone.utc)
    active, recent = [], []
    for e in events:
        if e["end_date"]:
            try:
                end_dt = datetime.fromisoformat(e["end_date"].replace("Z", "+00:00"))
                if end_dt < now:
                    if now - end_dt < timedelta(hours=24):
                        recent.append(e)
                    continue
            except Exception:
                pass
        active.append(e)

    active.sort(key=lambda e: e["volume_24h"], reverse=True)
    recent.sort(key=lambda e: e["volume_24h"], reverse=True)
    return active, recent


# ── Analysis ──────────────────────────────────────────────────────────

_prev_state: dict[str, dict] = {}  # event_id -> {outcome_question: price}


def detect_alerts(events: list[dict]) -> list[dict]:
    global _prev_state
    alerts: list[dict] = []

    for ev in events:
        eid = ev["id"]
        prev = _prev_state.get(eid, {})
        curr: dict[str, float] = {}

        for o in ev["outcomes"]:
            price = o["yes_price"]
            if price is None:
                continue
            curr[o["question"]] = price

            d1 = o["one_day_change"]

            # 24h move (lower threshold for sports futures)
            if abs(d1) >= 0.008:
                direction = "surged" if d1 > 0 else "dropped"
                alerts.append({
                    "severity": "HIGH" if abs(d1) >= 0.03 else "MEDIUM",
                    "type": "24H_MOVE",
                    "event": ev["title"],
                    "sport": ev["sport"],
                    "outcome": o["question"][:55],
                    "message": f"Price {direction} {d1:+.1%} in 24h → now {price:.1%}",
                })

            # wide spread
            if o["spread"] >= 0.03 and o["volume"] > 1000:
                alerts.append({
                    "severity": "LOW",
                    "type": "WIDE_SPREAD",
                    "event": ev["title"],
                    "sport": ev["sport"],
                    "outcome": o["question"][:55],
                    "message": f"Spread {o['spread']:.4f} — potentially stale or illiquid",
                })

            # tick-to-tick movement (watch mode)
            if o["question"] in prev:
                delta = price - prev[o["question"]]
                if abs(delta) >= 0.005:
                    direction = "UP" if delta > 0 else "DOWN"
                    alerts.append({
                        "severity": "HIGH" if abs(delta) >= 0.02 else "MEDIUM",
                        "type": "LIVE_MOVE",
                        "event": ev["title"],
                        "sport": ev["sport"],
                        "outcome": o["question"][:55],
                        "message": f"{direction} {delta:+.3f} since last check → {price:.3f}",
                    })

        # multi-outcome audit — only for pure-futures (not matchups with mixed bet types)
        if not ev["is_matchup"] and len(curr) >= 3:
            total_yes = sum(curr.values())
            if abs(total_yes - 1.0) > 0.05:
                alerts.append({
                    "severity": "MEDIUM" if abs(total_yes - 1.0) > 0.10 else "LOW",
                    "type": "MISPRICING",
                    "event": ev["title"],
                    "sport": ev["sport"],
                    "outcome": f"({len(curr)} outcomes)",
                    "message": f"Sum(YES) = {total_yes:.3f}, deviation {total_yes-1:+.3f} from 1.0",
                })

        _prev_state[eid] = curr

    alerts.sort(key=lambda a: {"HIGH": 0, "MEDIUM": 1, "LOW": 2}[a["severity"]])
    return alerts


# ── Output helpers ────────────────────────────────────────────────────

SEVERITY_ICON = {"HIGH": "🔴", "MEDIUM": "🟡", "LOW": "⚪"}


def _fmt_countdown(end_date_str: str) -> str:
    if not end_date_str:
        return "—"
    try:
        end = datetime.fromisoformat(end_date_str.replace("Z", "+00:00"))
        delta = end - datetime.now(timezone.utc)
        if delta.total_seconds() < 0:
            return "ended"
        if delta.days > 0:
            return f"{delta.days}d"
        hours = int(delta.total_seconds() // 3600)
        mins = int((delta.total_seconds() % 3600) // 60)
        if hours > 0:
            return f"{hours}h {mins}m"
        return f"{mins}m"
    except Exception:
        return "—"


def print_header():
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    w = 76
    print()
    print("=" * w)
    print("  🏀  Polymarket Sports Monitor  (v2)")
    print(f"  {now}")
    print("=" * w)


def print_sport_summary(events: list[dict]):
    by_sport: dict[str, dict] = {}
    for ev in events:
        s = ev["sport"]
        if s not in by_sport:
            by_sport[s] = {"events": 0, "markets": 0, "volume": 0, "matchups": 0, "futures": 0}
        by_sport[s]["events"] += 1
        by_sport[s]["markets"] += ev["n_outcomes"]
        by_sport[s]["volume"] += ev["volume_24h"]
        if ev["is_matchup"]:
            by_sport[s]["matchups"] += 1
        else:
            by_sport[s]["futures"] += 1

    total_events = sum(d["events"] for d in by_sport.values())
    total_vol = sum(d["volume"] for d in by_sport.values())
    print(f"\n📊  {total_events} sports events  |  ${total_vol:,.0f} total 24h volume\n")

    rows = []
    for sport, d in sorted(by_sport.items(), key=lambda x: -x[1]["volume"]):
        rows.append([
            sport, d["events"], d["matchups"], d["futures"],
            f"${d['volume']:,.0f}",
        ])
    print(tabulate(
        rows,
        headers=["Sport", "Events", "Matchups", "Futures", "24h Volume"],
        tablefmt="simple_outline",
    ))


def print_matchups(events: list[dict]):
    matchups = [e for e in events if e["is_matchup"]]
    if not matchups:
        print("\n🏟️  No live matchups right now.")
        return

    print(f"\n🏟️  Today's Matchups ({len(matchups)})\n")
    for ev in matchups:
        countdown = _fmt_countdown(ev["end_date"])
        print(f"  ┌─ {ev['sport']}  │  {ev['title'][:60]}")
        print(f"  │  Vol: ${ev['volume_24h']:,.0f}   Ends: {countdown}")

        # find moneyline, spread, and O/U outcomes
        moneyline = []
        spreads = []
        totals = []
        for o in ev["outcomes"]:
            q = o["question"].lower()
            if "spread" in q or "(-" in q or "(+" in q:
                spreads.append(o)
            elif "o/u" in q or "over" in q or "under" in q:
                totals.append(o)
            else:
                moneyline.append(o)

        # show top moneyline (the "who wins" outcomes)
        if moneyline:
            top = moneyline[:3]
            parts = []
            for o in top:
                p = o["yes_price"]
                d = o["one_day_change"]
                label = o["question"][:35]
                delta_str = f" ({d:+.1%})" if d else ""
                parts.append(f"{label}: {p:.1%}{delta_str}" if p else f"{label}: —")
            print(f"  │  {' │ '.join(parts)}")

        # show top spread if any
        if spreads:
            top_s = spreads[0]
            p = top_s["yes_price"]
            label = top_s["question"][:40]
            print(f"  │  📏 {label}: {p:.1%}" if p else f"  │  📏 {label}: —")

        # show top O/U if any
        if totals:
            top_t = totals[0]
            p = top_t["yes_price"]
            label = top_t["question"][:40]
            print(f"  │  📊 {label}: {p:.1%}" if p else f"  │  📊 {label}: —")

        print(f"  └{'─' * 70}")


def print_futures(events: list[dict]):
    futures = [e for e in events if not e["is_matchup"]]
    if not futures:
        return

    print(f"\n🏆  Futures & Season Markets ({len(futures)})\n")
    for ev in futures[:10]:
        countdown = _fmt_countdown(ev["end_date"])
        top_outcomes = [o for o in ev["outcomes"] if o["yes_price"] and o["yes_price"] > 0.01]
        top_outcomes.sort(key=lambda o: o["yes_price"], reverse=True)
        top = top_outcomes[:5]

        print(f"  {ev['sport']}  │  {ev['title'][:60]}")
        print(f"  Vol: ${ev['volume_24h']:,.0f}   Outcomes: {ev['n_outcomes']}   Ends: {countdown}")

        if top:
            rows = []
            for o in top:
                d = o["one_day_change"]
                delta_str = f"{d:+.1%}" if d else "—"
                label = _short_outcome(o["question"], ev["title"])
                rows.append([
                    label[:35],
                    f"{o['yes_price']:.1%}",
                    delta_str,
                    f"${o['volume']:,.0f}",
                ])
            print(tabulate(rows, headers=["Outcome", "Prob", "24h Δ", "Volume"], tablefmt="simple"))
        print()


def print_biggest_movers(events: list[dict]):
    movers = []
    for ev in events:
        for o in ev["outcomes"]:
            d = o["one_day_change"]
            if d and abs(d) > 0:
                movers.append({
                    "event": ev["title"],
                    "sport": ev["sport"],
                    "outcome": o["question"],
                    "price": o["yes_price"],
                    "change": d,
                })
    movers.sort(key=lambda m: abs(m["change"]), reverse=True)
    movers = _dedup_by(movers, "outcome")

    if not movers:
        return
    print(f"\n🚀  Biggest 24h Movers\n")
    rows = []
    for m in movers[:12]:
        label = _short_outcome(m["outcome"], m["event"])
        rows.append([
            m["sport"],
            label[:40],
            f"{m['event'][:25]}",
            f"{m['price']:.1%}" if m["price"] else "—",
            f"{m['change']:+.1%}",
        ])
    print(tabulate(rows, headers=["Sport", "Outcome", "Event", "Now", "24h Δ"], tablefmt="simple_outline"))


def print_contested(events: list[dict]):
    contested = []
    for ev in events:
        for o in ev["outcomes"]:
            p = o["yes_price"]
            if p and 0.20 <= p <= 0.80:
                contested.append({
                    "event": ev["title"],
                    "sport": ev["sport"],
                    "outcome": o["question"],
                    "price": p,
                    "volume": o["volume"],
                })
    contested.sort(key=lambda c: abs(c["price"] - 0.5))
    contested = _dedup_by(contested, "outcome")

    if not contested:
        return
    print(f"\n🎯  Most Contested Bets (closest to 50/50)\n")
    rows = []
    for c in contested[:10]:
        rows.append([
            c["sport"],
            c["outcome"][:48],
            f"{c['price']:.1%}",
            f"${c['volume']:,.0f}",
        ])
    print(tabulate(rows, headers=["Sport", "Market", "Prob", "Volume"], tablefmt="simple_outline"))


def print_alerts(alerts: list[dict]):
    if not alerts:
        print("\n✅  No alerts.\n")
        return
    print(f"\n⚡  {len(alerts)} Alert(s)\n")
    for a in alerts[:20]:
        icon = SEVERITY_ICON[a["severity"]]
        print(f"  {icon} [{a['severity']:6s}] [{a['type']:12s}] {a['event'][:40]}")
        if a.get("outcome"):
            print(f"     ↳ {a['outcome'][:55]}")
        print(f"     {a['message']}")
        print()


def print_recently_ended(recent: list[dict]):
    if not recent:
        return
    print(f"\n🏁  Recently Completed ({len(recent)})\n")
    for ev in recent[:8]:
        top = [o for o in ev["outcomes"] if o["yes_price"] is not None]
        top.sort(key=lambda o: o["yes_price"], reverse=True)
        winner = top[0] if top else None
        if winner and winner["yes_price"] >= 0.90:
            label = _short_outcome(winner["question"], ev["title"])
            print(f"  {ev['sport']}  │  {ev['title'][:55]}  →  {label} (resolved)")
        else:
            print(f"  {ev['sport']}  │  {ev['title'][:55]}  (pending resolution)")
        print(f"     Vol: ${ev['volume_24h']:,.0f}")


def _dedup_by(items: list[dict], key: str) -> list[dict]:
    seen = set()
    out = []
    for item in items:
        v = item[key]
        if v not in seen:
            seen.add(v)
            out.append(item)
    return out


# ── Markdown report ───────────────────────────────────────────────────

def write_markdown_report(
    events: list[dict],
    alerts: list[dict],
    path: str,
):
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    matchups = [e for e in events if e["is_matchup"]]
    futures = [e for e in events if not e["is_matchup"]]
    total_vol = sum(e["volume_24h"] for e in events)

    lines = [
        f"# Sports Market Monitor Report",
        f"_Generated: {now}_\n",
        f"## Summary",
        f"- **{len(events)}** sports events ({len(matchups)} matchups, {len(futures)} futures)",
        f"- **${total_vol:,.0f}** total 24h volume",
        f"- **{len(alerts)}** alert(s)\n",
    ]

    if matchups:
        lines.append("## Today's Matchups\n")
        for ev in matchups:
            lines.append(f"### {ev['sport']}: {ev['title']}")
            lines.append(f"Volume: ${ev['volume_24h']:,.0f} | Ends: {_fmt_countdown(ev['end_date'])}\n")
            lines.append("| Outcome | Prob | 24h Δ | Volume |")
            lines.append("|---------|------|-------|--------|")
            for o in ev["outcomes"][:6]:
                p = f"{o['yes_price']:.1%}" if o["yes_price"] else "—"
                d = f"{o['one_day_change']:+.1%}" if o["one_day_change"] else "—"
                lines.append(f"| {o['question'][:50]} | {p} | {d} | ${o['volume']:,.0f} |")
            lines.append("")

    if futures:
        lines.append("## Futures & Season Markets\n")
        for ev in futures[:10]:
            lines.append(f"### {ev['sport']}: {ev['title']}")
            lines.append(f"Volume: ${ev['volume_24h']:,.0f} | Outcomes: {ev['n_outcomes']} | Ends: {_fmt_countdown(ev['end_date'])}\n")
            top = [o for o in ev["outcomes"] if o["yes_price"] and o["yes_price"] > 0.01]
            top.sort(key=lambda o: o["yes_price"], reverse=True)
            if top:
                lines.append("| Outcome | Prob | 24h Δ | Volume |")
                lines.append("|---------|------|-------|--------|")
                for o in top[:8]:
                    d = f"{o['one_day_change']:+.1%}" if o["one_day_change"] else "—"
                    lines.append(f"| {o['question'][:50]} | {o['yes_price']:.1%} | {d} | ${o['volume']:,.0f} |")
            lines.append("")

    if alerts:
        lines.append("## Alerts\n")
        for a in alerts[:25]:
            sev = SEVERITY_ICON[a["severity"]]
            lines.append(f"- {sev} **[{a['severity']}]** `{a['type']}` — **{a['event'][:45]}**")
            if a.get("outcome"):
                lines.append(f"  - {a['outcome'][:55]}")
            lines.append(f"  - {a['message']}")

    Path(path).write_text("\n".join(lines) + "\n")
    print(f"\n📝  Report → {path}")


# ── Main loop ─────────────────────────────────────────────────────────

def run_once(report_path: str | None = None) -> tuple[list[dict], list[dict]]:
    print_header()
    print("Fetching events…", end=" ", flush=True)
    active, recent = fetch_sports_events()
    print(f"found {len(active)} active + {len(recent)} recently ended.")

    print_sport_summary(active)
    print_matchups(active)
    print_futures(active)
    print_recently_ended(recent)
    print_biggest_movers(active)
    print_contested(active)

    alerts = detect_alerts(active)
    print_alerts(alerts)

    if report_path:
        write_markdown_report(active, alerts, report_path)

    return active, alerts


def run_watch(interval: int = 30, report_path: str | None = None):
    print(f"Continuous watch (every {interval}s). Ctrl+C to stop.\n")
    iteration = 0
    events, alerts = [], []
    while True:
        try:
            iteration += 1
            events, alerts = run_once(
                report_path=report_path if iteration % 10 == 1 else None,
            )
            print(f"\n⏳  Next check in {interval}s  (#{iteration})")
            print("─" * 76)
            time.sleep(interval)
        except KeyboardInterrupt:
            print("\n\nStopped.")
            if report_path and events:
                write_markdown_report(events, alerts, report_path)
            break


def main():
    ap = argparse.ArgumentParser(description="Polymarket Sports Monitor v2")
    ap.add_argument("--watch", action="store_true", help="Continuous monitoring")
    ap.add_argument("--interval", type=int, default=30, help="Seconds between checks")
    ap.add_argument("--report", type=str, default=None, help="Markdown report path")
    args = ap.parse_args()

    if args.watch:
        run_watch(interval=args.interval, report_path=args.report)
    else:
        run_once(report_path=args.report)


if __name__ == "__main__":
    main()
