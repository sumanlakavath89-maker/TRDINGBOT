"""Unit Tests for Stage 4J — RSI + MACD LONG Confirmation Signals."""
import os
import sys
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import backtester_macd_stage4j as s4j


def test_stage4j_signal_combinations():
    n = 40
    df = pd.DataFrame({
        "rsi14": [48.0] * (n - 1) + [51.5],
        "bull_cross": [False] * (n - 1) + [True],
        "macd": [-0.1] * (n - 1) + [0.2],
        "macd_signal": [0.0] * n,
        "macd_hist": [-0.1] * (n - 1) + [0.2],
    })
    assert s4j.check_stage4j_signal(df, n - 1, "A_rsi50_macd_cross") is True
    assert s4j.check_stage4j_signal(df, n - 1, "C_rsi50_hist_inc") is True
    assert s4j.check_stage4j_signal(df, n - 1, "B_rsi_gt50_macd_bull") is False

    df.loc[n - 2, "rsi14"] = 52.0
    assert s4j.check_stage4j_signal(df, n - 1, "B_rsi_gt50_macd_bull") is True
