"""Tests for Step 8: Read-Only Order, Execution, Trade, and Position Reconciliation Audit."""
import os
import sqlite3
import sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bot
import db
import paper_execution as pe
import reconciliation


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_step8_recon.db")
    monkeypatch.setattr(db, "DB", test_db)
    db.init()
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('fee_pct', '0.059')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('slippage_pct', '0.05')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('max_leverage', '3')")
    return test_db


def _candle(ts_sec, open_px=50000.0):
    return {"time": ts_sec * 1000.0, "open": open_px, "high": open_px + 40.0, "low": open_px - 40.0, "close": open_px + 10.0, "volume": 500.0}


def test_clean_reconciliation_for_filled_partial_cancelled_and_rejected(temp_db):
    s = db.get_settings()
    t0 = 1765000000.0

    # 1. Normal filled order
    o_fill = pe.submit_paper_order("s4_4h_ma", "B-BTC_USDT", "futures", "LONG", 0.05, 50000.0, 49500.0, 51500.0, signal_ts=t0)
    pe.execute_paper_order(s, o_fill["order_id"], candle=_candle(t0 + 3600, 50000.0), now_ts=t0 + 3700)

    # 2. Partially filled order
    o_part = pe.submit_paper_order("macd_15m", "B-ETH_USDT", "futures", "LONG", 0.10, 3000.0, 2950.0, 3100.0, signal_ts=t0)
    pe.execute_paper_order(s, o_part["order_id"], candle=_candle(t0 + 900, 3000.0), fill_ratio=0.4, now_ts=t0 + 1000)

    # 3. Cancelled remainder
    o_canc = pe.submit_paper_order("macd_15m", "B-BTC_USDT", "futures", "SHORT", 0.10, 50000.0, 50500.0, 49000.0, signal_ts=t0 + 900)
    pe.execute_paper_order(s, o_canc["order_id"], candle=_candle(t0 + 1800, 50000.0), fill_ratio=0.5, cancel_remainder=True, now_ts=t0 + 1900)

    # 4. Rejected order
    pe.submit_paper_order("s4_4h_ma", "B-BTC_USDT", "spot", "SHORT", 0.05, 50000.0, 50500.0, 49000.0, signal_ts=t0 + 1800)

    rec = reconciliation.reconcile_paper_state()
    assert rec["ok"] is True
    assert rec["status"] == "RECONCILED"
    assert rec["issue_count"] == 0
    assert rec["summary"]["orders"] == 4


def test_reconciliation_detects_all_inconsistencies_read_only(temp_db, tmp_path):
    s = db.get_settings()
    t0 = 1765000000.0

    # Create valid filled order + trade
    o1 = pe.submit_paper_order("s4_4h_ma", "B-BTC_USDT", "futures", "LONG", 0.05, 50000.0, 49500.0, 51500.0, signal_ts=t0)
    res1 = pe.execute_paper_order(s, o1["order_id"], candle=_candle(t0 + 3600, 50000.0), now_ts=t0 + 3700)
    tid1 = res1["trade_id"]

    with db.conn() as c:
        # Duplicate trade_id association
        c.execute(
            """INSERT INTO paper_orders(order_id, created_at, updated_at, strategy_id, market, market_type, side,
               requested_qty, executed_qty, signal_price, avg_fill_price, stop, take_profit, signal_ts, status, trade_id)
               VALUES('PO-DUP', 1.0, 1.0, 's4_4h_ma', 'B-BTC_USDT', 'futures', 'LONG', 0.05, 0.05, 50000.0, 50000.0, 49500.0, 51500.0, 1.0, 'FILLED', ?)""",
            (tid1,),
        )
        # FILLED order with missing trade_id
        c.execute(
            """INSERT INTO paper_orders(order_id, created_at, updated_at, strategy_id, market, market_type, side,
               requested_qty, executed_qty, signal_price, avg_fill_price, stop, take_profit, signal_ts, status, trade_id)
               VALUES('PO-NOTRADE', 2.0, 2.0, 's4_4h_ma', 'B-BTC_USDT', 'futures', 'LONG', 0.05, 0.05, 50000.0, 50000.0, 49500.0, 51500.0, 2.0, 'FILLED', NULL)"""
        )
        # Orphan execution
        c.execute(
            """INSERT INTO paper_executions(exec_id, order_id, executed_at, candle_ts, fill_qty, fill_price, fee, slippage, status)
               VALUES('PE-ORPHAN', 'PO-MISSING', 3.0, 3.0, 0.05, 50000.0, 1.0, 1.0, 'FILLED')"""
        )
        # Quantity & avg_fill_price mismatch on PO-DUP (executed_qty=0.08 != trade.qty=0.05, avg_fill_price=51000 != 50000)
        c.execute("UPDATE paper_orders SET executed_qty=0.08, avg_fill_price=51000.0 WHERE order_id='PO-DUP'")
        # Closed trade appearing open (status=OPEN with closed_at populated)
        c.execute("UPDATE trades SET closed_at=1765005000.0, exit=50200.0 WHERE id=?", (tid1,))

    rec = reconciliation.reconcile_paper_state()
    assert rec["ok"] is False
    assert rec["status"] == "INCONSISTENCIES_DETECTED"
    assert len(rec["categories"]["duplicate_ids"]) >= 1
    assert len(rec["categories"]["order_to_trade"]) >= 1
    assert len(rec["categories"]["orphan_records"]) >= 1
    assert len(rec["categories"]["quantity_reconciliation"]) >= 1
    assert len(rec["categories"]["avg_fill_price_reconciliation"]) >= 1
    assert len(rec["categories"]["position_to_trade"]) >= 1

    # Verify read-only: inconsistent records were NOT deleted or silently altered
    assert db.get_paper_order("PO-DUP") is not None
    assert db.get_trade_by_id(tid1)["status"] == "OPEN"

    # Restart with inconsistent state logs WARNING on startup
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('running', '0')")
    lock_path = str(tmp_path / "recon.lock")
    rc = bot.run_forever(interval_sec=0.01, lock_path=lock_path, max_iterations=1)
    assert rc == 0
    warn_logs = [l for l in db.get_logs(level="WARNING", limit=20) if l["component"] == "reconciliation"]
    assert len(warn_logs) >= 1


def test_reconciliation_when_db_unavailable(temp_db, monkeypatch):
    monkeypatch.setattr(db, "conn", lambda: (_ for _ in ()).throw(sqlite3.OperationalError("db locked")))
    rec = reconciliation.reconcile_paper_state()
    assert rec["ok"] is False
    assert rec["status"] == "DB_UNAVAILABLE"
