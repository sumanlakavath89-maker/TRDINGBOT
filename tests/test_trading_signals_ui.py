"""Tests for Step 1: Trading Signals tab active-strategy evaluation and graceful missing/insufficient data handling."""
import os
import sys
import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db
import strategy_registry as sreg


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_signals_ui.db")
    monkeypatch.setattr(db, "DB", test_db)
    db.init()
    return test_db


def _mock_candles(n=250, freq="1h", base=50000.0):
    ts = pd.date_range("2026-01-01", periods=n, freq=freq, tz="UTC")
    ts_ms = (ts.astype("int64") // 10**6).astype(float)
    close = base + np.linspace(0, 800, n) + np.sin(np.arange(n) * 0.25) * 40
    return pd.DataFrame({
        "time": ts_ms,
        "dt": ts,
        "open": close - 15.0,
        "high": close + 45.0,
        "low": close - 45.0,
        "close": close,
        "volume": np.full(n, 1200.0),
    })


def test_evaluate_active_strategy_diagnostics_for_both_strategies_and_insufficient_data(temp_db):
    h4 = _mock_candles(250, "4h")
    h1 = _mock_candles(250, "1h")
    m15 = _mock_candles(250, "15min")

    # 1. Default S4 (4H Moving Average Strategy)
    res_s4 = sreg.evaluate_active_strategy(h4.iloc[:-1], h1.iloc[:-1], m15_closed=None)
    assert res_s4["strategy_id"] == "s4_4h_ma"
    for key in ("signal", "trend_4h", "ema_alignment", "adx_val", "atr_val", "entry_ref", "stop_ref", "entry_cond", "reason"):
        assert key in res_s4

    # 2. Switch to 15-Minute MACD Strategy
    ok, _ = sreg.switch_active_strategy("macd_15m", confirmed=True)
    assert ok is True
    res_macd = sreg.evaluate_active_strategy(h4.iloc[:-1], h1.iloc[:-1], m15_closed=m15.iloc[:-1])
    assert res_macd["strategy_id"] == "macd_15m"
    for key in ("signal", "trend_4h", "ema_alignment", "adx_val", "atr_val", "entry_ref", "stop_ref", "entry_cond", "reason"):
        assert key in res_macd
    assert res_macd["trend_4h"] in ("BULLISH", "BEARISH", "SIDEWAYS")
    assert "MACD" in res_macd["ema_alignment"]

    # 3. Missing / insufficient candles handled gracefully
    res_empty = sreg.evaluate_active_strategy(pd.DataFrame(), pd.DataFrame(), m15_closed=None)
    assert res_empty["signal"] == "NO_TRADE"
    assert res_empty["trend_4h"] == "UNAVAILABLE"
    assert res_empty["entry_cond"] == "INSUFFICIENT_DATA"

    res_short = sreg.evaluate_active_strategy(h4.iloc[:50], h1.iloc[:50], m15_closed=m15.iloc[:30])
    assert res_short["signal"] == "NO_TRADE"
    assert res_short["trend_4h"] == "UNAVAILABLE"


def test_trading_signals_tab_renders_both_strategies_and_missing_data(temp_db, monkeypatch):
    from streamlit.testing.v1 import AppTest
    import market_data

    h4 = _mock_candles(250, "4h")
    h1 = _mock_candles(250, "1h")
    m15 = _mock_candles(250, "15min")

    def fake_candles(pair, interval, limit=300):
        if interval == "4h":
            return h4
        if interval == "15m":
            return m15
        return h1

    monkeypatch.setattr(market_data, "candles", fake_candles)
    dash_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dashboard.py")

    # Test S4 on Trading Signals tab
    at = AppTest.from_file(dash_path, default_timeout=25).run()
    at.sidebar.button(key="nav_Trading Signals").click().run()
    assert not at.exception
    assert not at.error

    # Switch to 15-Minute MACD Strategy and test Trading Signals tab
    ok, _ = sreg.switch_active_strategy("macd_15m", confirmed=True)
    assert ok is True
    at.sidebar.button(key="nav_Trading Signals").click().run()
    assert not at.exception
    assert not at.error

    # Missing candle data -> graceful warning, no exception or error crash
    import streamlit as st
    st.cache_data.clear()
    monkeypatch.setattr(market_data, "candles", lambda pair, interval, limit=300: pd.DataFrame())
    at.sidebar.button(key="nav_Trading Signals").click().run()
    assert not at.exception
    assert not at.error
    assert len(at.warning) >= 1
