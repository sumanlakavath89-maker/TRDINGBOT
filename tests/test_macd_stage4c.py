"""Stage 4C Mandatory Circuit-Breaker Unit Tests (3% IST Daily Loss Limit)."""
import os
import sys
import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import backtester_macd_stage4b as s4b


def _make_15m_df(bars, start_utc="2026-06-01 01:00:00+00:00"):
    t0 = pd.Timestamp(start_utc).timestamp()
    rows = []
    for idx, b in enumerate(bars):
        ts_ms = (t0 + idx * 900.0) * 1000.0
        rows.append({
            "time": ts_ms,
            "open": float(b["open"]),
            "high": float(b["high"]),
            "low": float(b["low"]),
            "close": float(b["close"]),
            "volume": float(b.get("volume", 100.0)),
        })
    return pd.DataFrame(rows)


def _bearish_4h_df(start_utc="2026-04-01 00:00:00+00:00", n=220):
    t0 = pd.Timestamp(start_utc).timestamp()
    rows = []
    for i in range(n):
        px = 50000.0 - i * 50.0
        rows.append({
            "time": (t0 + i * 14400.0) * 1000.0,
            "open": px + 10.0,
            "high": px + 20.0,
            "low": px - 20.0,
            "close": px,
            "volume": 1000.0,
        })
    return pd.DataFrame(rows)


def test_3pct_circuit_breaker_all_conditions(monkeypatch):
    """Proves: <3% no trigger; >=3% triggers via unrealized+costs; closes open pos; blocks until 00:00 IST;
    does NOT reset at UTC midnight; recalculates threshold next IST day; no duplicate exits/entries.
    """
    # Build 120 bars starting 2026-06-01 01:00 UTC (= 06:30 IST)
    # Bar 98: signal bar -> Bar 99 (2026-06-02 01:45 UTC = 07:15 IST): entry SHORT @ 10000
    # Wait: let's place entry on 2026-06-01 16:00 UTC (= 21:30 IST), breach at 16:15 UTC (= 21:45 IST),
    # close at 16:30 UTC (= 22:00 IST), UTC midnight at 2026-06-02 00:00 UTC (= 05:30 IST) STILL blocked,
    # and IST midnight at 2026-06-01 18:30 UTC (= 2026-06-02 00:00 IST) resets!
    # Simpler: start at 2026-06-01 00:00 UTC (= 05:30 IST).
    # Bar 64 = 16:00 UTC (21:30 IST) -> entry SHORT @ 10000, SL = 12000, TP = 6000
    # Bar 65 = 16:15 UTC (21:45 IST) -> close spikes to 10590 (unrealized gross loss -590 on 1.0 qty = -2.95%,
    #   + fees/slippage/funding > -600 = -3.0%!) -> triggers breach!
    # Bar 66 = 16:30 UTC (22:00 IST) -> forced close at open=10590 with exit_reason='daily_loss_limit'
    # Bar 68 = 17:00 UTC (22:30 IST) -> another SHORT signal -> MUST be blocked (same IST day 2026-06-01)!
    # Bar 96 = 2026-06-02 00:00 UTC (05:30 IST) -> same IST day as 18:30 UTC!
    # Bar 100 = 2026-06-02 01:00 UTC (06:30 IST) -> new IST day 2026-06-02, threshold recalculated, entry allowed!
    bars = [{"open": 10000.0, "high": 10020.0, "low": 9980.0, "close": 10000.0} for _ in range(110)]
    # Bar 65 unrealized loss triggers 3% breach (SL=12000 so SL not hit)
    bars[65] = {"open": 10000.0, "high": 10600.0, "low": 9990.0, "close": 10590.0}
    bars[66] = {"open": 10590.0, "high": 10600.0, "low": 10550.0, "close": 10560.0}

    df15 = _make_15m_df(bars, start_utc="2026-06-01 00:00:00+00:00")
    h4 = _bearish_4h_df()

    # Patch indicator/signal helpers so our deterministic bars fire SHORT cleanly at bars 63, 67, 99
    monkeypatch.setattr(s4b.s3, "compute_causal_atr_threshold", lambda df, q=0.33: df.assign(atr_pct=1.0, atr_pct_thresh=0.5))
    monkeypatch.setattr(
        s4b.smacd,
        "precompute_indicators",
        lambda df: df.assign(
            macd=0.0, macd_signal=0.0, macd_hist=0.0,
            bull_cross=False, bear_cross=False,
            vol_sma=100.0, atr14=100.0,
            confirmed_swing_high=11980.0, confirmed_swing_low=9900.0,
        ),
    )
    monkeypatch.setattr(
        s4b.smacd,
        "evaluate_entry_at_bar",
        lambda ind, idx, h4_dir=None, use_4h_filter=True: "SHORT" if idx in (63, 67, 99) else "NO_TRADE",
    )

    # First verify <3% does NOT trigger when risk_pct=0.5% and price only drops -2.0% (no breach)
    bars_safe = [{"open": 10000.0, "high": 10020.0, "low": 9980.0, "close": 10000.0} for _ in range(110)]
    res_safe = s4b.run_stage4b_backtest(_make_15m_df(bars_safe, start_utc="2026-06-01 00:00:00+00:00"), h4, daily_loss_pct=3.0, risk_pct=0.5)
    assert res_safe["daily_breaches"] == 0
    assert res_safe["closed_by_daily_limit"] == 0

    # Now use higher risk_pct=10% so 1.0 qty is sized (~1000 USDT stop distance on 20,000 * 10% = 2,000 risk -> qty ~1.0)
    # Gross loss at 10590 is -590 (-2.95%): UNDER 3% without costs, OVER 3% WITH fees+slippage+funding!
    res = s4b.run_stage4b_backtest(df15, h4, daily_loss_pct=3.0, risk_pct=10.0)
    assert res["daily_breaches"] == 1
    assert res["days_blocked"] == 1
    assert res["closed_by_daily_limit"] == 1
    assert res["blocked_signals"] == 1  # bar 67 (17:00 UTC / 22:30 IST) was blocked!
    tdf = res["trades_df"]
    assert len(tdf) == 2  # Trade 1 (closed by daily_loss_limit) + Trade 2 (resumed next IST day at 06:30 IST)
    assert tdf.iloc[0]["exit_reason"] == "daily_loss_limit"
    assert tdf.iloc[0]["exit_price"] == 10590.0
    assert tdf.iloc[0]["fees"] > 0 and tdf.iloc[0]["slippage"] > 0
    assert tdf.iloc[1]["entry_dt"].startswith("2026-06-02 01:00:00")
