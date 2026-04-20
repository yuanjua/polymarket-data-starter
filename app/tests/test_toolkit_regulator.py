"""Tests for toolkit_regulator.py — surveillance, pre-resolution, compliance reports."""
from __future__ import annotations

import json
import sys
import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import patch, MagicMock

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from toolkit_regulator import (
    surveillance_scan,
    fetch_recently_resolved,
    pre_resolution_analysis,
    generate_compliance_report,
)


class TestSurveillanceScan:
    def test_flags_large_move_low_vol(self, meta):
        flagged = surveillance_scan(meta)
        obscure = flagged[flagged["question"] == "Will obscure thing happen?"]
        assert not obscure.empty
        assert "LARGE_MOVE_LOW_VOL" in obscure.iloc[0]["flags"]
        assert "EXTREME_MOVE" in obscure.iloc[0]["flags"]

    def test_flags_wide_spread_high_vol(self, meta):
        flagged = surveillance_scan(meta)
        suspicious = flagged[flagged["question"] == "Another suspicious market"]
        assert not suspicious.empty
        assert "WIDE_SPREAD_HIGH_VOL" in suspicious.iloc[0]["flags"]

    def test_flags_hour_spike(self, meta):
        flagged = surveillance_scan(meta)
        hour_spikes = flagged[flagged["flags"].str.contains("HOUR_SPIKE")]
        for _, r in hour_spikes.iterrows():
            assert abs(r["change_1h"]) >= 0.10

    def test_no_flags_for_normal_markets(self, meta):
        flagged = surveillance_scan(meta)
        flagged_ids = set(flagged["condition_id"])
        normal = meta[~meta["condition_id"].isin(flagged_ids)]
        assert len(normal) > 0

    def test_move_vol_ratio_computed(self, meta):
        flagged = surveillance_scan(meta)
        assert "move_vol_ratio" in flagged.columns
        assert (flagged["move_vol_ratio"] >= 0).all()

    def test_sorted_by_move_vol_ratio_desc(self, meta):
        flagged = surveillance_scan(meta)
        if len(flagged) > 1:
            ratios = flagged["move_vol_ratio"].values
            assert ratios[0] >= ratios[-1]


class TestPreResolutionAnalysis:
    def test_finds_markets_within_window(self, meta):
        pre = pre_resolution_analysis(meta, hours_threshold=168)
        assert len(pre) > 0

    def test_respects_move_threshold(self, meta):
        pre = pre_resolution_analysis(meta, hours_threshold=168, min_move=0.05)
        for _, r in pre.iterrows():
            assert abs(r["change_1d"]) >= 0.05

    def test_empty_when_no_end_dates(self):
        df = pd.DataFrame([{
            "question": "No end date", "change_1d": 0.10, "end_date": "",
            "volume_24h": 100_000,
        }])
        pre = pre_resolution_analysis(df)
        assert pre.empty

    def test_timezone_naive_dates_handled(self):
        tomorrow = (datetime.now(timezone.utc) + timedelta(hours=20)).strftime("%Y-%m-%d")
        df = pd.DataFrame([{
            "question": "Tomorrow market", "change_1d": 0.10,
            "end_date": tomorrow, "volume_24h": 100_000,
        }])
        pre = pre_resolution_analysis(df, hours_threshold=48, min_move=0.05)
        assert len(pre) == 1
        assert 0 < pre.iloc[0]["hours_until_resolution"] < 48

    def test_sorted_by_hours_until_resolution(self, meta):
        pre = pre_resolution_analysis(meta, hours_threshold=168, min_move=0.01)
        if len(pre) > 1:
            hours = pre["hours_until_resolution"].values
            assert hours[0] <= hours[-1]


class TestFetchRecentlyResolved:
    def test_returns_dataframe(self):
        fake_resolved = [
            {
                "question": "Did X happen?",
                "endDateIso": "2026-02-28",
                "resolutionSource": "https://example.com",
                "outcomePrices": json.dumps([1.0, 0.0]),
                "volume": 50000,
                "liquidity": 10000,
                "slug": "did-x-happen",
            }
        ]
        mock_resp = MagicMock()
        mock_resp.json.return_value = fake_resolved
        mock_resp.raise_for_status = MagicMock()

        with patch("toolkit_regulator._session") as mock_session:
            mock_session.get.return_value = mock_resp
            df = fetch_recently_resolved(10)
            assert len(df) == 1
            assert df.iloc[0]["question"] == "Did X happen?"
            assert df.iloc[0]["final_price"] == 1.0

    def test_handles_empty_outcome_prices(self):
        fake = [{"question": "Q", "endDateIso": "", "resolutionSource": "",
                 "outcomePrices": "[]", "volume": 0, "liquidity": 0, "slug": "q"}]
        mock_resp = MagicMock()
        mock_resp.json.return_value = fake
        mock_resp.raise_for_status = MagicMock()

        with patch("toolkit_regulator._session") as mock_session:
            mock_session.get.return_value = mock_resp
            df = fetch_recently_resolved(5)
            assert df.iloc[0]["final_price"] is None


class TestGenerateComplianceReport:
    def test_report_structure(self, meta):
        flagged = surveillance_scan(meta)
        resolved = pd.DataFrame([{
            "question": "Q?", "end_date": "2026-02-28",
            "resolution_source": "src", "final_price": 1.0,
            "volume_total": 50000, "liquidity": 10000, "slug": "q",
        }])
        pre = pre_resolution_analysis(meta, hours_threshold=168)
        report = generate_compliance_report(flagged, resolved, pre)

        assert "# Compliance Surveillance Report" in report
        assert "Executive Summary" in report
        assert "Flagged Markets" in report
        assert "Recently Resolved" in report

    def test_report_writes_to_file(self, meta, tmp_path):
        flagged = surveillance_scan(meta)
        resolved = pd.DataFrame()
        pre = pd.DataFrame()
        path = str(tmp_path / "report.md")
        generate_compliance_report(flagged, resolved, pre, output_path=path)
        assert Path(path).exists()
        content = Path(path).read_text()
        assert "Compliance Surveillance Report" in content

    def test_empty_inputs(self):
        report = generate_compliance_report(
            pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
        )
        assert "0** markets flagged" in report
