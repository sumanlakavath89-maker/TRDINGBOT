"""Tests for Step 7: Stop-Loss, Take-Profit, Collision, Gaps, Breakeven, and Duplicate-Close Protection."""
import os
import sys
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import accounting
import bot
import db


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_step7_sltp.db")
    monkeypatch.setattr(db, "DB", test_db)
    db.init()
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('fee_pct', '0.059')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('slippage_pct', '0.05')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('funding_rate_pct', '0.01')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('max_leverage', '3')")
    return test_db


def _open_trade(s, side="LONG", entry=50000.0, stop=49500.0, tp=51500.0, qty=0.1, opened_at=1765000000.0):
    tid = accounting.open_paper_trade(s, "B-BTC_USDT", "futures", side, entry, stop, qty, "test", take_profit=tp)
    with db.conn() as c:
        c.execute("UPDATE trades SET opened_at=? WHERE id=?", (opened_at, tid))
    return db.get_trade_by_id(tid)


def _df_from_rows(rows):
    return pd.DataFrame(rows)


def test_long_short_sl_and_tp_exits_with_fees_slippage_funding(temp_db, monkeypatch):
    s = db.get_settings()
    t0 = 1765000000.0

    # 1. LONG Stop-Loss
    tl = _open_trade(s, "LONG", 50000.0, 49500.0, 51500.0, 0.1, opened_at=t0)
    monkeypatch.setattr(bot, "candles", lambda pair, iv, limit=300: _df_from_rows([
        {"time": (t0 + 3600) * 1000, "open": 49900.0, "high": 50100.0, "low": 49400.0, "close": 49450.0, "volume": 100.0}
    ]))
    bot.manage(s, breakeven_enabled=False, interval="1h", now_ts=t0 + 4000)
    closed_l = db.get_trade_by_id(tl["id"])
    assert closed_l["status"] == "CLOSED"
    assert closed_l["reason"] == "stop"
    assert closed_l["exit"] == pytest.approx(49500.0)
    assert closed_l["fees"] > 0 and closed_l["slippage"] > 0

    # 2. LONG Take-Profit
    tl2 = _open_trade(s, "LONG", 50000.0, 49500.0, 51500.0, 0.1, opened_at=t0)
    monkeypatch.setattr(bot, "candles", lambda pair, iv, limit=300: _df_from_rows([
        {"time": (t0 + 3600) * 1000, "open": 50200.0, "high": 51600.0, "low": 50100.0, "close": 51550.0, "volume": 100.0}
    ]))
    bot.manage(s, breakeven_enabled=False, interval="1h", now_ts=t0 + 4000)
    assert db.get_trade_by_id(tl2["id"])["reason"] == "take_profit"
    assert db.get_trade_by_id(tl2["id"])["exit"] == pytest.approx(51500.0)

    # 3. SHORT Stop-Loss
    ts1 = _open_trade(s, "SHORT", 50000.0, 50500.0, 48500.0, 0.1, opened_at=t0)
    monkeypatch.setattr(bot, "candles", lambda pair, iv, limit=300: _df_from_rows([
        {"time": (t0 + 3600) * 1000, "open": 50100.0, "high": 50600.0, "low": 49900.0, "close": 50550.0, "volume": 100.0}
    ]))
    bot.manage(s, breakeven_enabled=False, interval="1h", now_ts=t0 + 4000)
    assert db.get_trade_by_id(ts1["id"])["reason"] == "stop"
    assert db.get_trade_by_id(ts1["id"])["exit"] == pytest.approx(50500.0)

    # 4. SHORT Take-Profit
    ts2 = _open_trade(s, "SHORT", 50000.0, 50500.0, 48500.0, 0.1, opened_at=t0)
    monkeypatch.setattr(bot, "candles", lambda pair, iv, limit=300: _df_from_rows([
        {"time": (t0 + 3600) * 1000, "open": 49800.0, "high": 49900.0, "low": 48400.0, "close": 48450.0, "volume": 100.0}
    ]))
    bot.manage(s, breakeven_enabled=False, interval="1h", now_ts=t0 + 4000)
    assert db.get_trade_by_id(ts2["id"])["reason"] == "take_profit"
    assert db.get_trade_by_id(ts2["id"])["exit"] == pytest.approx(48500.0)


def test_same_candle_collision_and_gaps_through_sl_and_tp(temp_db, monkeypatch):
    s = db.get_settings()
    t0 = 1765000000.0

    # 1. Both SL and TP touched in one candle -> conservative SL first
    t_col = _open_trade(s, "LONG", 50000.0, 49500.0, 51500.0, 0.1, opened_at=t0)
    monkeypatch.setattr(bot, "candles", lambda pair, iv, limit=300: _df_from_rows([
        {"time": (t0 + 3600) * 1000, "open": 50000.0, "high": 51800.0, "low": 49200.0, "close": 51600.0, "volume": 100.0}
    ]))
    bot.manage(s, breakeven_enabled=False, interval="1h", now_ts=t0 + 4000)
    assert db.get_trade_by_id(t_col["id"])["reason"] == "stop"

    # 2. Gap through SL -> filled conservatively at open (worse than stop)
    t_gap_sl = _open_trade(s, "LONG", 50000.0, 49500.0, 51500.0, 0.1, opened_at=t0)
    monkeypatch.setattr(bot, "candles", lambda pair, iv, limit=300: _df_from_rows([
        {"time": (t0 + 3600) * 1000, "open": 49100.0, "high": 49300.0, "low": 49000.0, "close": 49200.0, "volume": 100.0}
    ]))
    bot.manage(s, breakeven_enabled=False, interval="1h", now_ts=t0 + 4000)
    assert db.get_trade_by_id(t_gap_sl["id"])["exit"] == pytest.approx(49100.0)

    # 3. Gap through TP -> filled conservatively at TP
    t_gap_tp = _open_trade(s, "LONG", 50000.0, 49500.0, 51500.0, 0.1, opened_at=t0)
    monkeypatch.setattr(bot, "candles", lambda pair, iv, limit=300: _df_from_rows([
        {"time": (t0 + 3600) * 1000, "open": 51700.0, "high": 51900.0, "low": 51600.0, "close": 51800.0, "volume": 100.0}
    ]))
    bot.manage(s, breakeven_enabled=False, interval="1h", now_ts=t0 + 4000)
    assert db.get_trade_by_id(t_gap_tp["id"])["reason"] == "take_profit"
    assert db.get_trade_by_id(t_gap_tp["id"])["exit"] == pytest.approx(51500.0)


def test_duplicate_close_insufficient_candles_restart_and_both_strategies_breakeven(temp_db, monkeypatch):
    s = db.get_settings()
    t0 = 1765000000.0

    # Empty / NaN candle data -> safely skipped, position remains OPEN
    t1 = _open_trade(s, "LONG", 50000.0, 49500.0, 51000.0, 0.1, opened_at=t0)
    monkeypatch.setattr(bot, "candles", lambda pair, iv, limit=300: pd.DataFrame())
    bot.manage(s, breakeven_enabled=False, interval="1h", now_ts=t0 + 4000)
    assert db.get_trade_by_id(t1["id"])["status"] == "OPEN"

    # Duplicate close protection in accounting.close_paper_trade
    res1 = accounting.close_paper_trade(s, t1, 51000.0, "take_profit")
    res2 = accounting.close_paper_trade(s, t1, 51000.0, "take_profit")
    assert res1 is not None
    assert res2 is None  # Second close rejected atomically

    # macd_15m breakeven enabled on LONG only (+1.8R -> stop moves to entry, then breakeven exit)
    t_macd_l = _open_trade(s, "LONG", 50000.0, 49500.0, 51000.0, 0.1, opened_at=t0)
    monkeypatch.setattr(bot, "candles", lambda pair, iv, limit=300: _df_from_rows([
        {"time": (t0 + 900) * 1000, "open": 50100.0, "high": 50950.0, "low": 50050.0, "close": 50800.0, "volume": 100.0},
        {"time": (t0 + 1800) * 1000, "open": 50800.0, "high": 50850.0, "low": 49950.0, "close": 50000.0, "volume": 100.0},
    ]))
    bot.manage(s, breakeven_enabled=True, breakeven_sides=("LONG",), interval="15m", now_ts=t0 + 2000)
    closed_ml = db.get_trade_by_id(t_macd_l["id"])
    assert closed_ml["status"] == "CLOSED"
    assert closed_ml["reason"] == "breakeven"
    assert closed_ml["exit"] == pytest.approx(50000.0)

    # macd_15m SHORT: breakeven disabled (even after +1.8R, stop stays at 50500)
    t_macd_s = _open_trade(s, "SHORT", 50000.0, 50500.0, 49000.0, 0.1, opened_at=t0)
    monkeypatch.setattr(bot, "candles", lambda pair, iv, limit=300: _df_from_rows([
        {"time": (t0 + 900) * 1000, "open": 49900.0, "high": 49950.0, "low": 49050.0, "close": 49200.0, "volume": 100.0},
    ]))
    bot.manage(s, breakeven_enabled=True, breakeven_sides=("LONG",), interval="15m", now_ts=t0 + 1200)
    assert db.get_trade_by_id(t_macd_s["id"])["stop"] == pytest.approx(50500.0)
