"""Tests for Step 5: Position Sizing, 3x Leverage Cap, Margin, and Risk Enforcement Audit."""
from datetime import datetime
import os
import sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import accounting
import compounding
import db
import risk
import trading_config as tc


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_step5_risk.db")
    monkeypatch.setattr(db, "DB", test_db)
    db.init()
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('futures_capital', '10000')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('spot_capital', '0')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('capital', '10000')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('fee_pct', '0.059')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('slippage_pct', '0.05')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('funding_rate_pct', '0.01')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('daily_loss_pct', '3.0')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('risk_pct', '0.5')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('max_leverage', '3')")
    return test_db


def _ist_ts(y, m, d, hh=12, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=compounding.IST).timestamp()


def test_long_and_short_sizing_05pct_and_different_stop_distances():
    base_cfg = {
        "paper_capital": 10000.0,
        "risk_pct": 0.5,
        "daily_loss_pct": 3.0,
        "fee_pct": 0.059,
        "slippage_pct": 0.05,
        "funding_rate_pct": 0.01,
        "max_leverage": 3.0,
    }
    # LONG: entry=50000, stop=49500 (dist=500)
    res_l = tc.calculate_planned_risk_and_sizing(base_cfg, 50000.0, 49500.0)
    assert res_l["ok"] is True
    assert res_l["planned_risk_usdt"] == 50.0
    assert res_l["total_estimated_risk_usdt"] <= 50.0 + 1e-6

    # SHORT: entry=50000, stop=50500 (dist=500)
    res_s = tc.calculate_planned_risk_and_sizing(base_cfg, 50000.0, 50500.0)
    assert res_s["ok"] is True
    assert res_s["total_estimated_risk_usdt"] <= 50.0 + 1e-6
    assert res_s["qty"] < res_l["qty"]  # exit fee/slippage on higher stop slightly increases per-unit loss

    # Wider stop -> smaller quantity
    res_wide = tc.calculate_planned_risk_and_sizing(base_cfg, 50000.0, 48000.0)
    assert res_wide["ok"] is True
    assert res_wide["qty"] < res_l["qty"]


def test_3x_leverage_cap_high_costs_min_qty_and_invalid_stops():
    cfg = {
        "paper_capital": 10000.0,
        "risk_pct": 0.5,
        "daily_loss_pct": 3.0,
        "fee_pct": 0.059,
        "slippage_pct": 0.05,
        "funding_rate_pct": 0.01,
        "max_leverage": 10.0,  # Must be capped at 3x!
    }
    # Tight stop hits 3x leverage cap: max notional = 30,000 USDT
    res_tight = tc.calculate_planned_risk_and_sizing(cfg, 50000.0, 49990.0)
    assert res_tight["ok"] is True
    assert res_tight["notional_usdt"] <= 30000.0 + 1e-6

    # High trading costs reduce quantity while keeping total estimated risk <= 50 USDT
    res_high_cost = tc.calculate_planned_risk_and_sizing({**cfg, "fee_pct": 1.0, "slippage_pct": 0.5}, 50000.0, 49500.0)
    assert res_high_cost["ok"] is True
    assert res_high_cost["total_estimated_risk_usdt"] <= 50.0 + 1e-6

    # Minimum quantity / notional rejection
    res_min = tc.calculate_planned_risk_and_sizing({**cfg, "paper_capital": 1.0}, 50000.0, 49500.0)
    assert res_min["ok"] is False
    assert res_min["qty"] == 0.0

    # Invalid / missing / zero / negative / excessively wide stops
    for bad_stop in (None, float("nan"), 0.0, -100.0, 50000.0, 10000.0):
        res_bad = tc.calculate_planned_risk_and_sizing(cfg, 50000.0, bad_stop)
        assert res_bad["ok"] is False
        assert res_bad["qty"] == 0.0


def test_margin_limit_daily_loss_consecutive_losses_and_restart_persistence(temp_db):
    s = db.get_settings()
    now_ts = _ist_ts(2026, 12, 15, 14, 0)
    compounding.sync_daily_compounding(s, now_ts=now_ts)

    # Insufficient margin rejected
    ok_m, reasons_m = risk.can_open_new_trade(s, [], "futures", required_margin=15000.0, current_prices={"B-BTC_USDT": 50000.0})
    assert ok_m is False
    assert any("margin" in r.lower() for r in reasons_m)

    # Consecutive losing trades totaling -310 USDT (> 3% of 10,000 = 300 USDT limit)
    for idx, pnl in enumerate((-160.0, -150.0)):
        with db.conn() as c:
            c.execute(
                """INSERT INTO trades(
                    opened_at, closed_at, market, market_type, side, entry, stop,
                    qty, exit, pnl, fees, slippage, funding, status, reason
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (now_ts - 3600 + idx * 600, now_ts - 1800 + idx * 600, "B-BTC_USDT", "futures", "LONG", 50000.0, 49500.0, 0.1, 48500.0, pnl, 5.0, 4.0, 1.0, "CLOSED", "stop"),
            )

    # Re-fetch from DB (simulating restart recovery) -> daily loss limit remains breached
    s_reloaded = db.get_settings()
    trades_reloaded = db.get_trades()
    bd = risk.daily_pnl_breakdown(s_reloaded, trades=trades_reloaded, current_prices={"B-BTC_USDT": 50000.0}, now_ts=now_ts)
    assert bd["daily_loss_limit"] == pytest.approx(300.0)
    assert bd["total_daily_pnl"] == pytest.approx(-310.0)
    assert bd["breached"] is True

    # Multiple signals in same cycle cannot bypass daily loss limit
    for _ in range(3):
        allowed, reasons = risk.can_open_new_trade(s_reloaded, trades_reloaded, "futures", required_margin=500.0, current_prices={"B-BTC_USDT": 50000.0}, now_ts=now_ts)
        assert allowed is False
        assert any("daily loss limit" in r.lower() for r in reasons)
