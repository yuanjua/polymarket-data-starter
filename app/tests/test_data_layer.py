"""Tests for data_layer.py — classification, price matrix, snapshots."""
from __future__ import annotations

import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch, MagicMock

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from data_layer import (
    classify,
    build_price_matrix,
    take_snapshot,
    append_snapshot,
    load_snapshots,
    fetch_market_meta,
    _fetch_one_history,
    fetch_price_histories,
)


# ── classify() ──────────────────────────────────────────────────────

class TestClassify:
    def test_sports_keywords(self):
        assert classify("Lakers vs. Celtics NBA game") == "Sports"
        assert classify("Super Bowl winner 2027") == "Sports"
        assert classify("Premier League champion") == "Sports"

    def test_crypto_keywords(self):
        assert classify("Bitcoin above 100k") == "Crypto"
        assert classify("Will ETH surpass $5k?") == "Crypto"
        assert classify("Solana market cap") == "Crypto"

    def test_politics_keywords(self):
        assert classify("Trump wins 2028 election") == "Politics"
        assert classify("Senate majority leader") == "Politics"

    def test_geopolitics_keywords(self):
        assert classify("Will Iran close the Strait of Hormuz?") == "Geopolitics"
        assert classify("Ukraine ceasefire agreement") == "Geopolitics"
        assert classify("Russia NATO tensions") == "Geopolitics"

    def test_tech_keywords(self):
        assert classify("GPT-5 released by June") == "Tech"
        assert classify("DeepSeek beats Claude") == "Tech"
        assert classify("Apple acquires AI startup") == "Tech"

    def test_culture_keywords(self):
        assert classify("Elon Musk net worth above 500b") == "Culture"
        assert classify("Taylor Swift tour dates") == "Culture"

    def test_finance_keywords(self):
        assert classify("S&P 500 above 6000") == "Finance"
        assert classify("Gold price forecast") == "Finance"

    def test_esports_keywords(self):
        assert classify("LOL: T1 vs Gen.G LCK playoffs") == "Esports"
        assert classify("CS2 Major winner") == "Esports"

    def test_weather_keywords(self):
        assert classify("Hurricane category 5 hits Florida") == "Weather"

    def test_unknown_returns_other(self):
        assert classify("Will aliens visit Earth?") == "Other"

    def test_slug_used_for_matching(self):
        assert classify("Some vague title", slug="bitcoin-price-milestone") == "Crypto"

    def test_tags_used_for_matching(self):
        assert classify("Obscure question", tags=["NBA", "basketball"]) == "Sports"

    def test_category_priority_order(self):
        """Sports should match before Politics for a sports event with political figures."""
        assert classify("NBA Finals MVP — will Trump attend?") == "Sports"

    def test_empty_string(self):
        assert classify("") == "Other"


# ── build_price_matrix() ────────────────────────────────────────────

class TestBuildPriceMatrix:
    def test_empty_input(self):
        result = build_price_matrix({})
        assert result.empty

    def test_single_series(self):
        ts = pd.date_range("2026-01-01", periods=10, freq="h", tz="UTC")
        hist = {"A": pd.DataFrame({"timestamp": ts, "price": range(10)})}
        mat = build_price_matrix(hist)
        assert mat.shape == (10, 1)
        assert "A" in mat.columns

    def test_multiple_series_aligned(self, price_histories):
        mat = build_price_matrix(price_histories)
        assert mat.shape[0] == 100
        assert mat.shape[1] == 5
        assert mat.isna().sum().sum() == 0

    def test_misaligned_series_forward_filled(self):
        ts_a = pd.date_range("2026-01-01", periods=5, freq="h", tz="UTC")
        ts_b = pd.date_range("2026-01-01 00:30", periods=5, freq="h", tz="UTC")
        hist = {
            "A": pd.DataFrame({"timestamp": ts_a, "price": [1.0] * 5}),
            "B": pd.DataFrame({"timestamp": ts_b, "price": [2.0] * 5}),
        }
        mat = build_price_matrix(hist)
        assert not mat.empty
        # ffill handles interior gaps; leading NaN before series B starts is expected
        assert mat.isna().sum().sum() <= 1

    def test_duplicate_timestamps_handled(self):
        ts = pd.date_range("2026-01-01", periods=5, freq="h", tz="UTC")
        ts_dup = ts.append(ts[:2])
        prices = list(range(5)) + [10, 11]
        hist = {"A": pd.DataFrame({"timestamp": ts_dup, "price": prices})}
        mat = build_price_matrix(hist)
        assert len(mat) == 5  # duplicates removed


# ── Snapshots ────────────────────────────────────────────────────────

class TestSnapshots:
    def test_take_snapshot_shape(self, meta):
        snap = take_snapshot(meta)
        assert "snapshot_ts" in snap.columns
        assert len(snap) == len(meta)
        assert snap["condition_id"].is_unique

    def test_append_and_load(self, meta):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = f"{tmpdir}/snaps.parquet"
            s1 = take_snapshot(meta)
            append_snapshot(s1, path)
            loaded = load_snapshots(path)
            assert len(loaded) == len(meta)

            s2 = take_snapshot(meta)
            append_snapshot(s2, path)
            loaded2 = load_snapshots(path)
            assert len(loaded2) == 2 * len(meta)

    def test_load_nonexistent(self):
        result = load_snapshots("/nonexistent/path.parquet")
        assert result.empty


# ── fetch_market_meta() (mocked) ────────────────────────────────────

class TestFetchMarketMeta:
    def test_caches_to_parquet(self, tmp_path):
        fake_markets = [
            {
                "conditionId": "c1",
                "question": "Test?",
                "slug": "test",
                "outcomePrices": json.dumps([0.5, 0.5]),
                "clobTokenIds": json.dumps(["t1", "t2"]),
                "outcomes": json.dumps(["Yes", "No"]),
                "events": [{"slug": "ev", "title": "Event", "tags": []}],
                "volume24hr": 1000,
                "volume": 5000,
                "liquidity": 2000,
                "spread": 0.01,
                "bestBid": 0.49,
                "bestAsk": 0.51,
                "oneDayPriceChange": 0.01,
                "oneHourPriceChange": 0.0,
                "oneWeekPriceChange": 0.02,
                "oneMonthPriceChange": 0.03,
                "endDateIso": "2026-12-31",
                "negRisk": False,
                "icon": "",
                "resolutionSource": "",
                "groupItemTitle": "",
            }
        ]

        mock_resp = MagicMock()
        mock_resp.json.return_value = fake_markets
        mock_resp.raise_for_status = MagicMock()

        with patch("data_layer.CACHE_DIR", tmp_path), \
             patch("data_layer._session") as mock_session:
            mock_session.get.side_effect = [mock_resp, MagicMock(json=MagicMock(return_value=[]))]
            df = fetch_market_meta(10)
            assert len(df) == 1
            assert df.iloc[0]["question"] == "Test?"
            assert (tmp_path / "market_meta.parquet").exists()


# ── _fetch_one_history (mocked) ─────────────────────────────────────

class TestFetchOneHistory:
    def test_returns_dataframe_on_success(self):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "history": [
                {"t": 1700000000, "p": "0.5"},
                {"t": 1700003600, "p": "0.55"},
                {"t": 1700007200, "p": "0.53"},
            ]
        }
        mock_resp.raise_for_status = MagicMock()

        with patch("data_layer._session") as mock_session:
            mock_session.get.return_value = mock_resp
            df = _fetch_one_history("tok_123")
            assert len(df) == 3
            assert list(df.columns) == ["timestamp", "price"]
            assert df["price"].dtype == float

    def test_returns_empty_on_error(self):
        with patch("data_layer._session") as mock_session:
            mock_session.get.side_effect = Exception("timeout")
            df = _fetch_one_history("tok_bad")
            assert df.empty

    def test_returns_empty_on_no_history(self):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"history": []}
        mock_resp.raise_for_status = MagicMock()

        with patch("data_layer._session") as mock_session:
            mock_session.get.return_value = mock_resp
            df = _fetch_one_history("tok_empty")
            assert df.empty
