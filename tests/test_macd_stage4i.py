"""Unit Tests for Stage 4I — RSI(14) LONG Entry Signals."""
import os
import sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import backtester_macd_stage4i as s4i


def test_rsi_entry_models_signal_logic():
    arr = np.full(30, 50.0)
    # Model A: crosses above 50
    arr[24] = 49.0
    arr[25] = 51.2
    assert s4i.check_rsi_signal(arr, 25, "rsi50") is True
    assert s4i.check_rsi_signal(arr, 24, "rsi50") is False

    # Model B: below 30 then crosses >= 30
    arr_b = np.full(30, 40.0)
    arr_b[24] = 28.5
    arr_b[25] = 31.0
    assert s4i.check_rsi_signal(arr_b, 25, "rsi30") is True

    # Model C: 40-45 pullback then crosses > 45
    arr_c = np.full(30, 52.0)
    arr_c[23] = 43.0
    arr_c[24] = 44.5
    arr_c[25] = 46.2
    assert s4i.check_rsi_signal(arr_c, 25, "rsi45") is True
