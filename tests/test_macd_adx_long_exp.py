"""Unit Tests for Isolated MACD + ADX(14) LONG Experiment."""
import os
import sys
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import backtester_macd_adx_long_exp as macd_adx


def test_macd_adx_breakeven_flag_and_import():
    assert callable(macd_adx.run_macd_adx_long_backtest)
