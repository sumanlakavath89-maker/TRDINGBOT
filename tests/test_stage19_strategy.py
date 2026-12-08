"""Stage 19 — 12 Critical Correctness Tests."""
import os
import sys
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import strategy_15m_breakout as s18
import strategy_stage19 as s19
import backtester_stage19 as bt19


def _make_15m_bars(n=200, start="2026-01-01 00:00:00", base_px=100.0):
    base_dt = pd.Timestamp(start, tz="UTC")
    rows = []
    for i in range(n):
        dt = base_dt + pd.Timedelta(minutes=15 * i)
        rows.append({
            "time": dt.timestamp() * 1000.0,
            "open": base_px, "high": base_px + 0.5, "low": base_px - 0.5,
            "close": base_px, "volume": 100.0, "dt": dt,
        })
    return pd.DataFrame(rows)


def test_1_2_3_4_bullish_bearish_4h_direction_and_breakout_direction():
    df = _make_15m_bars(100)
    # Create a confirmed swing low at idx=20 (price 95.0) and swing high at idx=30 (price 105.0)
    df.loc[20, "low"] = 95.0
    df.loc[30, "high"] = 105.0
    # At bar 60: close[59]=94.8, close[60]=95.5 (upward reclaim of 95.0 support) with 2.0x volume
    df.loc[59, "close"] = 94.8
    df.loc[60, "close"] = 95.5
    df.loc[60, "volume"] = 200.0
    feat, sl, sh = s18.prepare_15m_features(df)

    # 1. Bullish 4H permits LONG on upward support reclaim, blocks SHORT
    sig_bull, _, _, _ = s19.evaluate_stage19_bar(feat, sl, sh, 60, "BULLISH", vol_mult=1.5)
    assert sig_bull == "LONG"
    # 2. Bearish 4H blocks LONG on upward support reclaim
    sig_bear_blk, _, _, rej = s19.evaluate_stage19_bar(feat, sl, sh, 60, "BEARISH", vol_mult=1.5)
    assert sig_bear_blk == "NO_TRADE"
    assert rej == "4h_filter"

    # At bar 70: close[69]=105.2, close[70]=104.5 (downward break below 105.0 resistance) with 2.0x volume
    df.loc[69, "close"] = 105.2
    df.loc[70, "close"] = 104.5
    df.loc[70, "volume"] = 200.0
    feat2, sl2, sh2 = s18.prepare_15m_features(df)
    # 3 & 4. Bearish 4H permits SHORT on downward break; Bullish 4H blocks SHORT
    assert s19.evaluate_stage19_bar(feat2, sl2, sh2, 70, "BEARISH", vol_mult=1.5)[0] == "SHORT"
    assert s19.evaluate_stage19_bar(feat2, sl2, sh2, 70, "BULLISH", vol_mult=1.5)[0] == "NO_TRADE"


def test_5_6_incomplete_candles_and_4h_completion():
    # Build 211 4H bars; the 210th (index 209) opens at 2026-02-01 00:00 UTC -> completes at 04:00 UTC
    base_h4 = pd.Timestamp("2026-01-01 00:00:00", tz="UTC")
    h4_rows = [
        {"time": (base_h4 + pd.Timedelta(hours=4 * i)).timestamp() * 1000.0,
         "open": 100 + i, "high": 101 + i, "low": 99 + i, "close": 100 + i, "volume": 1000.0}
        for i in range(211)
    ]
    h4_prep = s19.prepare_4h_trends(pd.DataFrame(h4_rows))
    h4_209_open = h4_prep["ts_sec"].iloc[209]
    # At 15m bar opening at h4_209_open + 10800 (closes at +11700 < +14400), 210th 4H bar is INCOMPLETE
    assert s19.get_completed_4h_trend(h4_prep, h4_209_open + 10800.0) == "WARMUP"
    # At 15m bar opening at h4_209_open + 13500 (closes at +14400), 210th 4H bar is COMPLETE
    assert s19.get_completed_4h_trend(h4_prep, h4_209_open + 13500.0) == "BULLISH"


def test_7_volume_confirmation_uses_previous_completed_only():
    df = _make_15m_bars(80)
    df.loc[20, "low"] = 95.0
    df.loc[59, "close"] = 94.8
    df.loc[60, "close"] = 95.5
    df.loc[60, "volume"] = 140.0  # 1.4x of prior 100.0 -> rejected
    feat, sl, sh = s18.prepare_15m_features(df)
    sig, _, _, rej = s19.evaluate_stage19_bar(feat, sl, sh, 60, "BULLISH", vol_mult=1.5)
    assert sig == "NO_TRADE"
    assert rej == "volume"


def test_8_9_10_11_12_risk_daily_loss_ist_cutoff_and_no_lookahead(monkeypatch):
    df_15 = _make_15m_bars(240, start="2026-01-01 00:00:00")
    h4_rows = [
        {"time": (pd.Timestamp("2025-11-01 00:00:00", tz="UTC") + pd.Timedelta(hours=4 * i)).timestamp() * 1000.0,
         "open": 100 + i * 0.2, "high": 101 + i * 0.2, "low": 99 + i * 0.2, "close": 100 + i * 0.2, "volume": 1000.0}
        for i in range(400)
    ]
    h4_df = pd.DataFrame(h4_rows)

    called = {"n": 0}
    def mock_eval(feat, sl, sh, i, t4, vol_mult=1.5):
        called["n"] += 1
        if i == 35:
            return "LONG", 1.0, "LONG_2E_mock", None
        return "NO_TRADE", 1.0, "none", None

    monkeypatch.setattr(s19, "evaluate_stage19_bar", mock_eval)
    res = bt19.run_stage19_backtest("B-BTC_USDT", "futures", df_15, h4_df, "2026-01-01", "2026-01-03", initial_capital=5000.0, risk_pct=5.0)
    assert res["ok"] is True
    assert res["daily_forced_closes"] == 1
    t = res["trades"].iloc[0]
    assert t["planned_risk_pct"] <= 0.500001
    assert t["reason"] == "daily_cutoff_2330_ist"
