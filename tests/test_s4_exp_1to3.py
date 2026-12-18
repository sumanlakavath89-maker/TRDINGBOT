"""Automated tests for Experimental S4 1:3 RR (+2.5R Breakeven) Backtester."""
import os
import sys
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import backtester_s4_exp as s4exp


def _make_1h_bars(n=80, start="2026-01-15 00:00:00", base=100.0):
    dt0 = pd.Timestamp(start, tz="UTC")
    rows = []
    for i in range(n):
        dt = dt0 + pd.Timedelta(hours=i)
        rows.append({
            "time": dt.timestamp() * 1000.0,
            "open": base, "high": base + 0.5, "low": base - 0.5, "close": base, "volume": 100.0, "dt": dt,
        })
    return pd.DataFrame(rows)


def test_s4_1to3_tp_and_25r_breakeven_progression():
    h1 = _make_1h_bars(80, base=100.0)
    h4 = _make_1h_bars(230, start="2025-11-01 00:00:00", base=100.0)
    # Create swing low at bar 58 (98.0) so entry at bar 61 (100.0) has r_dist ~ 2.0+atr
    h1.loc[58, "low"] = 98.0
    sigs = [("NO_TRADE", None)] * len(h1)
    sigs[61] = ("LONG", 1.0)
    # Compute expected r_dist by running TP=3R, BE=2.5R:
    # Bar 62 hits +2.6R -> moves SL to breakeven (100.0); Bar 63 drops to 99.5 -> exits at breakeven
    h1.loc[62, "high"] = 106.5
    h1.loc[63, "low"] = 99.5
    tdf, _ = s4exp.run_s4_experimental(
        "B-BTC_USDT", "futures", h1, h4,
        start_date="2026-01-15", end_date="2026-01-20",
        initial_capital=20000.0, tp_r=3.0, be_r=2.5, precomputed_sigs=sigs,
    )
    assert len(tdf) == 1
    assert tdf.iloc[0]["reason"] == "breakeven"
    assert abs(tdf.iloc[0]["exit"] - 100.0) < 1e-6


def test_s4_1to3_hits_3r_tp():
    h1 = _make_1h_bars(80, base=100.0)
    h4 = _make_1h_bars(230, start="2025-11-01 00:00:00", base=100.0)
    h1.loc[58, "low"] = 98.0
    sigs = [("NO_TRADE", None)] * len(h1)
    sigs[61] = ("LONG", 1.0)
    h1.loc[62, "high"] = 115.0  # > 3R
    tdf, _ = s4exp.run_s4_experimental(
        "B-BTC_USDT", "futures", h1, h4,
        start_date="2026-01-15", end_date="2026-01-20",
        initial_capital=20000.0, tp_r=3.0, be_r=2.5, precomputed_sigs=sigs,
    )
    assert len(tdf) == 1
    assert tdf.iloc[0]["reason"] == "take_profit"
    assert tdf.iloc[0]["gross_pnl"] > 0


def test_s4_1to3_no_breakeven_never_moves_sl():
    h1 = _make_1h_bars(80, base=100.0)
    h4 = _make_1h_bars(230, start="2025-11-01 00:00:00", base=100.0)
    h1.loc[58, "low"] = 98.0
    sigs = [("NO_TRADE", None)] * len(h1)
    sigs[61] = ("LONG", 1.0)
    # Bar 62 hits +2.6R, Bar 63 dips below entry (99.5) without hitting SL (97.5), Bar 64 hits +3R TP
    h1.loc[62, "high"] = 106.5
    h1.loc[63, "low"] = 99.5
    h1.loc[64, "high"] = 108.0
    tdf, _ = s4exp.run_s4_experimental(
        "B-BTC_USDT", "futures", h1, h4,
        start_date="2026-01-15", end_date="2026-01-20",
        initial_capital=20000.0, tp_r=3.0, be_r=None, precomputed_sigs=sigs,
    )
    assert len(tdf) == 1
    assert tdf.iloc[0]["reason"] == "take_profit"
    assert (tdf["reason"] == "breakeven").sum() == 0
