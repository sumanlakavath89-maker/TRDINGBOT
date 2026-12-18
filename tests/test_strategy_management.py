"""Tests for Strategy Management registry, safe switching, persistence, and backend dispatch."""
import os
import sys
import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db
import bot
import strategy_registry as sreg
import trading_config as tc


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_strategy_mgmt.db")
    monkeypatch.setattr(db, "DB", test_db)
    db.init()
    return test_db


def _dummy_ohlcv(n=250, freq="1h", base=50000.0):
    ts = pd.date_range("2026-01-01", periods=n, freq=freq, tz="UTC")
    ts_ms = (ts.astype("int64") // 10**6).astype(float)
    close = base + np.linspace(0, 500, n) + np.sin(np.arange(n) * 0.2) * 50
    return pd.DataFrame({
        "time": ts_ms,
        "open": close - 10,
        "high": close + 40,
        "low": close - 40,
        "close": close,
        "volume": np.full(n, 1000.0),
    })


def test_available_strategies_and_default_active(temp_db):
    assert sreg.PAPER_ONLY is True
    assert sreg.LIVE_EXECUTION_ENABLED is False
    strategies = sreg.get_available_strategies()
    ids = [s["id"] for s in strategies]
    assert ids == ["s4_4h_ma", "macd_15m"]
    assert sreg.get_active_strategy_id() == "s4_4h_ma"
    active = sreg.get_active_strategy()
    assert active["name"] == "4H Moving Average Strategy"
    assert active["rr_ratio"] == 3.0


def test_switch_strategy_requires_confirmation_and_persists(temp_db):
    # Without confirmation -> rejected
    ok, msg = sreg.switch_active_strategy("macd_15m", confirmed=False)
    assert ok is False
    assert "confirmation" in msg.lower()
    assert sreg.get_active_strategy_id() == "s4_4h_ma"

    # With confirmation -> succeeds & persists across reload
    ok, msg = sreg.switch_active_strategy("macd_15m", confirmed=True)
    assert ok is True
    assert sreg.get_active_strategy_id() == "macd_15m"
    assert db.get_state().get(sreg.ACTIVE_STRATEGY_KEY) == "macd_15m"

    audit = sreg.get_strategy_audit_log()
    assert len(audit) == 1
    assert audit[0]["previous_strategy_id"] == "s4_4h_ma"
    assert audit[0]["new_strategy_id"] == "macd_15m"

    # Switch back
    ok, _ = sreg.switch_active_strategy("s4_4h_ma", confirmed=True)
    assert ok is True
    assert sreg.get_active_strategy_id() == "s4_4h_ma"
    assert len(sreg.get_strategy_audit_log()) == 2


def test_reject_switch_when_bot_running(temp_db):
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('running', '1')")
    ok, msg = sreg.switch_active_strategy("macd_15m", confirmed=True)
    assert ok is False
    assert "running" in msg.lower()
    assert sreg.get_active_strategy_id() == "s4_4h_ma"


def test_reject_switch_when_open_positions_exist(temp_db):
    with db.conn() as c:
        c.execute(
            """INSERT INTO trades(opened_at, market, side, entry, qty, stop, take_profit, status, market_type)
               VALUES(?, ?, ?, ?, ?, ?, ?, 'OPEN', 'futures')""",
            (1700000000.0, "B-BTC_USDT", "LONG", 50000.0, 0.01, 49500.0, 51500.0),
        )
    ok, msg = sreg.switch_active_strategy("macd_15m", confirmed=True)
    assert ok is False
    assert "open" in msg.lower()
    assert sreg.get_active_strategy_id() == "s4_4h_ma"


def test_reject_invalid_strategy_id(temp_db):
    ok, msg = sreg.switch_active_strategy("nonexistent_strategy", confirmed=True)
    assert ok is False
    assert "invalid strategy id" in msg.lower()
    assert sreg.get_active_strategy_id() == "s4_4h_ma"


def test_rollback_on_db_failure_preserves_previous_strategy(temp_db, monkeypatch):
    def broken_log_event(*args, **kwargs):
        raise RuntimeError("simulated audit write failure")

    monkeypatch.setattr(db, "log_event", broken_log_event)
    ok, msg = sreg.switch_active_strategy("macd_15m", confirmed=True)
    assert ok is False
    assert "rolled back" in msg.lower()
    assert sreg.get_active_strategy_id() == "s4_4h_ma"


def test_backend_execution_dispatch(temp_db, monkeypatch):
    h4 = _dummy_ohlcv(250, "4h")
    h1 = _dummy_ohlcv(250, "1h")
    m15 = _dummy_ohlcv(250, "15min")

    called = {"s4": 0, "macd": 0}

    def fake_s4(h4_c, h1_c, adx_min=20.0, vol_mult=1.2):
        called["s4"] += 1
        return {"signal": "NO_TRADE", "atr_val": 100.0, "reason": "mock s4"}

    def fake_macd(h4_c, m15_c):
        called["macd"] += 1
        return {"signal": "NO_TRADE", "atr_val": 50.0, "reason": "mock macd", "strategy_id": "macd_15m"}

    monkeypatch.setattr(tc, "evaluate_fixed_strategy", fake_s4)
    monkeypatch.setattr(sreg, "_evaluate_macd_15m_strategy", fake_macd)

    res1 = sreg.evaluate_active_strategy(h4, h1, m15)
    assert res1["strategy_id"] == "s4_4h_ma"
    assert called["s4"] == 1 and called["macd"] == 0

    ok, _ = sreg.switch_active_strategy("macd_15m", confirmed=True)
    assert ok is True
    res2 = sreg.evaluate_active_strategy(h4, h1, m15)
    assert res2["strategy_id"] == "macd_15m"
    assert called["macd"] == 1


def test_bot_step_respects_paper_only_and_active_strategy(temp_db, monkeypatch):
    h4 = _dummy_ohlcv(250, "4h")
    h1 = _dummy_ohlcv(250, "1h")
    m15 = _dummy_ohlcv(250, "15min")
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('running', '1')")

    monkeypatch.setattr(bot, "candles", lambda pair, interval, limit=300: h4 if interval == "4h" else (m15 if interval == "15m" else h1))
    seen_ids = []
    monkeypatch.setattr(
        sreg,
        "evaluate_active_strategy",
        lambda h4_c, h1_c, m15_closed=None, adx_min=20.0, vol_mult=1.2: (
            seen_ids.append(sreg.get_active_strategy_id()) or {"signal": "NO_TRADE", "atr_val": 100.0, "reason": "test"}
        ),
    )

    last_candle = {}
    bot.step(last_candle)
    assert seen_ids == ["s4_4h_ma"]

    # Stop bot, switch to macd_15m, restart, step again
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('running', '0')")
    ok, _ = sreg.switch_active_strategy("macd_15m", confirmed=True)
    assert ok is True
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('running', '1')")
    bot.step({})
    assert seen_ids == ["s4_4h_ma", "macd_15m"]
