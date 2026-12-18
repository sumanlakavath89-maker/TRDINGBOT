"""Stage 33 — Automated Validation Tests for S4 Futures & Trade-Count Anomaly."""
import os
import sys
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import backtester_s4_exp as s4exp
import run_stage33_s4_validation as r33


def _make_1h(n=80, start="2026-01-15 00:00:00", base=100.0):
    dt0 = pd.Timestamp(start, tz="UTC")
    return pd.DataFrame([
        {
            "time": (dt0 + pd.Timedelta(hours=i)).timestamp() * 1000.0,
            "open": base, "high": base + 0.5, "low": base - 0.5, "close": base, "volume": 100.0,
            "dt": dt0 + pd.Timedelta(hours=i),
        }
        for i in range(n)
    ])


def test_stage33_position_blocking_causes_trade_count_difference():
    """Prove that disabling BE keeps trade #1 open longer, blocking subsequent identical signals."""
    h1 = _make_1h(80, base=100.0)
    h1["ts_sec"] = h1["time"] / 1000.0
    h4 = _make_1h(230, start="2025-11-01 00:00:00", base=100.0)
    h4["ts_sec"] = h4["time"] / 1000.0
    h1.loc[58, "low"] = 98.0
    sigs = [("NO_TRADE", None, "")] * len(h1)
    # Identical signals at bar 61 and bar 65
    sigs[61] = ("LONG", 1.0, "pullback to EMA20")
    sigs[65] = ("LONG", 1.0, "pullback to EMA20")
    # Bar 62 hits +2.6R, bar 63 dips to 99.5 (exits BE if BE=2.5, stays open if NoBE), bar 66 hits +3R
    h1.loc[62, "high"] = 106.5
    h1.loc[63, "low"] = 99.5
    h1.loc[66, "high"] = 108.0

    t_be, m_be = r33.run_s4_futures_detailed("B-BTC_USDT", h1, h4, sigs, tp_r=3.0, be_r=2.5)
    t_nb, m_nb = r33.run_s4_futures_detailed("B-BTC_USDT", h1, h4, sigs, tp_r=3.0, be_r=None)

    # Identical first entry timestamp, but BE exits at bar 63 so it takes bar 65 (2 trades),
    # whereas NoBE stays open through bar 66 and blocks bar 65 (1 trade).
    assert t_be.iloc[0]["opened_at"] == t_nb.iloc[0]["opened_at"]
    assert len(t_be) == 2 and t_be.iloc[0]["reason"] == "breakeven"
    assert len(t_nb) == 1 and t_nb.iloc[0]["reason"] == "take_profit"
    assert m_nb["blocked_signals_while_open"] == 1
