"""Stage 4.2 Regression Tests: zero-look-ahead regime classification, Sharpe/Sortino, and benchmarks."""
import os
import sys
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import market_data
import regime_analysis as ra


def test_regime_classification_no_lookahead():
    """Mutating future 4H/1H bars after trade opened_at must not change regime classification."""
    base_dt = pd.Timestamp("2026-01-01 00:00:00", tz="UTC")
    n_h1 = 220 * 4
    h1_rows = []
    for i in range(n_h1):
        dt = base_dt + pd.Timedelta(hours=i)
        px = 100.0 + i * 0.1
        h1_rows.append({
            "time": dt.timestamp() * 1000.0,
            "open": px - 0.1,
            "high": px + 0.5,
            "low": px - 0.5,
            "close": px,
            "volume": 100.0,
            "dt": dt,
        })
    h1_df = pd.DataFrame(h1_rows)
    h4_df = market_data.resample_1h_to_4h(h1_df)

    open_ts = float(h1_df["time"].iloc[850]) / 1000.0
    trades_df = pd.DataFrame([{"opened_at": open_ts, "closed_at": open_ts + 3600.0, "pnl": 10.0}])

    reg1 = ra.classify_trade_regimes(trades_df, h1_df, h4_df)

    # Mutate all bars strictly after open_ts
    h1_mut = h1_df.copy()
    h1_mut.loc[855:, "close"] = 1.0
    h1_mut.loc[855:, "low"] = 0.5
    h4_mut = market_data.resample_1h_to_4h(h1_mut)
    reg2 = ra.classify_trade_regimes(trades_df, h1_mut, h4_mut)

    assert reg1["trend_regime"].iloc[0] == reg2["trend_regime"].iloc[0]
    assert reg1["vol_regime"].iloc[0] == reg2["vol_regime"].iloc[0]
    assert reg1["adx_regime"].iloc[0] == reg2["adx_regime"].iloc[0]


def test_buy_and_hold_and_return_metrics():
    base_dt = pd.Timestamp("2026-01-01 00:00:00", tz="UTC")
    h1_rows = [
        {
            "time": (base_dt + pd.Timedelta(hours=i)).timestamp() * 1000.0,
            "open": 100.0 + i,
            "high": 101.0 + i,
            "low": 99.0 + i,
            "close": 100.0 + i,
            "volume": 50.0,
            "dt": base_dt + pd.Timedelta(hours=i),
        }
        for i in range(48)
    ]
    h1_df = pd.DataFrame(h1_rows)
    bh = ra.compute_buy_and_hold(h1_df, "2026-01-01", "2026-01-02", initial_capital=5000.0)
    assert bh is not None
    assert bh["net_profit"] > 0
    assert bh["sharpe"] is not None
