"""Tests for Step 4: Daily Capital Compounding and Equity Integrity Audit."""
from datetime import datetime
import os
import sqlite3
import sys
import threading
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import accounting
import compounding
import db


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_step4_equity.db")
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


def _ist_ts(y, m, d, hh=12, mm=0, ss=0):
    return datetime(y, m, d, hh, mm, ss, tzinfo=compounding.IST).timestamp()


def test_open_position_crossing_midnight_never_double_counted(temp_db):
    s = db.get_settings()
    d1_open = _ist_ts(2026, 12, 10, 22, 0)
    with db.conn() as c:
        c.execute(
            """INSERT INTO trades(
                opened_at, market, market_type, side, entry, stop, qty,
                fees, entry_fee, slippage, funding, status, reason
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (d1_open, "B-BTC_USDT", "futures", "LONG", 50000.0, 49500.0, 0.1, 2.95, 2.95, 2.5, 0.0, "OPEN", "test"),
        )

    # 23:59:59 IST on Dec 10: unrealized P&L is positive, so live equity > 5000
    c1 = compounding.sync_daily_compounding(s, current_prices={"B-BTC_USDT": 51000.0}, now_ts=_ist_ts(2026, 12, 10, 23, 59, 59))
    assert c1["today_realized_pnl"] == pytest.approx(0.0)
    assert c1["today_unrealized_pnl"] > 0.0
    assert c1["today_closing_equity"] > 5000.0

    # 00:00:01 IST on Dec 11: Dec 10 finalized with realized only (5000.0), so Dec 11 starts at 5000.0
    c2 = compounding.sync_daily_compounding(s, current_prices={"B-BTC_USDT": 51000.0}, now_ts=_ist_ts(2026, 12, 11, 0, 0, 1))
    assert c2["today_starting_capital"] == pytest.approx(5000.0)

    # Close trade on Dec 11 for +90 net -> total equity is 5090.0 (counted ONCE, not 5090 + unrealized!)
    with db.conn() as c:
        c.execute(
            "UPDATE trades SET status='CLOSED', closed_at=?, exit=51000.0, pnl=90.0, fees=6.0, slippage=5.0, funding=1.0",
            (_ist_ts(2026, 12, 11, 10, 0),),
        )
    c2_after = compounding.sync_daily_compounding(s, now_ts=_ist_ts(2026, 12, 11, 12, 0))
    assert c2_after["today_starting_capital"] == pytest.approx(5000.0)
    assert c2_after["today_realized_pnl"] == pytest.approx(90.0)
    assert c2_after["today_closing_equity"] == pytest.approx(5090.0)


def test_concurrent_midnight_reset_and_db_unavailable_recovery(temp_db, monkeypatch):
    s = db.get_settings()
    compounding.sync_daily_compounding(s, now_ts=_ist_ts(2026, 12, 10, 23, 59, 0))

    # Simulate DB unavailable during midnight reset -> raises OperationalError cleanly without corrupting Dec 10
    orig_get = db.get_daily_snapshots
    monkeypatch.setattr(db, "get_daily_snapshots", lambda *a, **kw: (_ for _ in ()).throw(sqlite3.OperationalError("database is locked")))
    with pytest.raises(sqlite3.OperationalError):
        compounding.sync_daily_compounding(s, now_ts=_ist_ts(2026, 12, 11, 0, 0, 5))

    # DB recovers -> concurrent calls at 00:00:10 IST produce single clean rollover
    monkeypatch.setattr(db, "get_daily_snapshots", orig_get)
    results = []
    barrier = threading.Barrier(4)

    def worker():
        barrier.wait()
        results.append(compounding.sync_daily_compounding(s, now_ts=_ist_ts(2026, 12, 11, 0, 0, 10)))

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=3.0)

    assert len(results) == 4
    assert all(r["ist_date"] == "2026-12-11" and r["today_starting_capital"] == pytest.approx(5000.0) for r in results)
    assert len(db.get_daily_snapshots()) == 2


def test_dashboard_balance_equity_matches_compounding_and_analytics(temp_db):
    s = db.get_settings()
    with db.conn() as c:
        c.execute(
            """INSERT INTO trades(
                opened_at, closed_at, market, market_type, side, entry, stop,
                qty, exit, pnl, fees, slippage, funding, status, reason
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (_ist_ts(2026, 12, 10, 10, 0), _ist_ts(2026, 12, 10, 14, 0), "B-BTC_USDT", "futures", "LONG", 50000.0, 49500.0, 0.1, 52000.0, 180.0, 6.0, 5.0, 1.0, "CLOSED", "take_profit"),
        )
    compounding.sync_daily_compounding(s, now_ts=_ist_ts(2026, 12, 10, 20, 0))
    comp2 = compounding.sync_daily_compounding(s, now_ts=_ist_ts(2026, 12, 11, 12, 0))

    trades = db.get_trades()
    analytics = accounting.compute_analytics(s, trades, {"B-BTC_USDT": 52000.0}, now_ts=_ist_ts(2026, 12, 11, 12, 0))
    orig_cap = comp2["original_configured_capital"]
    cur_balance = orig_cap + analytics["realized_pnl"]
    assert cur_balance == pytest.approx(5180.0)
    assert comp2["current_compounded_capital"] == pytest.approx(5180.0)

    bal_df, eq_df, max_bal, max_eq = accounting.build_balance_equity_history(
        starting_capital=orig_cap,
        trades=trades,
        snapshots=comp2["history"],
        current_balance=cur_balance,
        current_equity=comp2["current_compounded_capital"],
        now_ts=_ist_ts(2026, 12, 11, 12, 0),
    )
    assert max_bal == pytest.approx(5180.0)
    assert max_eq == pytest.approx(5180.0)
    assert not bal_df.empty and not eq_df.empty
