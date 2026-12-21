"""Tests for Step 3: Candle Processing, Monotonic Idempotency, Concurrency Lock, and Restart Recovery."""
import os
import sqlite3
import sys
import threading
import time
import numpy as np
import pandas as pd
import pytest
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bot
import db
import market_data
import strategy_registry as sreg


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_idempotency.db")
    monkeypatch.setattr(db, "DB", test_db)
    db.init()
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('running', '1')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('fee_pct', '0.059')")
    return test_db


def _make_df(n=250, freq="1h", start="2026-01-01", base=50000.0):
    ts = pd.date_range(start, periods=n, freq=freq, tz="UTC")
    ts_ms = (ts.astype("int64") // 10**6).astype(float)
    close = base + np.linspace(0, 500, n)
    return pd.DataFrame({
        "time": ts_ms,
        "dt": ts,
        "open": close - 10.0,
        "high": close + 30.0,
        "low": close - 30.0,
        "close": close,
        "volume": np.full(n, 1000.0),
    })


def test_sequential_duplicate_forming_and_out_of_order_candles(temp_db, monkeypatch):
    h4 = _make_df(250, "4h")
    h1_base = _make_df(250, "1h")
    eval_calls = []

    def fake_eval(h4_c, h1_c, m15_closed=None, adx_min=20.0, vol_mult=1.2):
        eval_calls.append(float(h1_c["time"].iloc[-1]))
        return {
            "signal": "NO_TRADE", "atr_val": 100.0, "reason": "ok",
            "trend_4h": "BULLISH", "ema_alignment": "OK", "adx_val": 25.0,
            "entry_ref": float(h1_c["close"].iloc[-1]), "stop_ref": None, "entry_cond": "NONE",
        }

    monkeypatch.setattr(sreg, "evaluate_active_strategy", fake_eval)

    # 1. Process closed candle N-2 (forming candle is N-1)
    h1_step1 = h1_base.iloc[:-1].copy()
    monkeypatch.setattr(bot, "candles", lambda pair, interval, limit=300: h4 if interval == "4h" else h1_step1)
    last = {}
    bot.step(last)
    assert len(eval_calls) == 1
    assert eval_calls[0] == float(h1_step1["time"].iloc[-2])  # forming candle excluded

    # 2. Duplicate response + mutated forming candle -> NOT reprocessed
    h1_dup = pd.concat([h1_step1, h1_step1.iloc[-2:-1]], ignore_index=True)
    h1_dup.loc[h1_dup.index[-1], "close"] = 99999.0  # forming bar change
    monkeypatch.setattr(bot, "candles", lambda pair, interval, limit=300: h4 if interval == "4h" else h1_dup)
    bot.step(last)
    assert len(eval_calls) == 1

    # 3. Out-of-order (shuffled) older candles -> normalized & skipped monotonically
    h1_older = h1_base.iloc[:-3].sample(frac=1.0, random_state=42).reset_index(drop=True)
    monkeypatch.setattr(bot, "candles", lambda pair, interval, limit=300: h4 if interval == "4h" else h1_older)
    bot.step(last)
    assert len(eval_calls) == 1

    # 4. Next sequential closed candle arrives -> processed once
    monkeypatch.setattr(bot, "candles", lambda pair, interval, limit=300: h4 if interval == "4h" else h1_base)
    bot.step(last)
    assert len(eval_calls) == 2
    assert eval_calls[1] == float(h1_base["time"].iloc[-2])


def test_missing_candles_api_timeout_and_db_failure_restart_recovery(temp_db, monkeypatch):
    h4 = _make_df(250, "4h")
    h1 = _make_df(250, "1h")
    monkeypatch.setattr(
        sreg,
        "evaluate_active_strategy",
        lambda *a, **kw: {"signal": "LONG", "atr_val": 100.0, "reason": "sig", "trend_4h": "BULLISH", "ema_alignment": "OK", "adx_val": 25.0, "entry_ref": 50500.0, "stop_ref": 50000.0, "entry_cond": "PULLBACK"},
    )

    # Missing candles -> DEGRADED_API, no state corruption
    monkeypatch.setattr(bot, "candles", lambda pair, interval, limit=300: pd.DataFrame())
    last = {}
    bot.step(last)
    assert db.get_state().get("bot_runner_status") == "DEGRADED"
    assert len(db.get_signals()) == 0

    # API timeout -> raises, caught by runner, candle NOT marked processed
    monkeypatch.setattr(bot, "candles", lambda pair, interval, limit=300: (_ for _ in ()).throw(requests.Timeout("timeout")))
    with pytest.raises(requests.Timeout):
        bot.step(last)
    assert len(db.get_trades()) == 0

    # Simulated DB failure during log_signal -> candle NOT marked processed!
    orig_log_signal = bot.log_signal
    fail_log = {"on": True}

    def flaky_log_signal(*a, **kw):
        if fail_log["on"]:
            raise sqlite3.OperationalError("disk full")
        return orig_log_signal(*a, **kw)

    monkeypatch.setattr(bot, "candles", lambda pair, interval, limit=300: h4 if interval == "4h" else h1)
    monkeypatch.setattr(bot, "log_signal", flaky_log_signal)
    monkeypatch.setattr(bot.accounting, "open_paper_trade", lambda *a, **kw: 1)
    with pytest.raises(sqlite3.OperationalError):
        bot.step(last)
    cid_sec = market_data._to_seconds(h1["time"].iloc[-2])
    assert db.is_candle_processed("s4_4h_ma", "B-BTC_USDT", "1h", cid_sec) is False

    # Restart recovery (fresh last={} dict, DB healthy again) -> processes candle once, then idempotent
    fail_log["on"] = False
    monkeypatch.setattr(
        sreg,
        "evaluate_active_strategy",
        lambda *a, **kw: {"signal": "NO_TRADE", "atr_val": 100.0, "reason": "ok", "trend_4h": "BULLISH", "ema_alignment": "OK", "adx_val": 25.0, "entry_ref": 50500.0, "stop_ref": None, "entry_cond": "NONE"},
    )
    bot.step({})
    assert db.is_candle_processed("s4_4h_ma", "B-BTC_USDT", "1h", cid_sec) is True
    assert len(db.get_signals()) == 1
    bot.step({})
    assert len(db.get_signals()) == 1  # No duplicate on retry


def test_overlapping_processing_prevented_and_both_strategies_independent(temp_db, monkeypatch):
    h4 = _make_df(250, "4h")
    h1 = _make_df(250, "1h")
    m15 = _make_df(250, "15min")

    # 1. Overlapping step() prevented by _STEP_LOCK
    entered = threading.Event()
    release = threading.Event()
    calls = {"n": 0}

    def slow_eval(*a, **kw):
        calls["n"] += 1
        entered.set()
        release.wait(timeout=2.0)
        return {"signal": "NO_TRADE", "atr_val": 100.0, "reason": "ok", "trend_4h": "BULLISH", "ema_alignment": "OK", "adx_val": 25.0, "entry_ref": 50000.0, "stop_ref": None, "entry_cond": "NONE"}

    monkeypatch.setattr(bot, "candles", lambda pair, interval, limit=300: h4 if interval == "4h" else (m15 if interval == "15m" else h1))
    monkeypatch.setattr(sreg, "evaluate_active_strategy", slow_eval)

    t1 = threading.Thread(target=bot.step, args=({},))
    t1.start()
    assert entered.wait(timeout=2.0)
    # Second overlapping call must return immediately without entering slow_eval
    bot.step({})
    release.set()
    t1.join(timeout=2.0)
    assert calls["n"] == 1

    # 2. Both strategies track independent processed candle keys
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('running', '0')")
    ok, _ = sreg.switch_active_strategy("macd_15m", confirmed=True)
    assert ok is True
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('running', '1')")
    bot.step({})
    assert calls["n"] == 2  # macd_15m processed its 15m candle independently of s4_4h_ma's 1h candle
    st = db.get_state()
    assert "last_candle_id_B-BTC_USDT_s4_4h_ma_1h" in st
    assert "last_candle_id_B-BTC_USDT_macd_15m_15m" in st
