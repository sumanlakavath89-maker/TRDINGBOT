"""Stage 4.1 Regression Tests: partial 4H buckets, same-bar re-entry, gap-through stops."""
import os
import sys
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import market_data
import backtester
import strategy


def test_resample_1h_to_4h_excludes_partial_buckets():
    """Only 4H buckets with all 4 hourly candles should be emitted."""
    # Start at 01:00 UTC (3 bars in 00:00 bucket) + 4 bars in 04:00 bucket + 2 bars in 08:00 bucket
    base = 1700006400.0 + 3600.0  # aligned to XX:00 + 1h
    # Use exact epoch-aligned 01:00 UTC
    base_dt = pd.Timestamp("2026-01-01 01:00:00", tz="UTC")
    rows = []
    for i in range(9):
        dt = base_dt + pd.Timedelta(hours=i)
        rows.append({
            "time": dt.timestamp() * 1000.0,
            "open": 100.0 + i,
            "high": 101.0 + i,
            "low": 99.0 + i,
            "close": 100.5 + i,
            "volume": 10.0,
            "dt": dt,
        })
    h4 = market_data.resample_1h_to_4h(pd.DataFrame(rows))
    # Only the 04:00-07:00 bucket has 4 bars
    assert len(h4) == 1
    assert h4["dt"].iloc[0] == pd.Timestamp("2026-01-01 04:00:00", tz="UTC")


def test_no_same_bar_reentry_and_gap_through_stop_fill(monkeypatch):
    """Stop-out at gap-down open fills at bar.open, and no new trade opens on that same bar."""
    n_h1 = 220 * 4
    base_dt = pd.Timestamp("2026-01-01 00:00:00", tz="UTC")
    h1_rows = []
    for i in range(n_h1):
        dt = base_dt + pd.Timedelta(hours=i)
        h1_rows.append({
            "time": dt.timestamp() * 1000.0,
            "open": 100.0,
            "high": 101.0,
            "low": 99.0,
            "close": 100.0,
            "volume": 100.0,
            "dt": dt,
        })
    # Bar 860: entry bar; Bar 861: gap down open=80.0 (way below stop ~97)
    h1_rows[861]["open"] = 80.0
    h1_rows[861]["high"] = 82.0
    h1_rows[861]["low"] = 79.0
    h1_rows[861]["close"] = 81.0

    h1_df = pd.DataFrame(h1_rows)
    h4_df = market_data.resample_1h_to_4h(h1_df)

    # Mock strategy.evaluate to always return LONG so it would re-enter on bar 861 if not blocked
    monkeypatch.setattr(strategy, "evaluate", lambda h4, h1, adx_min=20, vol_mult=1.2: ("LONG", 2.0, "mock"))

    res = backtester.run_backtest(
        pair="B-BTC_USDT",
        market_type="futures",
        start_date=h1_df["dt"].iloc[860].strftime("%Y-%m-%d"),
        end_date=h1_df["dt"].iloc[862].strftime("%Y-%m-%d"),
        initial_capital=5000.0,
        fee_pct=0.059,
        h1_df=h1_df,
        h4_df=h4_df,
    )
    assert res["ok"] is True
    tdf = res["trades"]
    assert not tdf.empty
    first = tdf.iloc[0]
    # Gap-through stop must fill at bar 861's open (80.0), not stop (~97.0)
    assert first["exit"] == pytest.approx(80.0)
    # Next trade (if any) must NOT open at the exact closed_at timestamp of first trade
    if len(tdf) > 1:
        assert all(tdf["opened_at"].iloc[1:].values > tdf["closed_at"].iloc[:-1].values)
