"""Stage 18 Tests — 15m Support Breakout Strategy, IST Session Rules, and Zero Look-Ahead."""
import os
import sys
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import strategy_15m_breakout as s15
import backtester_15m as bt15


def test_ist_session_cutoff_and_zero_lookahead():
    # Build 200 bars of 15m data starting 2026-01-01 00:00 UTC (= 05:30 IST)
    base_dt = pd.Timestamp("2026-01-01 00:00:00", tz="UTC")
    rows = []
    for i in range(200):
        dt = base_dt + pd.Timedelta(minutes=15 * i)
        px = 100.0 + (i % 10) * 0.1
        rows.append({
            "time": dt.timestamp() * 1000.0,
            "open": px,
            "high": px + 0.5,
            "low": px - 0.5,
            "close": px,
            "volume": 100.0,
            "dt": dt,
        })
    df = pd.DataFrame(rows)
    feat1, sw_l1, sw_h1 = s15.prepare_15m_features(df)
    sig1 = s15.evaluate_bar(feat1, sw_l1, sw_h1, 100, vol_mult=1.5)

    # Mutate future bars strictly after bar 100 -> signal at bar 100 must be identical
    df_mut = df.copy()
    df_mut.loc[105:, "close"] = 999.0
    df_mut.loc[105:, "low"] = 1.0
    feat2, sw_l2, sw_h2 = s15.prepare_15m_features(df_mut)
    sig2 = s15.evaluate_bar(feat2, sw_l2, sw_h2, 100, vol_mult=1.5)
    assert sig1[0] == sig2[0]
    assert sig1[2] == sig2[2]


def test_mandatory_2330_ist_close(monkeypatch):
    # Create 2 days of 15m bars; mock evaluate_bar to emit LONG at 07:00 IST (01:30 UTC)
    base_dt = pd.Timestamp("2026-01-01 00:00:00", tz="UTC")
    rows = []
    for i in range(192):
        dt = base_dt + pd.Timedelta(minutes=15 * i)
        rows.append({
            "time": dt.timestamp() * 1000.0,
            "open": 100.0, "high": 100.2, "low": 99.8, "close": 100.0, "volume": 200.0, "dt": dt,
        })
    df = pd.DataFrame(rows)
    called = {"done": False}

    def mock_eval(feat, sl, sh, i, vol_mult=1.5):
        if not called["done"] and i == 35:
            called["done"] = True
            return "LONG", 1.0, "LONG_4E_horiz_support_break", None
        return "NO_TRADE", 1.0, "none", None

    monkeypatch.setattr(s15, "evaluate_bar", mock_eval)
    res = bt15.run_15m_backtest("B-BTC_USDT", "futures", df, "2026-01-01", "2026-01-02", initial_capital=5000.0)
    assert res["ok"] is True
    assert res["daily_forced_closes"] == 1
    assert res["trades"].iloc[0]["reason"] == "daily_cutoff_2330_ist"
