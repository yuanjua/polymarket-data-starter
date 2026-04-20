"""Tests for toolkit_news.py — briefings, narratives, breaking signals, story briefs."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from toolkit_news import (
    morning_briefing,
    narrative_clusters,
    breaking_signals,
    cross_reference,
    generate_story_brief,
    attention_tracker,
    _resolve_slug,
)


class TestMorningBriefing:
    def test_filters_by_volume_and_move(self, meta):
        movers = morning_briefing(meta, min_vol=10_000, min_move=0.03)
        for _, r in movers.iterrows():
            assert r["volume_24h"] >= 10_000
            assert abs(r["change_1d"]) >= 0.03

    def test_sorted_by_abs_change_desc(self, meta):
        movers = morning_briefing(meta)
        if len(movers) > 1:
            vals = movers["abs_change"].values
            assert vals[0] >= vals[-1]

    def test_returns_empty_for_tight_filter(self, meta):
        movers = morning_briefing(meta, min_vol=999_999_999, min_move=0.99)
        assert movers.empty

    def test_preserves_all_columns(self, meta):
        movers = morning_briefing(meta)
        for col in ["question", "category", "event_slug", "change_1d"]:
            assert col in movers.columns


class TestNarrativeClusters:
    def test_groups_by_event(self, meta):
        clusters = narrative_clusters(meta, min_vol=10_000, min_move=0.02)
        assert isinstance(clusters, list)
        for c in clusters:
            assert "title" in c
            assert "category" in c
            assert "markets" in c
            assert len(c["markets"]) >= 1

    def test_sorted_by_total_volume_desc(self, meta):
        clusters = narrative_clusters(meta)
        if len(clusters) > 1:
            vols = [c["total_vol"] for c in clusters]
            assert vols[0] >= vols[-1]

    def test_bitcoin_milestones_cluster(self, meta):
        clusters = narrative_clusters(meta, min_vol=10_000, min_move=0.03)
        btc_clusters = [c for c in clusters if "bitcoin" in c["title"].lower() or "Bitcoin" in c["title"]]
        assert len(btc_clusters) >= 1
        assert btc_clusters[0]["category"] == "Crypto"


class TestBreakingSignals:
    def test_detects_large_1h_moves(self, meta):
        signals = breaking_signals(meta, min_move_1h=0.05)
        for _, r in signals.iterrows():
            assert abs(r["effective_1h"]) >= 0.05

    def test_fallback_when_1h_is_zero(self, meta):
        signals = breaking_signals(meta, min_move_1h=0.05)
        surprise = signals[signals["question"] == "Surprise big mover"]
        assert not surprise.empty, "Fallback should catch 60% 1d move with zero 1h"
        assert abs(surprise.iloc[0]["effective_1h"]) >= 0.05

    def test_sorted_by_abs_1h_desc(self, meta):
        signals = breaking_signals(meta)
        if len(signals) > 1:
            vals = signals["abs_1h"].values
            assert vals[0] >= vals[-1]


class TestResolveSlug:
    def test_exact_match(self, meta):
        result = _resolve_slug(meta, "bitcoin-milestones")
        assert not result.empty
        assert (result["event_slug"] == "bitcoin-milestones").all()

    def test_partial_match(self, meta):
        result = _resolve_slug(meta, "bitcoin")
        assert not result.empty

    def test_question_fallback(self, meta):
        result = _resolve_slug(meta, "iran")
        assert not result.empty

    def test_no_match(self, meta):
        result = _resolve_slug(meta, "zzz-nonexistent-event-zzz")
        assert result.empty


class TestCrossReference:
    def test_finds_related_events(self, meta):
        related = cross_reference(meta, "iran-strait-crisis")
        assert not related.empty
        geo_related = related[related["category"] == "Geopolitics"]
        assert len(geo_related) >= 1

    def test_excludes_self(self, meta):
        related = cross_reference(meta, "iran-strait-crisis")
        assert not (related["event_slug"] == "iran-strait-crisis").any()

    def test_partial_slug_works(self, meta):
        related = cross_reference(meta, "iran")
        assert not related.empty

    def test_no_match_returns_empty(self, meta):
        related = cross_reference(meta, "zzz-nonexistent-zzz")
        assert related.empty

    def test_limited_to_15(self, meta):
        related = cross_reference(meta, "bitcoin-milestones")
        assert len(related) <= 15


class TestGenerateStoryBrief:
    def test_brief_structure(self, meta):
        brief = generate_story_brief(meta, "bitcoin-milestones")
        assert "# Bitcoin milestones" in brief or "# Bitcoin" in brief
        assert "Current Odds" in brief
        assert "Key Takeaway" in brief

    def test_partial_slug(self, meta):
        brief = generate_story_brief(meta, "iran")
        assert len(brief) > 50
        assert "No data found" not in brief

    def test_includes_related_markets(self, meta):
        brief = generate_story_brief(meta, "iran-strait-crisis")
        assert "Related Markets" in brief

    def test_no_match_returns_message(self, meta):
        brief = generate_story_brief(meta, "zzz-nonexistent-zzz")
        assert brief == "No data found for this event."

    def test_with_price_histories(self, meta, price_histories):
        brief = generate_story_brief(meta, "bitcoin-milestones", histories=price_histories)
        assert "Price History Available" in brief


class TestAttentionTracker:
    def test_returns_all_categories(self, meta):
        attn = attention_tracker(meta)
        assert len(attn) >= 5  # at least 5 categories in fixture
        assert "vol_share" in attn.columns

    def test_vol_share_sums_to_one(self, meta):
        attn = attention_tracker(meta)
        assert abs(attn["vol_share"].sum() - 1.0) < 0.01

    def test_sorted_by_volume_desc(self, meta):
        attn = attention_tracker(meta)
        vols = attn["volume_24h"].values
        assert vols[0] >= vols[-1]

    def test_contains_expected_columns(self, meta):
        attn = attention_tracker(meta)
        for col in ["events", "markets", "volume_24h", "liquidity", "avg_move", "vol_share"]:
            assert col in attn.columns
