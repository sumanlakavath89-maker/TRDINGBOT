"""Validation tests for CoinDCX Paper Trading Bot backend & accounting."""
import os
import sys
import time
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db
import accounting
import risk
import market_data


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_bot.db")
    monkeypatch.setattr(db, "DB", test_db)
    db.init()
    db.set_setting("fee_pct", 0.05)
    return test_db


def test_settings_defaults_and_validation(temp_db):
    s = db.get_settings()
    assert s["running"] is False
    assert s["spot_capital"] == 5000.0
    assert s["futures_capital"] == 5000.0

    ok, errs = db.validate_settings(s)
    assert ok is True
    assert errs == []

    bad = {**s, "risk_pct": 50.0, "pair": "INVALID"}
    ok, errs = db.validate_settings(bad)
    assert ok is False
    assert len(errs) >= 2


def test_spot_and_futures_separation_and_pnl(temp_db):
    s = db.get_settings()
    # Spot long-only enforcement
    with pytest.raises(ValueError):
        accounting.open_paper_trade(s, "B-BTC_USDT", "spot", "SHORT", 50000.0, 51000.0, 0.01, "test")

    # Open 1 Spot LONG and 1 Futures SHORT
    spot_id = accounting.open_paper_trade(s, "B-BTC_USDT", "spot", "LONG", 50000.0, 49000.0, 0.02, "pullback")
    fut_id = accounting.open_paper_trade(s, "B-ETH_USDT", "futures", "SHORT", 3000.0, 3100.0, 1.0, "breakdown")

    trades = db.get_trades()
    assert len(trades) == 2

    prices = {"B-BTC_USDT": 51000.0, "B-ETH_USDT": 2900.0}
    analytics = accounting.compute_analytics(s, trades, prices)

    # Spot check: entry notional = 1000, entry fee = 0.5, entry slip = 0.5
    spot = analytics["spot"]
    assert spot["starting_capital"] == 5000.0
    assert spot["invested_amount"] == pytest.approx(1000.0)
    assert spot["available_cash"] == pytest.approx(5000.0 - 1000.0 - 0.5 - 0.5)
    # Gross unrealized = (51000 - 50000) * 0.02 = +20.0
    assert spot["unrealized_gross"] == pytest.approx(20.0)
    # Net unrealized = 20.0 - 0.5 - 0.5 - (51000*0.02*0.0005) - (51000*0.02*0.0005) = 20 - 1 - 1.02 = 17.98
    assert spot["unrealized_pnl"] == pytest.approx(17.98, abs=0.05)

    # Futures check: entry notional = 3000, lev = 3x => margin = 1000
    fut = analytics["futures"]
    assert fut["starting_capital"] == 5000.0
    assert fut["used_margin"] == pytest.approx(1000.0)
    assert fut["unrealized_gross"] == pytest.approx(100.0)

    # Close spot trade at 51000 and verify realized P&L matches unrealized net P&L
    spot_trade = db.get_trade_by_id(spot_id)
    realized = accounting.close_paper_trade(s, spot_trade, 51000.0, "manual close")
    assert realized == pytest.approx(17.98, abs=0.05)

    # Close futures trade at 2900
    fut_trade = db.get_trade_by_id(fut_id)
    fut_realized = accounting.close_paper_trade(s, fut_trade, 2900.0, "stop")
    assert fut_realized > 90.0


def test_daily_loss_limit_and_risk_blocking(temp_db):
    s = db.get_settings()
    s["daily_loss_pct"] = 2.0  # 2% of 10000 = 200 USDT limit

    # Open and close a losing trade of -250 USDT
    tid = accounting.open_paper_trade(s, "B-BTC_USDT", "futures", "LONG", 50000.0, 49000.0, 0.25, "test")
    t = db.get_trade_by_id(tid)
    accounting.close_paper_trade(s, t, 49000.0, "stop")

    trades = db.get_trades()
    assert risk.daily_limit_hit(s, current_prices={}) is True

    allowed, reasons = risk.can_open_new_trade(s, trades, "futures", 500.0, market_stale=False, current_prices={})
    assert allowed is False
    assert any("Daily loss limit" in r for r in reasons)

    # Also test stale market data blocking
    allowed2, reasons2 = risk.can_open_new_trade(s, [], "futures", 500.0, market_stale=True, current_prices={})
    assert allowed2 is False
    assert any("stale" in r.lower() for r in reasons2)
