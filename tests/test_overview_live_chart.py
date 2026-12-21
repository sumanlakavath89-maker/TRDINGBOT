"""Tests for Overview Live Trading Chart (Plotly candles, volume, trade levels, and markers)."""
import os
import sys
import time
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ui_components as ui


def _sample_candles(n=60):
    now = int(time.time())
    ts = [now - (n - i) * 900 for i in range(n)]
    dt = pd.to_datetime(ts, unit="s", utc=True)
    close = 90000.0 + np.linspace(-200, 300, n)
    return pd.DataFrame({
        "time": [t * 1000 for t in ts],
        "dt": dt,
        "open": close - 25.0,
        "high": close + 60.0,
        "low": close - 60.0,
        "close": close,
        "volume": np.full(n, 250.0),
        "ema20": close - 10.0,
        "ema50": close - 40.0,
        "ema200": close - 100.0,
    })


def test_chart_returns_none_on_empty_df():
    assert ui.chart_overview_live_trading(pd.DataFrame(), "B-BTC_USDT", "15M", "15-Minute MACD Strategy") is None
    assert ui.chart_overview_live_trading(None, "B-BTC_USDT", "15M", "15-Minute MACD Strategy") is None


def test_chart_flat_no_open_positions():
    df = _sample_candles()
    fig = ui.chart_overview_live_trading(
        df=df,
        pair="B-BTC_USDT",
        interval_label="15M",
        strategy_name="15-Minute MACD Strategy",
        open_positions=[],
        recent_closed=[],
        current_price=90250.0,
    )
    assert fig is not None
    trace_names = [t.name for t in fig.data]
    assert "Completed" in trace_names
    assert "Forming (Live)" in trace_names
    assert "Volume" in trace_names
    # No fabricated entry markers when flat
    assert not any(n and n.startswith("Entry #") for n in trace_names)


def test_chart_multiple_positions_breakeven_and_recent_exit():
    df = _sample_candles()
    t0 = float(df["dt"].iloc[10].timestamp())
    t1 = float(df["dt"].iloc[30].timestamp())
    t2 = float(df["dt"].iloc[45].timestamp())

    open_positions = [
        {
            "id": 101,
            "market": "B-BTC_USDT",
            "side": "LONG",
            "entry": 90000.0,
            "stop": 90000.0,       # breakeven activated
            "initial_stop": 89500.0,
            "take_profit": 91000.0,
            "opened_at": t1,
        },
        {
            "id": 102,
            "market": "B-BTC_USDT",
            "side": "SHORT",
            "entry": 90300.0,
            "stop": 90600.0,
            "initial_stop": 90600.0,
            "take_profit": 89700.0,
            "opened_at": t2,
        },
    ]
    recent_closed = [
        {
            "id": 99,
            "market": "B-BTC_USDT",
            "side": "LONG",
            "entry": 89800.0,
            "exit": 90400.0,
            "opened_at": t0,
            "closed_at": t1,
            "pnl": 55.0,
            "reason": "take_profit",
        }
    ]
    fig = ui.chart_overview_live_trading(
        df=df,
        pair="B-BTC_USDT",
        interval_label="15M",
        strategy_name="15-Minute MACD Strategy",
        open_positions=open_positions,
        recent_closed=recent_closed,
        current_price=90280.0,
    )
    assert fig is not None
    trace_names = [t.name for t in fig.data]
    assert "Entry #101 LONG" in trace_names
    assert "Entry #102 SHORT" in trace_names
    assert "Last Closed Entry (LONG)" in trace_names
    assert "Last Exit (take_profit)" in trace_names
    # Verify annotations include Entry, BE, SL, TP, and Market labels on right side
    ann_texts = " | ".join(a.text for a in fig.layout.annotations if getattr(a, "text", None))
    assert "Entry (#101 LONG)" in ann_texts
    assert "BE (#101 LONG)" in ann_texts
    assert "TP (#101 LONG)" in ann_texts
    assert "SL (#102 SHORT)" in ann_texts
    assert "Market:" in ann_texts
