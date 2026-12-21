"""Tests for Step 2: Background Runner Reliability, Heartbeat, Lockfile, and Error Recovery."""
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
import strategy_registry as sreg


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_runner.db")
    monkeypatch.setattr(db, "DB", test_db)
    db.init()
    return test_db


def _mock_candles(n=250, freq="1h", base=50000.0):
    ts = pd.date_range("2026-01-01", periods=n, freq=freq, tz="UTC")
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


def test_normal_continuous_execution_and_heartbeat_updates(temp_db, tmp_path, monkeypatch):
    lock_path = str(tmp_path / "runner.lock")
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('running', '1')")

    h4 = _mock_candles(250, "4h")
    h1 = _mock_candles(250, "1h")
    monkeypatch.setattr(bot, "candles", lambda pair, interval, limit=300: h4 if interval == "4h" else h1)
    monkeypatch.setattr(
        sreg,
        "evaluate_active_strategy",
        lambda *args, **kwargs: {"signal": "NO_TRADE", "atr_val": 100.0, "reason": "test", "trend_4h": "BULLISH", "ema_alignment": "OK", "adx_val": 25.0, "entry_ref": 50000.0, "stop_ref": None, "entry_cond": "NONE"},
    )

    rc = bot.run_forever(interval_sec=0.01, lock_path=lock_path, max_iterations=2)
    assert rc == 0
    assert not os.path.exists(lock_path)

    st = db.get_state()
    assert st.get("bot_heartbeat_ts") is not None
    assert st.get("last_processed_candle_ts") is not None
    assert st.get("bot_consecutive_errors") == "0"


def test_stale_heartbeat_detection(temp_db):
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('running', '1')")
    now = 1700000500.0

    # Fresh heartbeat -> HEALTHY
    db.set_state("bot_heartbeat_ts", str(now - 20.0))
    db.set_state("bot_runner_status", "HEALTHY")
    h_ok = bot.get_runner_health(now_ts=now)
    assert h_ok["status"] == "HEALTHY"
    assert h_ok["stale"] is False

    # Stale heartbeat (> 120s) -> STALE
    db.set_state("bot_heartbeat_ts", str(now - 200.0))
    h_stale = bot.get_runner_health(now_ts=now)
    assert h_stale["status"] == "STALE"
    assert h_stale["stale"] is True


def test_api_timeout_and_internet_disconnection_recovery(temp_db, tmp_path, monkeypatch):
    lock_path = str(tmp_path / "runner.lock")
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('running', '1')")

    h4 = _mock_candles(250, "4h")
    h1 = _mock_candles(250, "1h")
    calls = {"n": 0}

    def flaky_candles(pair, interval, limit=300):
        calls["n"] += 1
        if calls["n"] <= 1:
            raise requests.Timeout("CoinDCX API timeout")
        if calls["n"] <= 2:
            raise requests.ConnectionError("Network unreachable")
        return h4 if interval == "4h" else h1

    monkeypatch.setattr(bot, "candles", flaky_candles)
    monkeypatch.setattr(
        sreg,
        "evaluate_active_strategy",
        lambda *args, **kwargs: {"signal": "NO_TRADE", "atr_val": 100.0, "reason": "ok", "trend_4h": "BULLISH", "ema_alignment": "OK", "adx_val": 25.0, "entry_ref": 50000.0, "stop_ref": None, "entry_cond": "NONE"},
    )

    rc = bot.run_forever(interval_sec=0.01, lock_path=lock_path, max_iterations=4)
    assert rc == 0
    st = db.get_state()
    assert st.get("bot_consecutive_errors") == "0"
    logs = db.get_logs(level="ERROR", limit=10)
    assert len(logs) >= 2

    # Empty candle frame handled gracefully as DEGRADED without crashing
    monkeypatch.setattr(bot, "candles", lambda pair, interval, limit=300: pd.DataFrame())
    bot.step({})
    assert db.get_state().get("bot_runner_status") == "DEGRADED"


def test_duplicate_process_prevention_and_stale_lock_cleanup(temp_db, tmp_path, monkeypatch):
    lock_path = str(tmp_path / "runner.lock")
    with open(lock_path, "w", encoding="utf-8") as fh:
        fh.write("999999")

    # Case 1: Live PID holds lock -> blocked
    monkeypatch.setattr(bot, "_is_pid_alive", lambda pid: pid == 999999)
    ok, owner = bot.acquire_runner_lock(lock_path)
    assert ok is False
    assert owner == 999999
    assert bot.run_forever(interval_sec=0.01, lock_path=lock_path, max_iterations=1) == 1

    # Case 2: Dead PID left stale lock -> cleaned up and acquired
    monkeypatch.setattr(bot, "_is_pid_alive", lambda pid: False)
    ok2, owner2 = bot.acquire_runner_lock(lock_path)
    assert ok2 is True
    assert owner2 == os.getpid()
    bot.release_runner_lock(lock_path)
    assert not os.path.exists(lock_path)


def test_graceful_shutdown_process_restart_and_db_recovery(temp_db, tmp_path, monkeypatch):
    lock_path = str(tmp_path / "runner.lock")
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('running', '0')")

    # Simulate temporary DB failure on iteration 1, then recovery on iteration 2
    orig_step = bot.step
    attempts = {"n": 0}

    def flaky_db_step(last_candle):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise sqlite3.OperationalError("database is locked")
        return orig_step(last_candle)

    monkeypatch.setattr(bot, "step", flaky_db_step)
    stop_ev = threading.Event()
    rc1 = bot.run_forever(interval_sec=0.01, lock_path=lock_path, stop_event=stop_ev, max_iterations=2)
    assert rc1 == 0
    assert attempts["n"] == 2
    assert not os.path.exists(lock_path)

    # Restart cleanly after shutdown
    monkeypatch.setattr(bot, "step", orig_step)
    rc2 = bot.run_forever(interval_sec=0.01, lock_path=lock_path, max_iterations=1)
    assert rc2 == 0
    assert not os.path.exists(lock_path)
