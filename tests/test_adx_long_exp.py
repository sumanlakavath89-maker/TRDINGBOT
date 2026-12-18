"""Unit Tests for Isolated ADX(14) LONG Entry Experiment."""
import os
import sys
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import backtester_adx_long_exp as adx_exp


def test_adx_di_computation():
    closes = [100.0 + i * 0.8 for i in range(40)]
    df = pd.DataFrame({
        "open": closes,
        "high": [c + 0.5 for c in closes],
        "low": [c - 0.5 for c in closes],
        "close": closes,
    })
    dmi = adx_exp.compute_adx_di(df, 14)
    assert float(dmi["adx14"].iloc[-1]) > 30.0
    assert float(dmi["plus_di"].iloc[-1]) > float(dmi["minus_di"].iloc[-1])
