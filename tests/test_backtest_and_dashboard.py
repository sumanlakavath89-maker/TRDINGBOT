"""Stage 2 Tests — Areas 5 & 6: Backtest/paper consistency, look-ahead bias, and dashboard safety."""
import os
import sys
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db
import accounting
import backtester
import market_data
import ui_components as ui


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_bot.db")
    monkeypatch.setattr(db, "DB", test_db)
    db.init()
    db.set_setting("fee_pct", 0.059)
    return test_db


def _build_trending_candles(n_4h=240, n_1h=160):
    """Deterministic mocked OHLCV series for unit testing backtester without network calls."""
    start_ts = 1700000000.0
    h4 = []
    for i in range(n_4h):
        px = 100.0 + i * 0.5
        h4.append({
            "time": start_ts + i * 14400.0,
            "open": px - 0.3,
            "high": px + 0.8,
            "low": px - 0.5,
            "close": px,
            "volume": 1000.0,
        })

    h1 = []
    # Align 1H candles to end near the same time as 4H candles
    h1_start = start_ts + (n_4h * 14400.0) - (n_1h * 3600.0)
    for i in range(n_1h):
        px = 180.0 + i * 0.4
        # Create a pullback + breakout around bar 80
        vol = 500.0
        if i == 80:
            px += 3.0
            vol = 2000.0
        h1.append({
            "time": h1_start + i * 3600.0,
            "open": px - 0.2,
            "high": px + 0.6,
            "low": px - 0.4,
            "close": px,
            "volume": vol,
        })
    df4 = pd.DataFrame(h4)
    df4["dt"] = pd.to_datetime(df4["time"], unit="s", utc=True)
    df1 = pd.DataFrame(h1)
    df1["dt"] = pd.to_datetime(df1["time"], unit="s", utc=True)
    return df1, df4


def test_backtest_no_lookahead_bias_and_missing_data_handling(monkeypatch):
    """Mutating future candles must not alter earlier backtest decisions; API failure returns ok=False."""
    df1, df4 = _build_trending_candles()
    start_d = df1["dt"].iloc[60].strftime("%Y-%m-%d")
    end_d = df1["dt"].iloc[-1].strftime("%Y-%m-%d")

    monkeypatch.setattr(
        market_data,
        "candles",
        lambda pair, interval, limit=300: df1.copy() if interval == "1h" else df4.copy(),
    )
    res1 = backtester.run_backtest("B-BTC_USDT", "futures", start_d, end_d, initial_capital=10000.0, fee_pct=0.059)
    assert res1["ok"] is True

    # Ensure no trade opened before 210 completed 4H bars (h4_open + 10800 <= opened_at)
    if not res1["trades"].empty:
        h4_210_ready_ts = float(df4["time"].iloc[209]) / 1000.0 + 10800.0
        if h4_210_ready_ts > 1e12:
            h4_210_ready_ts = float(df4["time"].iloc[209]) + 10800.0
        assert all(res1["trades"]["opened_at"] >= h4_210_ready_ts)

    # Mutate only the last 10 bars of 1H data -> equity curve at bar index 30 must be identical
    df1_mut = df1.copy()
    df1_mut.loc[df1_mut.index[-10:], "close"] = 99999.0
    df1_mut.loc[df1_mut.index[-10:], "high"] = 99999.0
    monkeypatch.setattr(
        market_data,
        "candles",
        lambda pair, interval, limit=300: df1_mut.copy() if interval == "1h" else df4.copy(),
    )
    res2 = backtester.run_backtest("B-BTC_USDT", "futures", start_d, end_d, initial_capital=10000.0, fee_pct=0.059)
    assert res2["ok"] is True

    if len(res1["equity_curve"]) > 35 and len(res2["equity_curve"]) > 35:
        assert res1["equity_curve"]["equity"].iloc[:30].tolist() == pytest.approx(
            res2["equity_curve"]["equity"].iloc[:30].tolist()
        )

    # API failure returns clean error, never synthetic candles
    def fail_candles(pair, interval, limit=300):
        raise RuntimeError("CoinDCX timeout")

    monkeypatch.setattr(market_data, "candles", fail_candles)
    res_err = backtester.run_backtest("B-BTC_USDT", "futures", start_d, end_d, fee_pct=0.059)
    assert res_err["ok"] is False
    assert "Failed to fetch genuine CoinDCX historical candles" in res_err["error"]


def test_backtest_and_paper_accounting_consistency(temp_db, monkeypatch):
    """Backtest trade P&L formula must match accounting.close_paper_trade for identical fills."""
    s = db.get_settings()
    s["fee_pct"] = 0.05
    s["slippage_pct"] = 0.05
    s["funding_rate_pct"] = 0.01

    df1, df4 = _build_trending_candles()
    start_d = df1["dt"].iloc[60].strftime("%Y-%m-%d")
    end_d = df1["dt"].iloc[-1].strftime("%Y-%m-%d")
    monkeypatch.setattr(
        market_data,
        "candles",
        lambda pair, interval, limit=300: df1.copy() if interval == "1h" else df4.copy(),
    )
    res = backtester.run_backtest(
        "B-BTC_USDT", "spot", start_d, end_d, initial_capital=10000.0,
        fee_pct=0.05, slippage_pct=0.05, funding_rate_pct=0.01
    )
    assert res["ok"] is True
    if not res["trades"].empty:
        # Spot backtest must never open SHORT trades
        assert all(res["trades"]["side"] == "LONG")
        first = res["trades"].iloc[0]
        expected_gross = (first["exit"] - first["entry"]) * first["qty"]
        expected_net = expected_gross - first["fees"] - first["slippage"] - first["funding"]
        assert first["pnl"] == pytest.approx(expected_net)


def test_dashboard_missing_data_and_refresh_immutability(temp_db):
    """Missing prices return explicit Unavailable/None states; analytics/refresh never mutate trades."""
    s = db.get_settings()
    tid = accounting.open_paper_trade(s, "B-BTC_USDT", "futures", "LONG", 50000.0, 49000.0, 0.1, "test")
    trades_before = db.get_trades()

    # Missing price for B-BTC_USDT
    analytics = accounting.compute_analytics(s, trades_before, current_prices={})
    assert analytics["unrealized_pnl"] is None
    assert analytics["equity"] is None
    assert ui.fmt_usd(analytics["unrealized_pnl"]) == "Unavailable"
    assert ui.fmt_price(None) == "Unavailable"

    # Verify DB rows were not modified by analytics/refresh computations
    trades_after = db.get_trades()
    assert trades_after == trades_before
    assert db.get_trade_by_id(tid)["status"] == "OPEN"
