"""Stage 4 Regression Tests: historical pagination, caching, validation, and walk-forward."""
import os
import sys
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import market_data
import backtester


def test_validate_candle_series_detects_gaps_duplicates_and_bad_ohlc():
    base = 1700000000000.0
    df = pd.DataFrame([
        {"time": base, "open": 100.0, "high": 102.0, "low": 99.0, "close": 101.0, "volume": 10.0},
        {"time": base + 3600000.0, "open": 101.0, "high": 103.0, "low": 100.0, "close": 102.0, "volume": 12.0},
        # Duplicate timestamp + 2-hour gap + invalid high < low
        {"time": base + 3600000.0, "open": 101.0, "high": 103.0, "low": 100.0, "close": 102.0, "volume": 12.0},
        {"time": base + 10800000.0, "open": 102.0, "high": 98.0, "low": 101.0, "close": 100.0, "volume": 15.0},
    ])
    rep = market_data.validate_candle_series(df, "1h")
    assert rep["ok"] is False
    assert rep["duplicate_timestamps"] == 1
    assert rep["gap_count"] == 1
    assert rep["missing_bars"] == 1
    assert rep["invalid_ohlc"] == 1


def test_fetch_historical_candles_pagination_and_cache(tmp_path, monkeypatch):
    calls = []
    now_ms = int(market_data.time.time() * 1000)

    class MockResp:
        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    def mock_get(url, params=None, timeout=20):
        calls.append(params)
        s_ms = int(params["startTime"])
        e_ms = int(params["endTime"])
        # Return 2 hourly candles inside [s_ms, e_ms]
        return MockResp([
            {"time": e_ms - 3600000, "open": 100, "high": 101, "low": 99, "close": 100.5, "volume": 50},
            {"time": s_ms, "open": 99, "high": 100, "low": 98, "close": 99.5, "volume": 40},
        ])

    monkeypatch.setattr(market_data.requests, "get", mock_get)
    monkeypatch.setattr(market_data.time, "sleep", lambda x: None)
    monkeypatch.setattr(market_data.time, "time", lambda: now_ms / 1000.0)

    cdir = str(tmp_path / "cache")
    df1 = market_data.fetch_historical_candles("B-BTC_USDT", interval="1h", days=10, use_cache=True, cache_dir=cdir)
    assert not df1.empty
    assert len(calls) >= 1
    assert os.path.exists(os.path.join(cdir, "B-BTC_USDT_1h.csv"))

    # Second call within cache window must not hit requests.get
    prev_calls = len(calls)
    df2 = market_data.fetch_historical_candles("B-BTC_USDT", interval="1h", days=10, use_cache=True, cache_dir=cdir)
    assert len(calls) == prev_calls
    assert len(df2) == len(df1)


def test_walk_forward_chronological_windows():
    start_ts = 1700000000.0
    n_h1 = 240 * 4
    h1_rows = [
        {
            "time": (start_ts + i * 3600.0) * 1000.0,
            "open": 100.0 + i * 0.1,
            "high": 100.5 + i * 0.1,
            "low": 99.5 + i * 0.1,
            "close": 100.2 + i * 0.1,
            "volume": 500.0,
        }
        for i in range(n_h1)
    ]
    h1_df = pd.DataFrame(h1_rows)
    h1_df["dt"] = pd.to_datetime(h1_df["time"] / 1000.0, unit="s", utc=True)
    h4_df = market_data.resample_1h_to_4h(h1_df)

    w1_start = h1_df["dt"].iloc[860].strftime("%Y-%m-%d")
    w1_end = h1_df["dt"].iloc[900].strftime("%Y-%m-%d")
    w2_start = h1_df["dt"].iloc[901].strftime("%Y-%m-%d")
    w2_end = h1_df["dt"].iloc[-1].strftime("%Y-%m-%d")

    wf = backtester.run_walk_forward(
        "B-BTC_USDT",
        "futures",
        h1_df,
        h4_df,
        [("W1", w1_start, w1_end), ("W2", w2_start, w2_end)],
        initial_capital=5000.0,
        fee_pct=0.059,
    )
    assert len(wf) == 2
    assert wf[0]["ok"] is True
    assert wf[1]["ok"] is True
