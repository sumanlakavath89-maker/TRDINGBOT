"""Unit Tests for Stage 4H — 5-Hour Maximum Holding-Time Exit."""
import os
import sys
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import backtester_macd_stage4h as s4h


def test_5h_time_exit_triggers_at_exact_5h_open(monkeypatch):
    t0 = pd.Timestamp("2026-06-01 01:00:00+00:00").timestamp()  # 06:30 IST
    rows = []
    for i in range(40):
        rows.append({
            "time": (t0 + i * 900.0) * 1000.0,
            "open": 10000.0,
            "high": 10020.0,
            "low": 9980.0,
            "close": 10000.0,
            "volume": 100.0,
        })
    df15 = pd.DataFrame(rows)
    h4 = pd.DataFrame([
        {"time": (t0 - 14400.0 * (220 - i)) * 1000.0, "open": 50000 - i * 20, "high": 50010 - i * 20, "low": 49990 - i * 20, "close": 50000 - i * 20, "volume": 500.0}
        for i in range(225)
    ])

    monkeypatch.setattr(s4h.s3, "compute_causal_atr_threshold", lambda df, q=0.33: df.assign(atr_pct=1.0, atr_pct_thresh=0.5))
    monkeypatch.setattr(
        s4h.smacd,
        "precompute_indicators",
        lambda df: df.assign(
            macd=0.0, macd_signal=0.0, macd_hist=0.0,
            bull_cross=False, bear_cross=False,
            vol_sma=100.0, atr14=100.0,
            confirmed_swing_high=11000.0, confirmed_swing_low=9000.0,
        ),
    )
    monkeypatch.setattr(
        s4h.smacd,
        "evaluate_entry_at_bar",
        lambda ind, idx, h4_dir=None, use_4h_filter=True: "SHORT" if idx == 4 else "NO_TRADE",
    )

    res = s4h.run_stage4h_backtest(df15, h4, side_mode="SHORT", max_hold_hours=5.0)
    assert res["total_trades"] == 1
    tr = res["trades_df"].iloc[0]
    assert tr["exit_reason"] == "time_exit_5h"
    assert tr["holding_hours"] == 5.0
