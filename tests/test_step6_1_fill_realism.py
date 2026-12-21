"""Tests for Step 6.1: Paper Execution Timing and Fill Realism Audit."""
import os
import sys
import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import accounting
import bot
import db
import paper_execution as pe
import strategy_registry as sreg


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_step6_1_timing.db")
    monkeypatch.setattr(db, "DB", test_db)
    db.init()
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('running', '1')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('fee_pct', '0.059')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('slippage_pct', '0.05')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('max_leverage', '3')")
    return test_db


def _candle(ts_sec, open_px=50000.0, close_px=50050.0):
    return {
        "time": ts_sec * 1000.0,
        "open": open_px,
        "high": max(open_px, close_px) + 30.0,
        "low": min(open_px, close_px) - 30.0,
        "close": close_px,
        "volume": 500.0,
    }


def test_signal_candle_earlier_and_future_candles_rejected(temp_db):
    s = db.get_settings()
    sig_ts = 1765000000.0

    # 1. Same signal candle -> REJECTED
    o1 = pe.submit_paper_order("s4_4h_ma", "B-BTC_USDT", "futures", "LONG", 0.05, 50000.0, 49500.0, 51500.0, signal_ts=sig_ts)
    r1 = pe.execute_paper_order(s, o1["order_id"], candle=_candle(sig_ts, open_px=50010.0), now_ts=sig_ts + 7200)
    assert r1["status"] == "REJECTED"
    assert "strictly after signal candle" in (r1.get("reject_reason") or "").lower()
    assert len(db.get_trades()) == 0

    # 2. Earlier candle -> REJECTED
    o2 = pe.submit_paper_order("s4_4h_ma", "B-BTC_USDT", "futures", "LONG", 0.05, 50000.0, 49500.0, 51500.0, signal_ts=sig_ts + 3600)
    r2 = pe.execute_paper_order(s, o2["order_id"], candle=_candle(sig_ts, open_px=50010.0), now_ts=sig_ts + 7200)
    assert r2["status"] == "REJECTED"
    assert len(db.get_trades()) == 0

    # 3. Future candle (candle_sec > now_ts) -> REJECTED
    o3 = pe.submit_paper_order("s4_4h_ma", "B-BTC_USDT", "futures", "LONG", 0.05, 50000.0, 49500.0, 51500.0, signal_ts=sig_ts + 100)
    r3 = pe.execute_paper_order(s, o3["order_id"], candle=_candle(sig_ts + 5000, open_px=50010.0), now_ts=sig_ts + 2000)
    assert r3["status"] == "REJECTED"
    assert "future candle" in (r3.get("reject_reason") or "").lower()
    assert len(db.get_trades()) == 0


def test_next_eligible_candle_fill_and_single_counted_slippage_fee(temp_db):
    s = db.get_settings()
    sig_ts = 1765000000.0
    o = pe.submit_paper_order("macd_15m", "B-BTC_USDT", "futures", "LONG", 0.1, 50000.0, 49500.0, 51000.0, signal_ts=sig_ts)
    # Next eligible 15m candle opens at 50020.0 (close 50090.0 must NOT be used)
    r = pe.execute_paper_order(s, o["order_id"], candle=_candle(sig_ts + 900, open_px=50020.0, close_px=50090.0), now_ts=sig_ts + 950)
    assert r["status"] == "FILLED"
    assert r["avg_fill_price"] == pytest.approx(50020.0)

    t = db.get_trades()[0]
    assert t["entry"] == pytest.approx(50020.0)
    # Slippage = 50020 * 0.1 * 0.05% = 2.501, Fee = 50020 * 0.1 * 0.059% = 2.95118
    assert t["slippage"] == pytest.approx(50020.0 * 0.1 * 0.0005)
    assert t["entry_fee"] == pytest.approx(50020.0 * 0.1 * 0.00059)

    # Restart / retry cannot duplicate fill
    r_dup = pe.execute_paper_order(s, o["order_id"], candle=_candle(sig_ts + 1800, open_px=50100.0), now_ts=sig_ts + 1900)
    assert r_dup["duplicate_execution"] is True
    assert len(db.get_trades()) == 1


def test_both_strategies_execute_on_next_eligible_candle_via_bot_step(temp_db, monkeypatch):
    end_dt = pd.Timestamp.now(tz="UTC").floor("15min")

    def _df(n, freq):
        ts = pd.date_range(end=end_dt, periods=n, freq=freq)
        ts_ms = (ts.astype("int64") // 10**6).astype(float)
        close = 50000.0 + np.arange(n) * 10.0
        return pd.DataFrame({
            "time": ts_ms, "dt": ts, "open": close - 5.0, "high": close + 20.0,
            "low": close - 20.0, "close": close, "volume": np.full(n, 1000.0),
        })

    h4 = _df(250, "4h")
    h1 = _df(250, "1h")
    m15 = _df(250, "15min")

    monkeypatch.setattr(bot, "candles", lambda pair, interval, limit=300: h4 if interval == "4h" else (m15 if interval == "15m" else h1))
    monkeypatch.setattr(
        sreg,
        "evaluate_active_strategy",
        lambda *a, **kw: {
            "signal": "LONG", "atr_val": 100.0, "reason": "test sig",
            "trend_4h": "BULLISH", "ema_alignment": "OK", "adx_val": 25.0,
            "entry_ref": 52000.0, "stop_ref": 51000.0, "entry_cond": "TEST",
        },
    )

    # 1. S4 (1H) fills on h1.iloc[-1] (open) strictly after h1.iloc[-2] (signal_ts)
    bot.step({})
    orders_s4 = [o for o in db.get_paper_orders() if o["strategy_id"] == "s4_4h_ma"]
    assert len(orders_s4) == 1
    assert orders_s4[0]["status"] == "FILLED"
    assert orders_s4[0]["avg_fill_price"] == pytest.approx(float(h1["open"].iloc[-1]))

    # Close open trade, switch to macd_15m, and verify 15m fills on m15.iloc[-1] (open)
    with db.conn() as c:
        c.execute("UPDATE trades SET status='CLOSED', closed_at=1768000000.0, exit=52500.0, pnl=10.0")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('running', '0')")
    ok, _ = sreg.switch_active_strategy("macd_15m", confirmed=True)
    assert ok is True
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('running', '1')")

    bot.step({})
    orders_macd = [o for o in db.get_paper_orders() if o["strategy_id"] == "macd_15m"]
    assert len(orders_macd) == 1
    assert orders_macd[0]["status"] == "FILLED"
    assert orders_macd[0]["avg_fill_price"] == pytest.approx(float(m15["open"].iloc[-1]))
