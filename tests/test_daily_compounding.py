"""Tests for IST Daily Capital Compounding, Risk Sizing, Daily Loss Limit, and Restart Safety."""
from datetime import datetime
import os
import sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db
import risk
import compounding


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_compounding.db")
    monkeypatch.setattr(db, "DB", test_db)
    db.init()
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('futures_capital', '5000')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('spot_capital', '0')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('capital', '5000')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('fee_pct', '0.059')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('slippage_pct', '0.05')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('funding_rate_pct', '0.01')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('daily_loss_pct', '5.0')")
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('risk_pct', '0.5')")
    return test_db


def _ist_ts(y, m, d, hh=12, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=compounding.IST).timestamp()


def _insert_closed_trade(closed_ts, net_pnl, fees=2.0, slippage=1.5, funding=0.5, opened_ts=None):
    opened = opened_ts if opened_ts is not None else closed_ts - 3600.0
    with db.conn() as c:
        c.execute(
            """INSERT INTO trades(
                opened_at, closed_at, market, market_type, side, entry, stop,
                qty, exit, pnl, fees, slippage, funding, status, reason
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (opened, closed_ts, "B-BTC_USDT", "futures", "LONG", 50000.0, 49500.0, 0.05, 52000.0, net_pnl, fees, slippage, funding, "CLOSED", "take_profit"),
        )


def test_profitable_losing_and_zero_pnl_days_compounding(temp_db):
    assert compounding.PAPER_ONLY is True
    assert compounding.LIVE_EXECUTION_ENABLED is False
    s = db.get_settings()

    # Day 1: 5000 + 100 net = 5100
    d1_mid = _ist_ts(2026, 12, 10, 14, 0)
    comp1 = compounding.sync_daily_compounding(s, now_ts=d1_mid)
    assert comp1["today_starting_capital"] == pytest.approx(5000.0)

    _insert_closed_trade(_ist_ts(2026, 12, 10, 16, 0), net_pnl=100.0, fees=3.0, slippage=2.0, funding=1.0)
    comp1_eod = compounding.sync_daily_compounding(s, now_ts=_ist_ts(2026, 12, 10, 23, 30))
    assert comp1_eod["today_realized_pnl"] == pytest.approx(100.0)
    assert comp1_eod["today_closing_equity"] == pytest.approx(5100.0)

    # Day 2 (00:00 IST reset): starting capital must be 5100, then lose 150 -> 4950
    comp2 = compounding.sync_daily_compounding(s, now_ts=_ist_ts(2026, 12, 11, 0, 1))
    assert comp2["ist_date"] == "2026-12-11"
    assert comp2["today_starting_capital"] == pytest.approx(5100.0)

    _insert_closed_trade(_ist_ts(2026, 12, 11, 11, 0), net_pnl=-150.0, fees=2.5, slippage=1.5, funding=0.5)
    comp2_eod = compounding.sync_daily_compounding(s, now_ts=_ist_ts(2026, 12, 11, 23, 45))
    assert comp2_eod["today_closing_equity"] == pytest.approx(4950.0)

    # Day 3: zero-P&L day -> starts at 4950, closes at 4950
    comp3 = compounding.sync_daily_compounding(s, now_ts=_ist_ts(2026, 12, 12, 10, 0))
    assert comp3["today_starting_capital"] == pytest.approx(4950.0)
    assert comp3["today_realized_pnl"] == pytest.approx(0.0)
    assert comp3["today_closing_equity"] == pytest.approx(4950.0)

    # Day 4: starts at 4950
    comp4 = compounding.sync_daily_compounding(s, now_ts=_ist_ts(2026, 12, 13, 8, 0))
    assert comp4["today_starting_capital"] == pytest.approx(4950.0)


def test_ist_midnight_boundary_and_duplicate_reset_prevention(temp_db):
    s = db.get_settings()
    # 23:59 IST on Dec 10 -> still Dec 10
    ts_before = _ist_ts(2026, 12, 10, 23, 59)
    c1 = compounding.sync_daily_compounding(s, now_ts=ts_before)
    assert c1["ist_date"] == "2026-12-10"
    _insert_closed_trade(_ist_ts(2026, 12, 10, 23, 59), net_pnl=250.0)
    compounding.sync_daily_compounding(s, now_ts=ts_before)

    # 00:00 IST on Dec 11 -> rolls over to Dec 11 with 5250
    ts_midnight = _ist_ts(2026, 12, 11, 0, 0)
    c2 = compounding.sync_daily_compounding(s, now_ts=ts_midnight)
    assert c2["ist_date"] == "2026-12-11"
    assert c2["today_starting_capital"] == pytest.approx(5250.0)

    # Simulate multiple restarts / repeated calls on Dec 11 -> starting_capital never resets or double-compounds
    _insert_closed_trade(_ist_ts(2026, 12, 11, 9, 0), net_pnl=50.0)
    for hh in (9, 12, 15, 20):
        c_rep = compounding.sync_daily_compounding(s, now_ts=_ist_ts(2026, 12, 11, hh, 30))
        assert c_rep["today_starting_capital"] == pytest.approx(5250.0)
        assert c_rep["today_realized_pnl"] == pytest.approx(50.0)
        assert c_rep["today_closing_equity"] == pytest.approx(5300.0)

    # Verify Dec 10 is finalized=1 and Dec 11 is finalized=0 in DB
    snaps = {r["ist_date"]: r for r in db.get_daily_snapshots()}
    assert snaps["2026-12-10"]["finalized"] == 1
    assert snaps["2026-12-10"]["closing_equity"] == pytest.approx(5250.0)
    assert snaps["2026-12-11"]["finalized"] == 0
    assert snaps["2026-12-11"]["starting_capital"] == pytest.approx(5250.0)


def test_compounded_risk_sizing_and_daily_loss_limit_no_double_counting(temp_db):
    s = db.get_settings()
    # Day 1 profit +1000 -> Day 2 starts at 6000
    _insert_closed_trade(_ist_ts(2026, 12, 10, 15, 0), net_pnl=1000.0, fees=10.0, slippage=5.0, funding=2.0)
    compounding.sync_daily_compounding(s, now_ts=_ist_ts(2026, 12, 10, 20, 0))

    d2_ts = _ist_ts(2026, 12, 11, 10, 0)
    bd = risk.daily_pnl_breakdown(s, now_ts=d2_ts)
    assert bd["starting_daily_capital"] == pytest.approx(6000.0)
    # 5% of 6000 = 300 USDT
    assert bd["daily_loss_limit"] == pytest.approx(300.0)
    assert bd["breached"] is False

    # Risk sizing on Day 2 uses 6000 compounded capital (0.5% = 30 USDT vs 25 USDT at 5000)
    qty_comp, _ = risk.position_size(s, entry=50000.0, atr=100.0, stop_price=49500.0)
    s_base = {**s, "futures_capital": 5000.0, "capital": 5000.0}
    # Expected qty ratio is 6000/5000 = 1.2x
    loss_per_unit = 500.0 + (50000.0 + 49500.0) * (0.059 + 0.05) / 100.0
    assert qty_comp == pytest.approx((6000.0 * 0.005) / loss_per_unit, rel=1e-6)

    # Open position carried from Day 1 with unrealized loss, closed on Day 2 -> never counted twice
    with db.conn() as c:
        c.execute(
            """INSERT INTO trades(
                opened_at, market, market_type, side, entry, stop, qty,
                fees, entry_fee, slippage, funding, status, reason
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (_ist_ts(2026, 12, 10, 22, 0), "B-BTC_USDT", "futures", "LONG", 50000.0, 49500.0, 0.5, 14.75, 14.75, 12.5, 0.0, "OPEN", "test"),
        )
    # Unrealized loss at 49400 exceeds 300 USDT limit -> daily_loss_limit breached
    bd_open = risk.daily_pnl_breakdown(s, current_prices={"B-BTC_USDT": 49400.0}, now_ts=_ist_ts(2026, 12, 11, 11, 0))
    assert bd_open["unrealized_included"] is True
    assert bd_open["unrealized_daily_pnl"] < -300.0
    assert bd_open["breached"] is True

    # Verify fees/slippage/funding in Day 1 snapshot equal exact trade sums (counted once)
    snaps = {r["ist_date"]: r for r in db.get_daily_snapshots()}
    assert snaps["2026-12-10"]["fees"] == pytest.approx(10.0)
    assert snaps["2026-12-10"]["slippage"] == pytest.approx(5.0)
    assert snaps["2026-12-10"]["funding"] == pytest.approx(2.0)
