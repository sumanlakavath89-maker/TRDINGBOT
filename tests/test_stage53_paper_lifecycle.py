"""Stage 53 — Complete Paper Trading Execution Lifecycle Validation & Regression Tests."""
import os
import sys
import time
import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import accounting
import bot
import db
import risk
import trading_config as tc


@pytest.fixture
def paper_env(tmp_path, monkeypatch):
    test_db = str(tmp_path / "stage53_paper.db")
    monkeypatch.setattr(db, "DB", test_db)
    db.init()
    cfg = dict(tc.TRADING_CONFIG_DEFAULTS)
    tc.save_trading_config(cfg)
    db.set_setting("running", 1)
    # Fail loudly if ANY HTTP order endpoint is ever called during paper execution
    def _no_live_orders(*args, **kwargs):
        raise AssertionError(f"Live HTTP call attempted during paper execution: {args}")

    monkeypatch.setattr(tc.requests, "post", _no_live_orders)
    return cfg


def _make_df(closes, highs=None, lows=None, vols=None, step_sec=3600, base_ts=None):
    n = len(closes)
    base_ts = base_ts or (time.time() - n * step_sec)
    opens = [closes[0]] + list(closes[:-1])
    highs = highs if highs is not None else [c * 1.004 for c in closes]
    lows = lows if lows is not None else [c * 0.996 for c in closes]
    vols = vols if vols is not None else [100.0] * n
    return pd.DataFrame({
        "time": [base_ts + i * step_sec for i in range(n)],
        "open": opens,
        "high": highs,
        "low": lows,
        "close": closes,
        "volume": vols,
    })


def _bullish_4h_df(sep_high=False):
    # 220 bars of steady uptrend (fresh bull -> EMA50 > EMA200, sep <= 4%; or extended if sep_high)
    slope = 0.25 if sep_high else 0.04
    closes = [100.0 + i * slope for i in range(221)]
    return _make_df(closes, step_sec=14400)


def _bearish_4h_df():
    closes = [200.0 - i * 0.20 for i in range(221)]
    return _make_df(closes, step_sec=14400)


def _model_b_long_1h_df():
    # Oscillating uptrend keeping ADX in 20..24.5 and price close to EMA20, then EMA20 pullback reclaim
    closes = [100.0 + i * 0.17 + (0.9 if i % 4 in (0, 1) else -0.5) for i in range(75)]
    highs = [c + 0.6 for c in closes]
    lows = [c - 0.6 for c in closes]
    vols = [100.0] * 75
    # Pullback bar at -3 (closed), tight reclaim at -2 (last closed) just above EMA20, -1 is forming bar
    closes[-3] = closes[-4] - 1.2
    lows[-3] = closes[-4] - 2.0
    closes[-2] = closes[-4] - 0.4
    highs[-2] = closes[-2] + 0.4
    lows[-2] = closes[-3]
    closes[-1] = closes[-2]
    return _make_df(closes, highs=highs, lows=lows, vols=vols, step_sec=3600)


def _s44_short_1h_df():
    closes = [150.0 - i * 0.20 for i in range(75)]
    highs = [c + 0.35 for c in closes]
    lows = [c - 0.35 for c in closes]
    vols = [100.0] * 75
    # Breakdown on last closed bar (-2) below 20-bar low with volume > 1.2x SMA20
    prev_min = min(lows[-22:-2])
    closes[-2] = prev_min - 1.0
    lows[-2] = closes[-2] - 0.3
    vols[-2] = 250.0
    closes[-1] = closes[-2]
    return _make_df(closes, highs=highs, lows=lows, vols=vols, step_sec=3600)


def test_model_b_long_and_s44_short_signal_generation():
    h4_bull = _bullish_4h_df(sep_high=False).iloc[:-1]
    h1_long = _model_b_long_1h_df().iloc[:-1]
    res_long = tc.evaluate_fixed_strategy(h4_bull, h1_long, adx_min=20.0, vol_mult=1.2)
    assert res_long["signal"] == "LONG"
    assert "Model B" in res_long["reason"]

    # Model B blocks LONG when 4H EMA50/EMA200 separation > 4%
    h4_ext = _bullish_4h_df(sep_high=True).iloc[:-1]
    res_ext = tc.evaluate_fixed_strategy(h4_ext, h1_long, adx_min=20.0, vol_mult=1.2)
    assert res_ext["signal"] == "NO_TRADE"
    assert "4.0%" in res_ext["reason"]

    h4_bear = _bearish_4h_df().iloc[:-1]
    h1_short = _s44_short_1h_df().iloc[:-1]
    res_short = tc.evaluate_fixed_strategy(h4_bear, h1_short, adx_min=20.0, vol_mult=1.2)
    assert res_short["signal"] == "SHORT"
    assert "Original S4.4" in res_short["reason"]


def test_full_paper_lifecycle_1to3_tp_no_breakeven_and_sl(paper_env, monkeypatch):
    h4_bull = _bullish_4h_df(sep_high=False)
    h1_long = _model_b_long_1h_df()
    monkeypatch.setattr(bot, "candles", lambda pair, interval, limit=300: h1_long if interval == "1h" else h4_bull)

    last_candle = {}
    bot.step(last_candle)

    trades = db.get_trades()
    assert len(trades) == 1
    t = trades[0]
    assert t["status"] == "OPEN"
    assert t["side"] == "LONG"
    assert t["market_type"] == "futures"

    # Verify 1:3 RR TP calculation and 0.5% risk sizing incl. charges
    r_dist = abs(float(t["entry"]) - float(t["initial_stop"]))
    assert float(t["take_profit"]) == pytest.approx(float(t["entry"]) + 3.0 * r_dist, rel=1e-6)
    sizing = tc.calculate_planned_risk_and_sizing(paper_env, float(t["entry"]), float(t["initial_stop"]))
    assert sizing["planned_risk_usdt"] == 50.0
    assert sizing["total_estimated_risk_usdt"] <= 50.01

    # Simulate price hitting +2.0R (would have moved SL to BE in old S4, MUST NOT move here!)
    h1_be_check = h1_long.copy()
    h1_be_check.iloc[-1, h1_be_check.columns.get_loc("high")] = float(t["entry"]) + 2.0 * r_dist
    h1_be_check.iloc[-1, h1_be_check.columns.get_loc("low")] = float(t["entry"]) + 0.1 * r_dist
    monkeypatch.setattr(bot, "candles", lambda pair, interval, limit=300: h1_be_check if interval == "1h" else h4_bull)
    bot.step(last_candle)
    t_mid = db.get_trade_by_id(t["id"])
    assert t_mid["status"] == "OPEN"
    assert float(t_mid["stop"]) == pytest.approx(float(t["initial_stop"]), rel=1e-9)

    # Simulate hitting 3R Take Profit -> winning exit
    h1_tp = h1_long.copy()
    h1_tp.iloc[-1, h1_tp.columns.get_loc("high")] = float(t["take_profit"]) + 0.5
    h1_tp.iloc[-1, h1_tp.columns.get_loc("low")] = float(t["entry"])
    monkeypatch.setattr(bot, "candles", lambda pair, interval, limit=300: h1_tp if interval == "1h" else h4_bull)
    bot.step(last_candle)
    t_won = db.get_trade_by_id(t["id"])
    assert t_won["status"] == "CLOSED"
    assert t_won["reason"] == "take_profit"
    assert float(t_won["pnl"]) > 0


def test_duplicate_prevention_and_restart_recovery(paper_env, monkeypatch):
    h4_bull = _bullish_4h_df(sep_high=False)
    h1_long = _model_b_long_1h_df()
    monkeypatch.setattr(bot, "candles", lambda pair, interval, limit=300: h1_long if interval == "1h" else h4_bull)

    last_candle = {}
    bot.step(last_candle)
    assert len(db.get_trades()) == 1

    # Simulated application restart (fresh last_candle={}) on same closed candle -> must NOT duplicate
    bot.step({})
    assert len(db.get_trades()) == 1

    # New closed candle with another LONG signal while LONG is still OPEN -> blocked as SKIPPED_DUPLICATE
    h1_next = _model_b_long_1h_df()
    h1_next["time"] = h1_next["time"] + 3600.0
    monkeypatch.setattr(bot, "candles", lambda pair, interval, limit=300: h1_next if interval == "1h" else h4_bull)
    bot.step({})
    assert len(db.get_trades()) == 1
    sigs = db.get_signals()
    assert any(s["status"] == "SKIPPED_DUPLICATE" for s in sigs)


def test_daily_loss_limit_5pct_boundary_and_dashboard_metrics(paper_env, monkeypatch):
    s = db.get_settings()
    # 4.99% realized loss today (-499 USDT on 10,000) -> NOT breached
    with db.conn() as c:
        c.execute(
            "INSERT INTO trades (opened_at, closed_at, market, market_type, side, entry, stop, qty, exit, pnl, fees, status, reason) "
            "VALUES (?, ?, 'B-BTC_USDT', 'futures', 'LONG', 100.0, 95.0, 1.0, 95.0, -499.0, 1.0, 'CLOSED', 'stop')",
            (time.time() - 600, time.time() - 300),
        )
    b1 = risk.daily_pnl_breakdown(s, current_prices={"B-BTC_USDT": 100.0})
    assert b1["breached"] is False

    # Additional -1.0 USDT loss -> total -500.0 USDT (exactly 5% of 10,000) -> BREACHED
    with db.conn() as c:
        c.execute(
            "INSERT INTO trades (opened_at, closed_at, market, market_type, side, entry, stop, qty, exit, pnl, fees, status, reason) "
            "VALUES (?, ?, 'B-BTC_USDT', 'futures', 'LONG', 100.0, 95.0, 1.0, 99.0, -1.0, 0.2, 'CLOSED', 'stop')",
            (time.time() - 200, time.time() - 100),
        )
    # Open an active position that should be flattened when daily limit hits
    h4_bear = _bearish_4h_df()
    h1_short = _s44_short_1h_df()
    cur_px = float(h1_short["close"].iloc[-1])
    open_id = accounting.open_paper_trade(s, "B-BTC_USDT", "futures", "SHORT", cur_px - 2.0, cur_px + 10.0, 1.0, "test", take_profit=cur_px - 22.0)
    monkeypatch.setattr(bot, "candles", lambda pair, interval, limit=300: h1_short if interval == "1h" else h4_bear)

    bot.step({})
    closed_open = db.get_trade_by_id(open_id)
    assert closed_open["status"] == "CLOSED"
    assert closed_open["reason"] == "daily_loss_limit"

    # Dashboard analytics & risk metrics reflect realized loss & zero open positions
    all_trades = db.get_trades()
    analytics = accounting.compute_analytics(s, all_trades, {"B-BTC_USDT": 100.0})
    rsum = risk.portfolio_risk_summary(s, all_trades, {"B-BTC_USDT": 100.0})
    assert analytics["open_positions_count"] == 0
    assert analytics["realized_pnl"] < -499.0
    assert rsum["breached"] is True
    assert rsum["trading_status"] == "BLOCKED"


def test_stop_prevents_new_entries_and_preserves_open_positions(paper_env, monkeypatch):
    s = db.get_settings()
    open_id = accounting.open_paper_trade(s, "B-BTC_USDT", "futures", "LONG", 100.0, 95.0, 0.1, "active_paper", take_profit=115.0)
    ok, _ = tc.stop_paper_bot()
    assert ok is True
    assert db.get_settings()["running"] is False

    h4_bull = _bullish_4h_df(sep_high=False)
    h1_long = _model_b_long_1h_df()
    monkeypatch.setattr(bot, "candles", lambda pair, interval, limit=300: h1_long if interval == "1h" else h4_bull)

    bot.step({})
    # Existing open position is preserved and no new entry was opened
    trades = db.get_trades()
    assert len(trades) == 1
    assert trades[0]["id"] == open_id
    assert trades[0]["status"] == "OPEN"
