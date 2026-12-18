"""Unit Tests for Stage 3 MACD Strategy (IST Schedule, Causal ATR Filter, Exit Toggle)."""
import os
import sys
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import backtester_macd_stage3 as s3


def test_ist_schedule_boundaries():
    # 2026-06-01 00:45 UTC = 06:15 IST (blocked)
    ts_0615_ist = pd.Timestamp("2026-06-01 00:45:00+00:00").timestamp()
    # 2026-06-01 01:00 UTC = 06:30 IST (allowed)
    ts_0630_ist = pd.Timestamp("2026-06-01 01:00:00+00:00").timestamp()
    # 2026-06-01 17:45 UTC = 23:15 IST (entry allowed; close at 18:00 UTC = 23:30 IST triggers cutoff)
    ts_2315_ist = pd.Timestamp("2026-06-01 17:45:00+00:00").timestamp()
    ts_2330_ist = pd.Timestamp("2026-06-01 18:00:00+00:00").timestamp()

    assert s3._in_entry_window_ist(ts_0615_ist) is False
    assert s3._in_entry_window_ist(ts_0630_ist) is True
    assert s3._in_entry_window_ist(ts_2315_ist) is True
    assert s3._in_entry_window_ist(ts_2330_ist) is False
    assert s3._is_cutoff_bar_ist(ts_2330_ist) is True
    assert s3._is_cutoff_bar_ist(ts_2315_ist) is False


def test_causal_atr_threshold_no_lookahead():
    n = 150
    df = pd.DataFrame({
        "atr14": [1.0] * (n - 1) + [100.0],
        "close": [100.0] * n,
    })
    out = s3.compute_causal_atr_threshold(df, window_bars=120, q=0.33)
    # Threshold at the last bar must NOT include the last bar's huge ATR spike (100.0)
    assert out["atr_pct_thresh"].iloc[-1] == pytest.approx(1.0, rel=1e-6)
