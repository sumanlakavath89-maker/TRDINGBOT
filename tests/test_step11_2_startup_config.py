"""Tests for Step 11.2: Interactive Paper Trading Startup Configuration, Validation, RR TP, and Max Total Loss."""
from datetime import datetime
import os
import sys
import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bot
import compounding
import db
import risk
import strategy_registry as sreg
import trading_config as tc


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_step11_2.db")
    monkeypatch.setattr(db, "DB", test_db)
    db.init()
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('running', '1')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('fee_pct', '0.059')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('slippage_pct', '0.05')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('max_leverage', '3')")
    return test_db


def test_validation_cancellation_and_persistence(temp_db, tmp_path, monkeypatch):
    assert tc.PAPER_ONLY is True and tc.LIVE_EXECUTION_ENABLED is False

    # 1. Invalid inputs rejected
    bad = dict(tc.TRADING_CONFIG_DEFAULTS)
    bad["risk_pct"] = 6.0  # > 5.0% max validation limit
    ok, _ = tc.validate_trading_config(bad)
    assert ok is False

    bad2 = dict(tc.TRADING_CONFIG_DEFAULTS)
    bad2["daily_loss_pct"] = 12.0
    bad2["max_total_loss_pct"] = 10.0  # < daily_loss_pct
    ok2, _ = tc.validate_trading_config(bad2)
    assert ok2 is False

    # 2. User cancels confirmation -> settings unchanged, runner aborted
    answers = iter(["5000", "2", "3", "10", "0.5", "n"])
    ok_p, cfg_p = bot.prompt_startup_configuration(input_fn=lambda _: next(answers))
    assert ok_p is False and cfg_p is None
    assert tc.get_trading_config()["paper_capital"] == 10000.0

    # Interactive run_forever aborts when cancelled
    lock_path = str(tmp_path / "cancel.lock")
    monkeypatch.setattr("builtins.input", lambda _: "n")
    assert bot.run_forever(interval_sec=0.01, lock_path=lock_path, interactive=True) == 1
    assert not os.path.exists(lock_path)

    # 3. User confirms valid config -> persisted safely
    answers_ok = iter(["5000", "4", "3", "12", "0.4", "y"])
    ok_y, cfg_y = bot.prompt_startup_configuration(input_fn=lambda _: next(answers_ok))
    assert ok_y is True
    assert cfg_y["paper_capital"] == pytest.approx(5000.0)
    assert cfg_y["rr_ratio"] == pytest.approx(4.0)
    assert cfg_y["daily_loss_pct"] == pytest.approx(3.0)
    assert cfg_y["max_total_loss_pct"] == pytest.approx(12.0)
    assert cfg_y["risk_pct"] == pytest.approx(0.4)


def test_restart_preserves_compounded_capital_and_rr_updates_tp(temp_db, monkeypatch):
    # Initialize new account at 5000 USDT, RR 1:4
    cfg = {**tc.TRADING_CONFIG_DEFAULTS, "paper_capital": 5000.0, "rr_ratio": 4.0, "daily_loss_pct": 3.0, "max_total_loss_pct": 15.0}
    ok, _ = tc.save_trading_config(cfg)
    assert ok is True

    # Simulate Day 1 closed trade (+500 net) -> compounded capital = 5500
    t0 = datetime(2026, 12, 10, 12, 0, tzinfo=compounding.IST).timestamp()
    with db.conn() as c:
        c.execute(
            """INSERT INTO trades(opened_at, closed_at, market, market_type, side, entry, stop, qty, exit, pnl, fees, slippage, funding, status, reason)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (t0 - 3600, t0, "B-BTC_USDT", "futures", "LONG", 50000.0, 49500.0, 0.1, 55000.0, 500.0, 5.0, 4.0, 1.0, "CLOSED", "take_profit"),
        )
    s = db.get_settings()
    compounding.sync_daily_compounding(s, now_ts=t0)

    # Saving new RR/risk on restart MUST NOT reset futures_capital or compounded history
    ok2, _ = tc.save_trading_config({**cfg, "paper_capital": 99999.0, "rr_ratio": 2.0})
    assert ok2 is True
    assert float(db.get_settings()["futures_capital"]) == pytest.approx(5000.0)
    assert tc.get_trading_config()["rr_ratio"] == pytest.approx(2.0)

    # Verify RR=2.0 changes actual TP in bot.step() for active strategy
    end_dt = pd.Timestamp.now(tz="UTC").floor("1h")
    ts = pd.date_range(end=end_dt, periods=250, freq="1h")
    ts_ms = (ts.astype("int64") // 10**6).astype(float)
    close = 50000.0 + np.arange(250) * 10.0
    h1 = pd.DataFrame({"time": ts_ms, "dt": ts, "open": close - 5.0, "high": close + 20.0, "low": close - 20.0, "close": close, "volume": np.full(250, 1000.0)})
    h4 = h1.copy()

    monkeypatch.setattr(bot, "candles", lambda pair, iv, limit=300: h4 if iv == "4h" else h1)
    monkeypatch.setattr(
        sreg,
        "evaluate_active_strategy",
        lambda *a, **kw: {"signal": "LONG", "atr_val": 100.0, "reason": "sig", "trend_4h": "BULLISH", "ema_alignment": "OK", "adx_val": 25.0, "entry_ref": 52000.0, "stop_ref": 51000.0, "entry_cond": "TEST"},
    )
    bot.step({})
    open_t = db.get_trades(status="OPEN")[0]
    r_dist = abs(float(open_t["entry"]) - float(open_t["initial_stop"]))
    assert float(open_t["take_profit"]) == pytest.approx(float(open_t["entry"]) + 2.0 * r_dist, rel=1e-6)


def test_max_total_loss_blocks_entries_relative_to_baseline(temp_db):
    cfg = {**tc.TRADING_CONFIG_DEFAULTS, "paper_capital": 10000.0, "daily_loss_pct": 5.0, "max_total_loss_pct": 10.0}
    tc.save_trading_config(cfg)
    s = db.get_settings()

    # Two past-day losses totaling -1,050 USDT (> 10% max total loss of 10,000 = 1,000 USDT)
    d1 = datetime(2026, 12, 10, 12, 0, tzinfo=compounding.IST).timestamp()
    d2 = datetime(2026, 12, 11, 12, 0, tzinfo=compounding.IST).timestamp()
    with db.conn() as c:
        c.execute(
            """INSERT INTO trades(opened_at, closed_at, market, market_type, side, entry, stop, qty, exit, pnl, fees, slippage, funding, status, reason)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (d1 - 3600, d1, "B-BTC_USDT", "futures", "LONG", 50000.0, 49500.0, 0.1, 45000.0, -550.0, 5.0, 4.0, 1.0, "CLOSED", "stop"),
        )
        c.execute(
            """INSERT INTO trades(opened_at, closed_at, market, market_type, side, entry, stop, qty, exit, pnl, fees, slippage, funding, status, reason)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (d2 - 3600, d2, "B-BTC_USDT", "futures", "LONG", 50000.0, 49500.0, 0.1, 45000.0, -500.0, 5.0, 4.0, 1.0, "CLOSED", "stop"),
        )

    # On Day 3, daily loss is 0, but total loss (-1050) breaches 10% max total loss -> entries MUST be blocked!
    d3 = datetime(2026, 12, 12, 12, 0, tzinfo=compounding.IST).timestamp()
    trades = db.get_trades()
    summary = risk.portfolio_risk_summary(s, trades, current_prices={"B-BTC_USDT": 50000.0}, now_ts=d3)
    assert summary["breached"] is False
    assert summary["total_loss_breached"] is True
    allowed, reasons = risk.can_open_new_trade(s, trades, "futures", required_margin=500.0, current_prices={"B-BTC_USDT": 50000.0}, now_ts=d3)
    assert allowed is False
    assert any("total account loss" in r.lower() for r in reasons)
