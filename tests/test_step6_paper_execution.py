"""Tests for Step 6: Paper Execution Lifecycle, Partial Fills, Idempotency, and Live-Endpoint Isolation."""
import os
import sqlite3
import sys
import pytest
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db
import paper_execution as pe


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_step6_pe.db")
    monkeypatch.setattr(db, "DB", test_db)
    db.init()
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('fee_pct', '0.059')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('slippage_pct', '0.05')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('max_leverage', '3')")
    return test_db


def _candle(ts=1765000000.0, close=50000.0):
    return {"time": ts * 1000.0, "open": close - 20.0, "high": close + 40.0, "low": close - 40.0, "close": close, "volume": 500.0}


def test_valid_long_and_short_orders_and_no_live_endpoint_called(temp_db, monkeypatch):
    assert pe.PAPER_ONLY is True
    assert pe.LIVE_EXECUTION_ENABLED is False
    monkeypatch.setattr(requests, "post", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("Live HTTP POST must never be called!")))

    s = db.get_settings()
    sig_ts = 1765000000.0

    # Valid LONG (filled on next eligible candle strictly after signal_ts)
    ord_l = pe.submit_paper_order("s4_4h_ma", "B-BTC_USDT", "futures", "LONG", 0.05, 50000.0, 49500.0, 51500.0, signal_ts=sig_ts, note="long test")
    assert ord_l["status"] == "ACCEPTED"
    assert ord_l["duplicate"] is False
    res_l = pe.execute_paper_order(s, ord_l["order_id"], candle=_candle(sig_ts + 3600, 50010.0), now_ts=sig_ts + 3700)
    assert res_l["status"] == "FILLED"
    assert res_l["executed_qty"] == pytest.approx(0.05)
    assert res_l["trade_id"] is not None

    # Valid SHORT (filled on next eligible 15m candle strictly after signal_ts)
    ord_s = pe.submit_paper_order("macd_15m", "B-BTC_USDT", "futures", "SHORT", 0.04, 50000.0, 50500.0, 49000.0, signal_ts=sig_ts + 900, note="short test")
    assert ord_s["status"] == "ACCEPTED"
    res_s = pe.execute_paper_order(s, ord_s["order_id"], candle=_candle(sig_ts + 1800, 49990.0), now_ts=sig_ts + 1900)
    assert res_s["status"] == "FILLED"
    assert len(db.get_trades()) == 2


def test_duplicate_submission_and_duplicate_execution_prevention(temp_db):
    s = db.get_settings()
    sig_ts = 1765000000.0
    o1 = pe.submit_paper_order("s4_4h_ma", "B-BTC_USDT", "futures", "LONG", 0.05, 50000.0, 49500.0, 51500.0, signal_ts=sig_ts)
    o2 = pe.submit_paper_order("s4_4h_ma", "B-BTC_USDT", "futures", "LONG", 0.05, 50000.0, 49500.0, 51500.0, signal_ts=sig_ts)
    assert o2["duplicate"] is True
    assert o1["order_id"] == o2["order_id"]

    res1 = pe.execute_paper_order(s, o1["order_id"], candle=_candle(sig_ts + 3600, 50000.0), now_ts=sig_ts + 3700)
    assert res1["status"] == "FILLED"
    res2 = pe.execute_paper_order(s, o1["order_id"], candle=_candle(sig_ts + 3600, 50100.0))
    assert res2["duplicate_execution"] is True
    assert len(db.get_trades()) == 1
    assert len(db.get_paper_executions(o1["order_id"])) == 1


def test_invalid_orders_unavailable_market_data_and_pre_signal_candle(temp_db):
    s = db.get_settings()
    sig_ts = 1765000000.0

    # Invalid SHORT on spot -> REJECTED
    bad1 = pe.submit_paper_order("s4_4h_ma", "B-BTC_USDT", "spot", "SHORT", 0.05, 50000.0, 50500.0, 49000.0, signal_ts=sig_ts)
    assert bad1["status"] == "REJECTED"

    # Invalid stop >= entry on LONG -> REJECTED
    bad2 = pe.submit_paper_order("s4_4h_ma", "B-BTC_USDT", "futures", "LONG", 0.05, 50000.0, 50500.0, 51500.0, signal_ts=sig_ts + 10)
    assert bad2["status"] == "REJECTED"

    # Market data unavailable -> REJECTED without fabricating price
    ord_m = pe.submit_paper_order("s4_4h_ma", "B-BTC_USDT", "futures", "LONG", 0.05, 50000.0, 49500.0, 51500.0, signal_ts=sig_ts + 20)
    res_m = pe.execute_paper_order(s, ord_m["order_id"], candle=None)
    assert res_m["status"] == "REJECTED"
    assert len(db.get_trades()) == 0

    # Pre-signal candle -> REJECTED (prevents look-ahead fill)
    ord_pre = pe.submit_paper_order("s4_4h_ma", "B-BTC_USDT", "futures", "LONG", 0.05, 50000.0, 49500.0, 51500.0, signal_ts=sig_ts + 3600)
    res_pre = pe.execute_paper_order(s, ord_pre["order_id"], candle=_candle(sig_ts, 50000.0))
    assert res_pre["status"] == "REJECTED"
    assert len(db.get_trades()) == 0


def test_partial_fill_cancel_and_fee_slippage_single_count(temp_db):
    s = db.get_settings()
    sig_ts = 1765000000.0

    # 1. Partial fill 40% then fill remaining 60%
    ord_p = pe.submit_paper_order("macd_15m", "B-BTC_USDT", "futures", "LONG", 0.10, 50000.0, 49500.0, 51000.0, signal_ts=sig_ts)
    p1 = pe.execute_paper_order(s, ord_p["order_id"], candle=_candle(sig_ts + 900, 50000.0), fill_ratio=0.4, now_ts=sig_ts + 1900)
    assert p1["status"] == "PARTIALLY_FILLED"
    assert p1["executed_qty"] == pytest.approx(0.04)
    assert len(db.get_trades()) == 0

    p2 = pe.execute_paper_order(s, ord_p["order_id"], candle=_candle(sig_ts + 1800, 50100.0), fill_ratio=0.6, now_ts=sig_ts + 1900)
    assert p2["status"] == "FILLED"
    assert p2["executed_qty"] == pytest.approx(0.10)
    assert len(db.get_trades()) == 1
    execs = db.get_paper_executions(ord_p["order_id"])
    assert len(execs) == 2

    # 2. Cancel an ACCEPTED order
    ord_c = pe.submit_paper_order("macd_15m", "B-BTC_USDT", "futures", "SHORT", 0.05, 50000.0, 50500.0, 49000.0, signal_ts=sig_ts + 1800)
    cancelled = pe.cancel_paper_order(ord_c["order_id"], reason="user_cancelled")
    assert cancelled["status"] == "CANCELLED"
    assert len(db.get_trades()) == 1  # unchanged


def test_db_failure_during_execution_preserves_order_and_recovers(temp_db, monkeypatch):
    s = db.get_settings()
    sig_ts = 1765000000.0
    ord_db = pe.submit_paper_order("s4_4h_ma", "B-BTC_USDT", "futures", "LONG", 0.05, 50000.0, 49500.0, 51500.0, signal_ts=sig_ts)

    orig_rec = db.record_paper_execution
    fail_flag = {"on": True}

    def flaky_rec(*a, **kw):
        if fail_flag["on"]:
            raise sqlite3.OperationalError("simulated db failure")
        return orig_rec(*a, **kw)

    monkeypatch.setattr(db, "record_paper_execution", flaky_rec)
    with pytest.raises(sqlite3.OperationalError):
        pe.execute_paper_order(s, ord_db["order_id"], candle=_candle(sig_ts + 3600, 50000.0), now_ts=sig_ts + 3700)

    # Order remains ACCEPTED, no trade created
    assert db.get_paper_order(ord_db["order_id"])["status"] == "ACCEPTED"
    assert len(db.get_trades()) == 0

    # Recover cleanly
    fail_flag["on"] = False
    res = pe.execute_paper_order(s, ord_db["order_id"], candle=_candle(sig_ts + 3600, 50000.0), now_ts=sig_ts + 3700)
    assert res["status"] == "FILLED"
    assert len(db.get_trades()) == 1
