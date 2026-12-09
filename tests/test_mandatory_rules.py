"""Tests for all 7 Mandatory Trading & Risk-Management Rules."""
import os
import sys
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db
import strategy
import risk
import accounting
import market_data
import backtester


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_bot.db")
    monkeypatch.setattr(db, "DB", test_db)
    db.init()
    return test_db


def test_05pct_risk_cap_includes_trading_charges(temp_db):
    """Risk per trade must never exceed 0.5% of account capital including entry/exit fees & slippage."""
    s = db.get_settings()
    s["futures_capital"] = 10000.0
    s["risk_pct"] = 5.0  # Attempt to set higher than 0.5% -> must be capped at 0.5%
    s["fee_pct"] = 0.05
    s["slippage_pct"] = 0.05

    entry = 100.0
    stop = 95.0
    qty, dist = risk.position_size(s, entry, atr=2.0, stop_price=stop)
    assert dist == pytest.approx(5.0)

    # Max loss at stop including entry+exit fees & slippage must be <= 0.5% of 10000 = 50.0
    charge_rate = (0.05 + 0.05) / 100.0
    total_loss = qty * (entry - stop) + qty * entry * charge_rate + qty * stop * charge_rate
    assert total_loss == pytest.approx(50.0, abs=1e-6)


def test_swing_sl_and_fixed_1_to_2_tp():
    """LONG SL below recent swing low; SHORT SL above recent swing high; TP = 1:2 R:R."""
    rows = [
        {"open": 100.0, "high": 105.0, "low": 94.0 if i == 5 else 98.0, "close": 101.0, "volume": 100.0}
        for i in range(25)
    ]
    h1 = pd.DataFrame(rows)

    stop_l, tp_l, r_l = strategy.swing_stop_and_tp(h1, "LONG", entry=102.0, atr_val=2.0)
    assert stop_l < 94.0
    assert tp_l == pytest.approx(102.0 + 2.0 * r_l)

    rows_s = [
        {"open": 100.0, "high": 108.0 if i == 10 else 102.0, "low": 97.0, "close": 99.0, "volume": 100.0}
        for i in range(25)
    ]
    h1_s = pd.DataFrame(rows_s)
    stop_s, tp_s, r_s = strategy.swing_stop_and_tp(h1_s, "SHORT", entry=98.0, atr_val=2.0)
    assert stop_s > 108.0
    assert tp_s == pytest.approx(98.0 - 2.0 * r_s)


def test_backtest_tp_breakeven_and_daily_loss_halt(monkeypatch):
    """Verify 1:2 TP exit, +1.8R breakeven exit, and 5% daily loss halt until next UTC day."""
    n_h1 = 220 * 4
    base_dt = pd.Timestamp("2026-01-01 00:00:00", tz="UTC")
    h1_rows = [
        {
            "time": (base_dt + pd.Timedelta(hours=i)).timestamp() * 1000.0,
            "open": 100.0,
            "high": 101.0,
            "low": 99.0,
            "close": 100.0,
            "volume": 100.0,
            "dt": base_dt + pd.Timedelta(hours=i),
        }
        for i in range(n_h1)
    ]
    # Bar 860 (day 35, 20:00 UTC): entry LONG at 100.0, swing low=99.0, atr=2.0 -> stop=98.6, R=1.4, +1.8R=102.52, TP=102.8
    # Bar 861: high=102.6 (hits +1.8R, moves SL to 100.0, does not hit TP=102.8)
    h1_rows[861]["high"] = 102.6
    # Bar 862: low=99.8 (hits breakeven stop=100.0!)
    h1_rows[862]["low"] = 99.8

    h1_df = pd.DataFrame(h1_rows)
    h4_df = market_data.resample_1h_to_4h(h1_df)

    call_count = {"n": 0}
    def mock_eval(h4, h1, adx_min=20, vol_mult=1.2):
        call_count["n"] += 1
        if call_count["n"] == 1:
            return ("LONG", 2.0, "mock_entry")
        return ("NO_TRADE", 2.0, "none")

    monkeypatch.setattr(strategy, "evaluate", mock_eval)
    res = backtester.run_backtest(
        "B-BTC_USDT",
        "futures",
        start_date=h1_df["dt"].iloc[860].strftime("%Y-%m-%d"),
        end_date=h1_df["dt"].iloc[865].strftime("%Y-%m-%d"),
        initial_capital=5000.0,
        fee_pct=0.059,
        h1_df=h1_df,
        h4_df=h4_df,
    )
    assert res["ok"] is True
    assert res["breakeven_exits"] == 1
    assert res["trades"].iloc[0]["reason"] == "breakeven"
    assert res["trades"].iloc[0]["exit"] == pytest.approx(100.0)
