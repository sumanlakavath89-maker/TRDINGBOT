"""Tests for Step 9: Failure Recovery, Emergency Health States, and Paper-Only Protection."""
import os
import sqlite3
import sys
import numpy as np
import pandas as pd
import pytest
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import accounting
import bot
import compounding
import db
import strategy_registry as sreg
import trading_config as tc


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_step9_recovery.db")
    monkeypatch.setattr(db, "DB", test_db)
    db.init()
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('running', '1')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('fee_pct', '0.059')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('slippage_pct', '0.05')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('max_leverage', '3')")
    return test_db


def _fresh_df(n=250, freq="1h", stale=False):
    end = pd.Timestamp.now(tz="UTC").floor("1h") - (pd.Timedelta(days=2) if stale else pd.Timedelta(0))
    ts = pd.date_range(end=end, periods=n, freq=freq)
    ts_ms = (ts.astype("int64") // 10**6).astype(float)
    close = 50000.0 + np.arange(n) * 10.0
    return pd.DataFrame({
        "time": ts_ms, "dt": ts, "open": close - 5.0, "high": close + 20.0,
        "low": close - 20.0, "close": close, "volume": np.full(n, 1000.0),
    })


def test_network_disconnect_timeout_and_recovery_with_open_position(temp_db, tmp_path, monkeypatch):
    assert tc.PAPER_ONLY is True and tc.LIVE_EXECUTION_ENABLED is False
    s = db.get_settings()
    tid = accounting.open_paper_trade(s, "B-BTC_USDT", "futures", "LONG", 50000.0, 49500.0, 0.05, "open_pos", take_profit=55000.0)
    compounding.sync_daily_compounding(s)

    h4 = _fresh_df(250, "4h")
    h1 = _fresh_df(250, "1h")
    lock_path = str(tmp_path / "r1.lock")

    # Iteration 1: ConnectionError, Iteration 2: Timeout, Iteration 3: Network recovers
    step_calls = {"n": 0}

    def flaky_candles(pair, interval, limit=300):
        step_calls["n"] += 1
        if step_calls["n"] == 1:
            raise requests.ConnectionError("Internet down")
        if step_calls["n"] == 2:
            raise requests.Timeout("CoinDCX timeout")
        return h4 if interval == "4h" else h1

    monkeypatch.setattr(bot, "candles", flaky_candles)
    monkeypatch.setattr(
        sreg,
        "evaluate_active_strategy",
        lambda *a, **kw: {"signal": "NO_TRADE", "atr_val": 100.0, "reason": "ok", "trend_4h": "BULLISH", "ema_alignment": "OK", "adx_val": 25.0, "entry_ref": 52000.0, "stop_ref": None, "entry_cond": "NONE"},
    )

    rc = bot.run_forever(interval_sec=0.01, lock_path=lock_path, max_iterations=4)
    assert rc == 0
    # Open position & its SL/TP preserved untouched during network outage & recovery
    t_after = db.get_trade_by_id(tid)
    assert t_after["status"] == "OPEN"
    assert t_after["stop"] == pytest.approx(49500.0)
    assert t_after["take_profit"] == pytest.approx(55000.0)
    assert db.get_state().get("bot_consecutive_errors") == "0"


def test_extended_stale_candles_and_repeated_failures_halt_entries(temp_db, tmp_path, monkeypatch):
    s = db.get_settings()
    tid = accounting.open_paper_trade(s, "B-BTC_USDT", "futures", "LONG", 50000.0, 49500.0, 0.05, "open_pos", take_profit=55000.0)

    # 1. Extended missing/stale candles -> DEGRADED, new entries blocked, open position preserved
    h4_stale = _fresh_df(250, "4h", stale=True)
    h1_stale = _fresh_df(250, "1h", stale=True)
    monkeypatch.setattr(bot, "candles", lambda pair, iv, limit=300: h4_stale if iv == "4h" else h1_stale)
    monkeypatch.setattr(
        sreg,
        "evaluate_active_strategy",
        lambda *a, **kw: {"signal": "SHORT", "atr_val": 100.0, "reason": "stale sig", "trend_4h": "BEARISH", "ema_alignment": "OK", "adx_val": 25.0, "entry_ref": 52000.0, "stop_ref": 53000.0, "entry_cond": "TEST"},
    )

    bot.step({})
    assert len(db.get_trades()) == 1  # New entry blocked by stale check!
    assert bot.get_runner_health()["status"] == "DEGRADED"
    assert bot.get_runner_health()["entries_blocked"] is True
    assert db.get_trade_by_id(tid)["status"] == "OPEN"

    # 2. Repeated failures >= MAX_CONSECUTIVE_ERRORS -> HALTED
    lock_path = str(tmp_path / "r2.lock")
    monkeypatch.setattr(bot, "candles", lambda pair, iv, limit=300: (_ for _ in ()).throw(requests.ConnectionError("persistent outage")))
    bot.run_forever(interval_sec=0.01, lock_path=lock_path, max_iterations=bot.MAX_CONSECUTIVE_ERRORS)
    # After loop exits gracefully, set running=1 & inspect persisted error count/status before stop
    assert int(float(db.get_state().get("bot_consecutive_errors") or 0)) == bot.MAX_CONSECUTIVE_ERRORS
    assert any("[HALTED]" in l["message"] for l in db.get_logs(level="ERROR", limit=10))


def test_db_unavailable_outage_recovery_and_reconciliation_error_blocking(temp_db, tmp_path, monkeypatch):
    # 1. DB outage -> DB_UNAVAILABLE, then recovers
    lock_path = str(tmp_path / "r3.lock")
    orig_get_settings = db.get_settings
    outage = {"on": True}

    def flaky_settings():
        if outage["on"]:
            raise sqlite3.OperationalError("database unavailable")
        return orig_get_settings()

    monkeypatch.setattr(db, "get_settings", flaky_settings)
    h4 = _fresh_df(250, "4h")
    h1 = _fresh_df(250, "1h")
    monkeypatch.setattr(bot, "candles", lambda pair, iv, limit=300: h4 if iv == "4h" else h1)
    monkeypatch.setattr(
        sreg,
        "evaluate_active_strategy",
        lambda *a, **kw: {"signal": "NO_TRADE", "atr_val": 100.0, "reason": "ok", "trend_4h": "BULLISH", "ema_alignment": "OK", "adx_val": 25.0, "entry_ref": 52000.0, "stop_ref": None, "entry_cond": "NONE"},
    )

    # First iteration fails DB, then outage clears before iteration 2
    orig_step = bot.step
    n_iter = {"i": 0}

    def step_wrapper(lc):
        n_iter["i"] += 1
        if n_iter["i"] >= 2:
            outage["on"] = False
        return orig_step(lc)

    monkeypatch.setattr(bot, "step", step_wrapper)
    rc = bot.run_forever(interval_sec=0.01, lock_path=lock_path, max_iterations=2)
    assert rc == 0
    assert db.get_state().get("bot_consecutive_errors") == "0"

    # 2. Reconciliation error blocks new entries while preserving open position
    monkeypatch.setattr(bot, "step", orig_step)
    with db.conn() as c:
        c.execute(
            """INSERT INTO paper_orders(order_id, created_at, updated_at, strategy_id, market, market_type, side,
               requested_qty, executed_qty, signal_price, avg_fill_price, stop, take_profit, signal_ts, status, trade_id)
               VALUES('PO-BAD', 1.0, 1.0, 's4_4h_ma', 'B-BTC_USDT', 'futures', 'LONG', 0.05, 0.05, 50000.0, 50000.0, 49500.0, 51500.0, 1.0, 'FILLED', NULL)"""
        )
    eval_calls = {"n": 0}
    monkeypatch.setattr(sreg, "evaluate_active_strategy", lambda *a, **kw: eval_calls.__setitem__("n", eval_calls["n"] + 1) or {})
    bot.step({})
    assert eval_calls["n"] == 0
    assert bot.get_runner_health()["status"] == "RECONCILIATION_ERROR"
    assert bot.get_runner_health()["entries_blocked"] is True
