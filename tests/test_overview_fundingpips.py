"""Tests for FundingPips-inspired Overview performance score, balance/equity history, and charts."""
import os
import sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import accounting
import ui_components as ui


def test_performance_score_zero_trades():
    analytics = {"win_rate": None, "avg_rr": None, "max_drawdown_pct": None}
    scores = accounting.compute_performance_score([], analytics)
    assert scores["has_trades"] is False
    assert scores["overall"] == 0.0
    assert scores["consistency"] == 0.0
    assert scores["risk_reward"] == 0.0
    assert scores["win_rate"] == 0.0
    assert scores["stop_loss_usage"] == 0.0


def test_performance_score_with_real_trades():
    trades = [
        {"id": 1, "status": "CLOSED", "stop": 49500.0, "pnl": 150.0},
        {"id": 2, "status": "CLOSED", "stop": 50500.0, "pnl": -50.0},
    ]
    analytics = {
        "win_rate": 50.0,
        "avg_rr": 3.0,
        "max_drawdown_pct": 1.0,
        "winning_trades": 1,
        "losing_trades": 1,
    }
    scores = accounting.compute_performance_score(trades, analytics)
    assert scores["has_trades"] is True
    assert scores["win_rate"] == pytest.approx(50.0)
    assert scores["risk_reward"] == pytest.approx(100.0)
    assert scores["stop_loss_usage"] == pytest.approx(100.0)
    assert scores["consistency"] == pytest.approx(95.0)
    assert scores["overall"] == pytest.approx((95.0 + 100.0 + 50.0 + 100.0) / 4.0, abs=0.1)

    fig = ui.chart_performance_radar(scores)
    assert fig is not None
    assert len(fig.data) == 1


def test_balance_equity_history_and_chart():
    trades = [
        {"id": 1, "status": "CLOSED", "side": "LONG", "opened_at": 1765000000.0, "closed_at": 1765003600.0, "pnl": 200.0},
        {"id": 2, "status": "CLOSED", "side": "SHORT", "opened_at": 1765010000.0, "closed_at": 1765013600.0, "pnl": -50.0},
    ]
    snapshots = [
        {"ist_date": "2025-12-06", "closing_equity": 5200.0},
        {"ist_date": "2025-12-07", "closing_equity": 5150.0},
    ]
    bal_df, eq_df, max_bal, max_eq = accounting.build_balance_equity_history(
        starting_capital=5000.0,
        trades=trades,
        snapshots=snapshots,
        current_balance=5150.0,
        current_equity=5180.0,
        now_ts=1765100000.0,
    )
    assert max_bal == pytest.approx(5200.0)
    assert max_eq == pytest.approx(5200.0)
    assert len(bal_df) == 4
    assert len(eq_df) == 3

    fig = ui.chart_balance_equity_history(bal_df, eq_df)
    assert fig is not None
    names = [t.name for t in fig.data]
    assert "Account Balance (Realized)" in names
    assert "Account Equity (Compounded / MTM)" in names
