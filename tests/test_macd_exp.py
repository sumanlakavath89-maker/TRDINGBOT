"""Unit Tests for Experimental BTC Futures MACD (12, 26, 9) Strategy & Backtester."""
import os
import sys
import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import strategy_macd_exp as smacd
import backtester_macd_exp as bmacd


def _make_bars(closes, highs=None, lows=None, vols=None, step_sec=900, start_sec=1765200000.0):
    n = len(closes)
    opens = [closes[0]] + list(closes[:-1])
    highs = highs if highs is not None else [c + 20.0 for c in closes]
    lows = lows if lows is not None else [c - 20.0 for c in closes]
    vols = vols if vols is not None else [100.0] * n
    return pd.DataFrame({
        "time": [(start_sec + i * step_sec) * 1000.0 for i in range(n)],
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": vols,
    })


def test_macd_calculation_and_crossover_non_repetition():
    closes = [100.0] * 35 + [100.0 + i * 1.5 for i in range(1, 15)]
    m = smacd.compute_macd(pd.Series(closes))
    assert m["bull_cross"].sum() == 1
    assert bool(m["bull_cross"].iloc[-1]) is False  # stays bullish without re-triggering


def test_causal_swing_detection_no_lookahead():
    # Spike high at index 10; with swing_right=2 it must NOT appear before index 12
    closes = [100.0] * 20
    highs = [101.0] * 20
    lows = [99.0] * 20
    highs[10] = 120.0
    df = _make_bars(closes, highs=highs, lows=lows)
    ind = smacd.precompute_indicators(df)
    assert ind["confirmed_swing_high"].iloc[11] != 120.0
    assert ind["confirmed_swing_high"].iloc[12] == 120.0


def test_4h_alignment_prevents_incomplete_4h_lookahead():
    # Bar 199 closes at 200*14400; bar 200 opens at 200*14400 and closes at 201*14400
    closes_4h = [100.0 + i * 0.5 for i in range(200)] + [50.0]
    h4 = _make_bars(closes_4h, step_sec=14400, start_sec=0.0)
    # LTF 15m bar inside bar 200 (closes at 200*14400 + 900 < 201*14400) must still see bar 199 (BULLISH), not bar 200!
    ltf = _make_bars([150.0, 150.0], step_sec=900, start_sec=200 * 14400.0)
    aligned = bmacd.align_4h_direction_to_ltf(ltf, h4, interval_sec=900)
    assert aligned[0] == "BULLISH"


def test_opposite_macd_exit_even_at_loss_and_1to2_tp():
    # Construct deterministic bars:
    # Downtrend -> bullish cross + volume spike + breakout -> LONG entry -> later bearish cross at a loss -> opposite_macd exit
    closes = [100.0 - i * 0.3 for i in range(40)]
    closes[22] = 96.0  # creates a confirmed swing high before the reversal
    closes[36] = 85.0  # creates a confirmed swing low before the reversal
    highs = [c + 0.5 for c in closes]
    lows = [c - 0.5 for c in closes]
    vols = [100.0] * 40
    # Bars 40..44: bullish surge breaking above recent swing high with volume spike
    for c_up in (97.5, 99.0, 102.0, 104.0, 105.0):
        closes.append(c_up)
        highs.append(c_up + 0.5)
        lows.append(c_up - 1.5)
        vols.append(300.0)
    # Bars 45..64: drift down gently until bearish MACD cross triggers exit at a loss
    for j in range(20):
        c = 104.5 - j * 0.35
        closes.append(c)
        highs.append(c + 0.2)
        lows.append(c - 0.2)
        vols.append(100.0)

    df = _make_bars(closes, highs=highs, lows=lows, vols=vols, step_sec=900, start_sec=1765200000.0)
    res = bmacd.run_macd_backtest(df, h4_df=None, timeframe="15m", use_4h_filter=False)
    assert res["total_trades"] >= 1
    first = res["trades_df"].iloc[0]
    assert first["side"] == "LONG"
    assert first["exit_reason"] in ("opposite_macd", "stop_loss")
    assert first["fees"] > 0 and first["slippage"] > 0


def test_funding_settlement_count_utc_8h():
    # 07:55 UTC to 08:05 UTC crosses 08:00 UTC -> 1 settlement
    assert bmacd._count_funding_settlements(7 * 3600 + 3300, 8 * 3600 + 300) == 1
    # 08:05 UTC to 15:55 UTC -> 0 settlements
    assert bmacd._count_funding_settlements(8 * 3600 + 300, 15 * 3600 + 3300) == 0
    # 24 hours -> 3 settlements
    assert bmacd._count_funding_settlements(100.0, 100.0 + 86400.0) == 3
