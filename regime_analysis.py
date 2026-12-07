"""Stage 4.2 — Zero-look-ahead market regime classification, Sharpe/Sortino, and benchmarks."""
import math
import numpy as np
import pandas as pd
import strategy


def compute_return_metrics(equity_df, total_hours=None):
    """Compute annualized Sharpe and Sortino ratios from mark-to-market hourly equity curve."""
    if equity_df is None or equity_df.empty or len(equity_df) < 2:
        return {"sharpe": None, "sortino": None, "total_hours": 0}
    eq = equity_df["equity"].astype(float)
    rets = eq.pct_change().dropna()
    if rets.empty or rets.std(ddof=1) == 0:
        return {"sharpe": 0.0, "sortino": 0.0, "total_hours": len(eq)}

    ann_factor = math.sqrt(8760.0)
    mean_r = float(rets.mean())
    std_r = float(rets.std(ddof=1))
    sharpe = (mean_r / std_r) * ann_factor if std_r > 0 else 0.0

    downside = rets[rets < 0]
    down_std = float(math.sqrt((downside ** 2).mean())) if not downside.empty else 0.0
    sortino = (mean_r / down_std) * ann_factor if down_std > 0 else (float("inf") if mean_r > 0 else 0.0)
    return {"sharpe": round(sharpe, 3), "sortino": round(sortino, 3) if sortino != float("inf") else None, "total_hours": len(eq)}


def max_consecutive_streaks(trades_df):
    if trades_df is None or trades_df.empty:
        return {"max_consec_wins": 0, "max_consec_losses": 0}
    max_w = max_l = cur_w = cur_l = 0
    for pnl in trades_df["pnl"]:
        if pnl > 0:
            cur_w += 1
            cur_l = 0
            max_w = max(max_w, cur_w)
        else:
            cur_l += 1
            cur_w = 0
            max_l = max(max_l, cur_l)
    return {"max_consec_wins": max_w, "max_consec_losses": max_l}


def classify_trade_regimes(trades_df, h1_df, h4_df):
    """Classify each trade's entry market regime using ONLY completed candles at opened_at (no look-ahead)."""
    if trades_df is None or trades_df.empty:
        return trades_df.copy()

    h1 = h1_df.copy()
    h1["ts_sec"] = h1["time"].astype(float) / 1000.0
    h1["atr14"] = strategy.atr(h1, 14)
    h1["adx14"] = strategy.adx(h1, 14)
    h1["atr_pct"] = h1["atr14"] / h1["close"]
    h1["atr_pct_med"] = h1["atr_pct"].rolling(168, min_periods=24).median()

    h4 = h4_df.copy()
    h4["ts_sec"] = h4["time"].astype(float) / 1000.0
    h4["ema50"] = strategy.ema(h4["close"], 50)
    h4["ema200"] = strategy.ema(h4["close"], 200)

    trend_regimes = []
    vol_regimes = []
    adx_regimes = []

    for _, t in trades_df.iterrows():
        open_ts = float(t["opened_at"])
        # Completed 4H bars at open_ts (bar_close = open_ts + 3600, so h4_open + 10800 <= open_ts)
        h4_vis = h4[h4["ts_sec"] + 10800.0 <= open_ts]
        h1_vis = h1[h1["ts_sec"] <= open_ts]

        if h4_vis.empty:
            trend_regimes.append("UNKNOWN")
        else:
            r4 = h4_vis.iloc[-1]
            if r4["close"] > r4["ema50"] and r4["ema50"] > r4["ema200"]:
                trend_regimes.append("UPTREND")
            elif r4["close"] < r4["ema50"] and r4["ema50"] < r4["ema200"]:
                trend_regimes.append("DOWNTREND")
            else:
                trend_regimes.append("CHOP_TRANSITION")

        if h1_vis.empty:
            vol_regimes.append("UNKNOWN")
            adx_regimes.append("UNKNOWN")
        else:
            r1 = h1_vis.iloc[-1]
            if pd.notna(r1["atr_pct"]) and pd.notna(r1["atr_pct_med"]):
                vol_regimes.append("HIGH_VOL" if r1["atr_pct"] > r1["atr_pct_med"] else "LOW_VOL")
            else:
                vol_regimes.append("UNKNOWN")
            if pd.notna(r1["adx14"]):
                adx_regimes.append("STRONG_TREND (ADX>=25)" if r1["adx14"] >= 25.0 else "WEAK_TREND (ADX<25)")
            else:
                adx_regimes.append("UNKNOWN")

    out = trades_df.copy()
    out["trend_regime"] = trend_regimes
    out["vol_regime"] = vol_regimes
    out["adx_regime"] = adx_regimes
    return out


def compute_buy_and_hold(h1_df, start_date, end_date, initial_capital=5000.0, fee_pct=0.05, slippage_pct=0.05):
    """Spot Buy-and-Hold benchmark over exact same active window."""
    df = h1_df.copy()
    df["ts_sec"] = df["time"].astype(float) / 1000.0
    start_ts = pd.Timestamp(start_date, tz="UTC").timestamp()
    end_ts = pd.Timestamp(end_date, tz="UTC").timestamp() + 86399.0
    sub = df[(df["ts_sec"] >= start_ts) & (df["ts_sec"] <= end_ts)].reset_index(drop=True)
    if sub.empty:
        return None

    cost_rate = (fee_pct + slippage_pct) / 100.0
    entry_px = float(sub["close"].iloc[0])
    qty = (initial_capital * (1.0 - cost_rate)) / entry_px
    eq_series = qty * sub["close"].astype(float)
    # Apply exit cost on final valuation
    final_eq = float(eq_series.iloc[-1]) * (1.0 - cost_rate)
    eq_df = pd.DataFrame({"dt": sub["dt"], "equity": eq_series})

    peak = eq_series.cummax()
    dd = peak - eq_series
    dd_pct = (dd / peak) * 100.0
    ret_stats = compute_return_metrics(eq_df)

    return {
        "benchmark": "Spot Buy-and-Hold",
        "initial_capital": initial_capital,
        "final_equity": round(final_eq, 2),
        "net_profit": round(final_eq - initial_capital, 2),
        "total_return_pct": round((final_eq - initial_capital) / initial_capital * 100.0, 2),
        "max_drawdown": round(float(dd.max()), 2),
        "max_drawdown_pct": round(float(dd_pct.max()), 2),
        **ret_stats,
        "equity_curve": eq_df,
    }


def compute_exposure_matched_futures_benchmark(h1_df, trades_df, start_date, end_date, initial_capital=5000.0):
    """Exposure-matched passive benchmark: scales passive underlying return by strategy's time-weighted notional exposure."""
    df = h1_df.copy()
    df["ts_sec"] = df["time"].astype(float) / 1000.0
    start_ts = pd.Timestamp(start_date, tz="UTC").timestamp()
    end_ts = pd.Timestamp(end_date, tz="UTC").timestamp() + 86399.0
    sub = df[(df["ts_sec"] >= start_ts) & (df["ts_sec"] <= end_ts)].reset_index(drop=True)
    if sub.empty or trades_df.empty:
        return None

    total_hours = len(sub)
    notional_hours = float(((trades_df["entry"] * trades_df["qty"]) * ((trades_df["closed_at"] - trades_df["opened_at"]) / 3600.0)).sum())
    avg_exposure_ratio = notional_hours / (initial_capital * total_hours) if total_hours > 0 else 0.0

    # Passive portfolio with constant exposure_ratio = avg_exposure_ratio
    rets = sub["close"].pct_change().fillna(0.0) * avg_exposure_ratio
    eq_series = initial_capital * (1.0 + rets).cumprod()
    eq_df = pd.DataFrame({"dt": sub["dt"], "equity": eq_series})
    peak = eq_series.cummax()
    dd = peak - eq_series
    dd_pct = (dd / peak) * 100.0
    ret_stats = compute_return_metrics(eq_df)
    final_eq = float(eq_series.iloc[-1])

    return {
        "benchmark": "Exposure-Matched Passive Futures",
        "avg_exposure_ratio": round(avg_exposure_ratio, 4),
        "time_in_market_pct": round(float(((trades_df["closed_at"] - trades_df["opened_at"]) / 3600.0).sum()) / total_hours * 100.0, 2),
        "initial_capital": initial_capital,
        "final_equity": round(final_eq, 2),
        "net_profit": round(final_eq - initial_capital, 2),
        "total_return_pct": round((final_eq - initial_capital) / initial_capital * 100.0, 2),
        "max_drawdown": round(float(dd.max()), 2),
        "max_drawdown_pct": round(float(dd_pct.max()), 2),
        **ret_stats,
    }
