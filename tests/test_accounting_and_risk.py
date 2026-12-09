"""Stage 2 Tests — Areas 1 & 2: Accounting integrity and risk controls."""
import os
import sys
import time
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db
import accounting
import risk


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_bot.db")
    monkeypatch.setattr(db, "DB", test_db)
    db.init()
    db.set_setting("fee_pct", 0.059)
    return test_db


def test_accounting_fees_slippage_funding_equity_reconciliation(temp_db):
    """Verify entry/exit fees, slippage, 8h funding intervals, realized/unrealized P&L, and equity reconciliation."""
    s = db.get_settings()
    s["spot_capital"] = 5000.0
    s["futures_capital"] = 5000.0
    s["fee_pct"] = 0.1        # 0.1% per side
    s["slippage_pct"] = 0.05  # 0.05% per side
    s["funding_rate_pct"] = 0.02  # 0.02% per 8h
    s["max_leverage"] = 4.0

    # Open a Futures LONG: entry=2000, qty=2.0 => notional=4000, margin=1000
    fid = accounting.open_paper_trade(s, "B-ETH_USDT", "futures", "LONG", 2000.0, 1900.0, 2.0, "breakout")
    t = db.get_trade_by_id(fid)
    assert t["entry_fee"] == pytest.approx(4.0)   # 4000 * 0.1%
    assert t["slippage"] == pytest.approx(2.0)    # 4000 * 0.05%
    assert t["margin_used"] == pytest.approx(1000.0)
    assert t["leverage"] == pytest.approx(4.0)

    # Simulate 16 hours elapsed (2 funding intervals of 8h)
    now_ts = t["opened_at"] + 16 * 3600.0
    enriched = accounting.enrich_open_position(t, 2100.0, s, now_ts=now_ts)
    # Gross unrealized = (2100 - 2000) * 2 = 200
    # Funding = 4000 * 0.0002 * 2 = 1.60
    # Est exit fee = 4200 * 0.001 = 4.20; Est exit slip = 4200 * 0.0005 = 2.10
    # Net unrealized = 200 - 4.0 - 2.0 - 4.20 - 2.10 - 1.60 = 186.10
    assert enriched["unrealized_gross"] == pytest.approx(200.0)
    assert enriched["funding_accrued"] == pytest.approx(1.60, abs=1e-4)
    assert enriched["est_exit_fee"] == pytest.approx(4.20)
    assert enriched["unrealized_net"] == pytest.approx(186.10, abs=1e-3)

    # Equity reconciliation before close
    analytics_open = accounting.compute_analytics(s, [t], {"B-ETH_USDT": 2100.0}, now_ts=now_ts)
    assert analytics_open["futures"]["equity"] == pytest.approx(5000.0 + 186.10, abs=1e-3)

    # Close at 2100.0 at the exact same timestamp (monkeypatch time.time)
    orig_time = accounting.time.time
    accounting.time.time = lambda: now_ts
    try:
        realized = accounting.close_paper_trade(s, t, 2100.0, "target")
    finally:
        accounting.time.time = orig_time

    assert realized == pytest.approx(186.10, abs=1e-3)
    closed_t = db.get_trade_by_id(fid)
    assert closed_t["status"] == "CLOSED"
    assert closed_t["fees"] == pytest.approx(8.20)
    assert closed_t["slippage"] == pytest.approx(4.10)
    assert closed_t["funding"] == pytest.approx(1.60, abs=1e-4)

    analytics_closed = accounting.compute_analytics(s, [closed_t], {"B-ETH_USDT": 2100.0}, now_ts=now_ts)
    assert analytics_closed["futures"]["equity"] == pytest.approx(5000.0 + realized, abs=1e-3)
    assert analytics_closed["futures"]["used_margin"] == pytest.approx(0.0)


def test_duplicate_trade_closure_prevented(temp_db):
    """Closing an already-closed trade must not overwrite its exit price, timestamp, or P&L."""
    s = db.get_settings()
    tid = accounting.open_paper_trade(s, "B-BTC_USDT", "futures", "LONG", 50000.0, 49000.0, 0.1, "test")
    t = db.get_trade_by_id(tid)

    first_pnl = accounting.close_paper_trade(s, t, 51000.0, "stop")
    assert first_pnl is not None
    after_first = db.get_trade_by_id(tid)

    # Attempt duplicate closure at a completely different price
    second_pnl = accounting.close_paper_trade(s, t, 40000.0, "duplicate")
    assert second_pnl is None
    after_second = db.get_trade_by_id(tid)

    assert after_second["exit"] == after_first["exit"]
    assert after_second["pnl"] == after_first["pnl"]
    assert after_second["reason"] == "stop"


def test_daily_loss_limit_includes_unrealized_losses(temp_db):
    """Daily loss limit must include unrealized P&L + fees + funding and block new entries."""
    s = db.get_settings()
    s["daily_loss_pct"] = 2.0  # 2% of 10,000 = 200 USDT limit
    s["max_open_positions"] = 5

    # Open a Futures LONG at 50000, qty=0.1 (notional=5000)
    accounting.open_paper_trade(s, "B-BTC_USDT", "futures", "LONG", 50000.0, 47000.0, 0.1, "test")
    trades = db.get_trades()

    # Price drops to 47500 -> gross unrealized = -250 USDT (breaches -200 daily limit)
    prices = {"B-BTC_USDT": 47500.0}
    breakdown = risk.daily_pnl_breakdown(s, trades=trades, current_prices=prices)
    assert breakdown["realized_daily_pnl"] == 0.0
    assert breakdown["unrealized_daily_pnl"] < -240.0
    assert breakdown["breached"] is True

    allowed, reasons = risk.can_open_new_trade(s, trades, "futures", 500.0, market_stale=False, current_prices=prices)
    assert allowed is False
    assert any("Daily loss limit" in r for r in reasons)


def test_risk_exposure_position_limits_and_margin_separation(temp_db):
    """Verify max open positions, max exposure, Spot cash check, and Futures margin check."""
    s = db.get_settings()
    s["spot_capital"] = 1000.0
    s["futures_capital"] = 1000.0
    s["capital"] = 2000.0
    s["max_open_positions"] = 2
    s["max_exposure_pct"] = 150.0  # max 3000 notional across accounts

    # 1. Spot insufficient cash (Spot only has 1000)
    allowed, reasons = risk.can_open_new_trade(s, [], "spot", 1200.0, market_stale=False, current_prices={})
    assert allowed is False
    assert any("Spot available cash" in r for r in reasons)

    # 2. Futures insufficient margin (Futures only has 1000)
    allowed, reasons = risk.can_open_new_trade(s, [], "futures", 1200.0, market_stale=False, current_prices={})
    assert allowed is False
    assert any("Futures available margin" in r for r in reasons)

    # 3. Open 2 positions -> hits max_open_positions = 2
    accounting.open_paper_trade(s, "B-BTC_USDT", "spot", "LONG", 50000.0, 49000.0, 0.01, "s1")
    accounting.open_paper_trade(s, "B-ETH_USDT", "futures", "SHORT", 3000.0, 3100.0, 0.2, "f1")
    trades = db.get_trades()
    prices = {"B-BTC_USDT": 50000.0, "B-ETH_USDT": 3000.0}

    allowed, reasons = risk.can_open_new_trade(s, trades, "futures", 100.0, market_stale=False, current_prices=prices)
    assert allowed is False
    assert any("Max open positions" in r for r in reasons)
