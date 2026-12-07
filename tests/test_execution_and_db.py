"""Stage 2 Tests — Areas 3 & 4: Execution edge cases and database reliability."""
import os
import sys
import time
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db
import accounting
import bot


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_bot.db")
    monkeypatch.setattr(db, "DB", test_db)
    db.init()
    return test_db


def _make_1h_df(rows):
    df = pd.DataFrame(rows)
    df["dt"] = pd.to_datetime(df["time"], unit="s", utc=True)
    return df


def test_stop_loss_gap_and_trailing_stop_progression(temp_db, monkeypatch):
    """Verify stop-loss triggers on gap-through and trailing stop only ratchets favorably."""
    s = db.get_settings()
    s["atr_trail_mult"] = 2.0

    # Open LONG at 100.0, stop=95.0
    tid = accounting.open_paper_trade(s, "B-BTC_USDT", "futures", "LONG", 100.0, 95.0, 1.0, "test")

    # Build 20 closed bars with ~2.0 ATR, then a forming bar that rallies to 110 (low=99)
    base_ts = 1700000000.0
    bars = [
        {"time": base_ts + i * 3600, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 100.0}
        for i in range(20)
    ]
    bars.append({"time": base_ts + 20 * 3600, "open": 100.0, "high": 110.0, "low": 99.0, "close": 109.0, "volume": 150.0})
    monkeypatch.setattr(bot, "candles", lambda pair, interval, limit=300: _make_1h_df(bars))

    bot.manage(s)
    t_after_rally = db.get_trade_by_id(tid)
    assert t_after_rally["status"] == "OPEN"
    # Trail stop should have moved up above 95.0 (approx 110 - 2*2 = 106)
    assert t_after_rally["stop"] > 95.0
    ratcheted_stop = t_after_rally["stop"]

    # Adverse bar that does NOT hit stop should NOT lower the trailing stop
    bars[-1] = {"time": base_ts + 20 * 3600, "open": 109.0, "high": 109.0, "low": ratcheted_stop + 0.5, "close": 107.0, "volume": 120.0}
    bot.manage(s)
    t_after_dip = db.get_trade_by_id(tid)
    assert t_after_dip["status"] == "OPEN"
    assert t_after_dip["stop"] == ratcheted_stop

    # Gap down / adverse spike below stop closes trade at stop
    bars[-1] = {"time": base_ts + 20 * 3600, "open": 90.0, "high": 91.0, "low": 88.0, "close": 89.0, "volume": 200.0}
    bot.manage(s)
    t_closed = db.get_trade_by_id(tid)
    assert t_closed["status"] == "CLOSED"
    assert t_closed["exit"] == pytest.approx(ratcheted_stop)
    assert t_closed["reason"] == "stop"


def test_liquidation_estimates_and_funding_intervals(temp_db):
    """Verify liquidation price formulas for LONG/SHORT/Spot and funding scaling across holding periods."""
    # Spot has no liquidation
    assert accounting.estimate_liquidation_price(50000.0, "LONG", 1.0, "spot") is None

    # Futures LONG 10x: 50000 * (1 - 0.1 + 0.005) = 45250
    liq_long = accounting.estimate_liquidation_price(50000.0, "LONG", 10.0, "futures")
    assert liq_long == pytest.approx(45250.0)

    # Futures SHORT 10x: 50000 * (1 + 0.1 - 0.005) = 54750
    liq_short = accounting.estimate_liquidation_price(50000.0, "SHORT", 10.0, "futures")
    assert liq_short == pytest.approx(54750.0)

    # Funding across 0h, 4h, 8h, 24h
    f0 = accounting.calc_funding(10000.0, 1.0, 1000.0, 1000.0, 0.01, "futures")
    f4 = accounting.calc_funding(10000.0, 1.0, 1000.0, 1000.0 + 4 * 3600, 0.01, "futures")
    f8 = accounting.calc_funding(10000.0, 1.0, 1000.0, 1000.0 + 8 * 3600, 0.01, "futures")
    f24 = accounting.calc_funding(10000.0, 1.0, 1000.0, 1000.0 + 24 * 3600, 0.01, "futures")
    f_spot = accounting.calc_funding(10000.0, 1.0, 1000.0, 1000.0 + 24 * 3600, 0.01, "spot")

    assert f0 == 0.0
    assert f4 == pytest.approx(0.5)
    assert f8 == pytest.approx(1.0)
    assert f24 == pytest.approx(3.0)
    assert f_spot == 0.0


def test_db_restart_persistence_and_idempotent_migrations(temp_db):
    """Verify db.init() is idempotent and preserves trades, settings, and open positions across restarts."""
    db.set_setting("capital", 25000)
    s = db.get_settings()
    tid = accounting.open_paper_trade(s, "B-BTC_USDT", "futures", "LONG", 50000.0, 49000.0, 0.05, "persist")

    # Simulate restart by calling db.init() repeatedly
    db.init()
    db.init()

    s_reloaded = db.get_settings()
    assert s_reloaded["capital"] == 25000.0
    assert s_reloaded["running"] is False  # stopped by default

    open_list = db.get_trades(status="OPEN")
    assert len(open_list) == 1
    assert open_list[0]["id"] == tid
    assert open_list[0]["signal_note"] == "persist"


def test_bot_step_duplicate_candle_prevention(temp_db, monkeypatch):
    """Verify bot.step processes each closed 1H candle at most once."""
    db.set_setting("running", 1)
    base_ts = 1700000000.0
    h1_rows = [
        {"time": base_ts + i * 3600, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 100.0}
        for i in range(70)
    ]
    h4_rows = [
        {"time": base_ts + i * 14400, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 400.0}
        for i in range(220)
    ]

    def mock_candles(pair, interval, limit=300):
        return _make_1h_df(h1_rows if interval == "1h" else h4_rows)

    monkeypatch.setattr(bot, "candles", mock_candles)
    last_candle = {}

    bot.step(last_candle)
    sigs_1 = db.get_signals()
    assert len(sigs_1) == 1

    # Calling step again on the same closed candle must not log a duplicate signal
    bot.step(last_candle)
    sigs_2 = db.get_signals()
    assert len(sigs_2) == 1
