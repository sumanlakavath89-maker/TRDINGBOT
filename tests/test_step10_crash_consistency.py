"""Tests for Step 10: Transactional Integrity, Atomic Rollbacks, and Crash Consistency."""
from datetime import datetime
import os
import sqlite3
import sys
import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import accounting
import bot
import compounding
import db
import paper_execution as pe
import reconciliation
import strategy_registry as sreg


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_step10_tx.db")
    monkeypatch.setattr(db, "DB", test_db)
    db.init()
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('running', '1')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('fee_pct', '0.059')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('slippage_pct', '0.05')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('max_leverage', '3')")
    return test_db


def _candle(ts_sec, open_px=50000.0):
    return {"time": ts_sec * 1000.0, "open": open_px, "high": open_px + 40.0, "low": open_px - 40.0, "close": open_px + 10.0, "volume": 500.0}


def test_atomic_rollback_between_execution_trade_and_order_update(temp_db, monkeypatch):
    s = db.get_settings()
    t0 = 1765000000.0

    # 1. Crash after order creation before execution -> order ACCEPTED, 0 execs, 0 trades
    o = pe.submit_paper_order("s4_4h_ma", "B-BTC_USDT", "futures", "LONG", 0.05, 50000.0, 49500.0, 51500.0, signal_ts=t0)
    assert db.get_paper_order(o["order_id"])["status"] == "ACCEPTED"
    assert len(db.get_paper_executions(o["order_id"])) == 0
    assert len(db.get_trades()) == 0

    # 2. Simulate failure inside open_paper_trade (AFTER record_paper_execution ran in same tx)
    orig_open = accounting.open_paper_trade
    fail_open = {"on": True}

    def flaky_open(*a, **kw):
        if fail_open["on"]:
            raise sqlite3.OperationalError("crash during trade insert")
        return orig_open(*a, **kw)

    monkeypatch.setattr(accounting, "open_paper_trade", flaky_open)
    with pytest.raises(sqlite3.OperationalError):
        pe.execute_paper_order(s, o["order_id"], candle=_candle(t0 + 3600, 50000.0), now_ts=t0 + 3700)

    # Atomic rollback: NO orphan execution in paper_executions, NO trade, order still ACCEPTED
    assert len(db.get_paper_executions(o["order_id"])) == 0
    assert len(db.get_trades()) == 0
    assert db.get_paper_order(o["order_id"])["status"] == "ACCEPTED"
    assert reconciliation.reconcile_paper_state()["ok"] is True

    # 3. Recover and execute cleanly
    fail_open["on"] = False
    res = pe.execute_paper_order(s, o["order_id"], candle=_candle(t0 + 3600, 50000.0), now_ts=t0 + 3700)
    assert res["status"] == "FILLED"
    assert len(db.get_paper_executions(o["order_id"])) == 1
    assert len(db.get_trades()) == 1
    assert reconciliation.reconcile_paper_state()["ok"] is True


def test_crash_during_partial_fill_trade_closure_and_compounding(temp_db, monkeypatch):
    s = db.get_settings()
    t0 = 1765000000.0

    # Partial fill 40% succeeds
    o = pe.submit_paper_order("macd_15m", "B-BTC_USDT", "futures", "LONG", 0.10, 50000.0, 49500.0, 51000.0, signal_ts=t0)
    p1 = pe.execute_paper_order(s, o["order_id"], candle=_candle(t0 + 900, 50000.0), fill_ratio=0.4, now_ts=t0 + 1000)
    assert p1["status"] == "PARTIALLY_FILLED"
    assert p1["executed_qty"] == pytest.approx(0.04)

    # Crash during remaining 60% fill -> rolls back 60% cleanly, 40% preserved
    orig_upd = db.update_paper_order
    monkeypatch.setattr(db, "update_paper_order", lambda *a, **kw: (_ for _ in ()).throw(sqlite3.OperationalError("commit fail")))
    with pytest.raises(sqlite3.OperationalError):
        pe.execute_paper_order(s, o["order_id"], candle=_candle(t0 + 1800, 50100.0), fill_ratio=0.6, now_ts=t0 + 1900)

    monkeypatch.setattr(db, "update_paper_order", orig_upd)
    assert db.get_paper_order(o["order_id"])["status"] == "PARTIALLY_FILLED"
    assert len(db.get_paper_executions(o["order_id"])) == 1
    assert len(db.get_trades()) == 0

    # Complete remaining 60%
    p2 = pe.execute_paper_order(s, o["order_id"], candle=_candle(t0 + 1800, 50100.0), fill_ratio=0.6, now_ts=t0 + 1900)
    assert p2["status"] == "FILLED"
    assert len(db.get_trades()) == 1

    # Compounding crash test: failure during upsert leaves DB consistent
    orig_upsert = db.upsert_daily_snapshot
    monkeypatch.setattr(db, "upsert_daily_snapshot", lambda *a, **kw: (_ for _ in ()).throw(sqlite3.OperationalError("snap fail")))
    with pytest.raises(sqlite3.OperationalError):
        compounding.sync_daily_compounding(s, now_ts=t0)
    monkeypatch.setattr(db, "upsert_daily_snapshot", orig_upsert)
    comp_ok = compounding.sync_daily_compounding(s, now_ts=t0)
    assert comp_ok["today_starting_capital"] == pytest.approx(5000.0)


def test_crash_after_trade_creation_before_record_processed_candle(temp_db, monkeypatch):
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

    orig_rec = db.record_processed_candle
    fail_rec = {"on": True}

    def flaky_rec(*a, **kw):
        if fail_rec["on"]:
            raise sqlite3.OperationalError("crash before record_processed_candle")
        return orig_rec(*a, **kw)

    monkeypatch.setattr(db, "record_processed_candle", flaky_rec)
    with pytest.raises(sqlite3.OperationalError):
        bot.step({})

    # Trade & FILLED order exist, processed_candles not yet written
    assert len(db.get_trades()) == 1
    assert len(db.get_paper_orders()) == 1

    # Restart recovery (fresh last={} dict, DB healthy) -> ZERO duplicate trades/orders!
    fail_rec["on"] = False
    bot.step({})
    assert len(db.get_trades()) == 1
    assert len(db.get_paper_orders()) == 1
    assert reconciliation.reconcile_paper_state()["ok"] is True
