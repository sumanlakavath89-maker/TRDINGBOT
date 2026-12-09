"""Stage 17 — Read-Only ETH Futures (B-ETH_USDT) Multi-Regime & Out-of-Sample Validation."""
import datetime
import json
import os
import pandas as pd

import db
import strategy
import market_data
import backtester
import regime_analysis as ra

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STAGE5_SUMMARY = os.path.join(BASE_DIR, "backtest_results", "stage5_20261208_040935", "stage5_summary.json")
STAGE15_REPORT = os.path.join(BASE_DIR, "backtest_results", "stage15_20261208_111804", "stage15_cost_report.json")


def _metrics_for_subset(df, cap=5000.0):
    if df is None or df.empty:
        return {"trades": 0}
    wins = df[df["pnl"] > 0]
    losses = df[df["pnl"] <= 0]
    gp = float(wins["pnl"].sum())
    gl = abs(float(losses["pnl"].sum()))
    pf = (gp / gl) if gl > 0 else (float("inf") if gp > 0 else 0.0)
    hold = (df["closed_at"] - df["opened_at"]) / 3600.0
    streaks = ra.max_consecutive_streaks(df)

    # Subset trade-level equity DD
    eq = cap
    peak = cap
    max_dd = 0.0
    max_dd_pct = 0.0
    for pnl in df.sort_values("closed_at")["pnl"]:
        eq += float(pnl)
        if eq > peak:
            peak = eq
        dd = peak - eq
        if dd > max_dd:
            max_dd = dd
            max_dd_pct = (dd / peak * 100.0) if peak > 0 else 0.0

    return {
        "trades": int(len(df)),
        "win_rate": round(float((df["pnl"] > 0).mean() * 100.0), 2),
        "gross_pnl": round(float(df["gross_pnl"].sum()), 2),
        "net_pnl": round(float(df["pnl"].sum()), 2),
        "expectancy": round(float(df["pnl"].mean()), 2),
        "profit_factor": round(pf, 3) if pf != float("inf") else "inf",
        "max_dd_usd": round(max_dd, 2),
        "max_dd_pct": round(max_dd_pct, 2),
        "max_consec_wins": streaks["max_consec_wins"],
        "max_consec_losses": streaks["max_consec_losses"],
        "avg_hold_hrs": round(float(hold.mean()), 2),
        "fees": round(float(df["fees"].sum()), 2),
        "slippage": round(float(df["slippage"].sum()), 2),
        "funding": round(float(df["funding"].sum()), 2),
    }


def main():
    db.init()
    s = db.get_settings()
    run_ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_dir = os.path.join(BASE_DIR, "backtest_results", f"stage17_{run_ts}")
    os.makedirs(out_dir, exist_ok=False)

    h1 = pd.read_csv(os.path.join(BASE_DIR, "data_cache", "B-ETH_USDT_1h.csv"))
    h1["dt"] = pd.to_datetime(h1["time"].astype(float) / 1000.0, unit="s", utc=True)
    h4 = market_data.resample_1h_to_4h(h1)
    val_1h = market_data.validate_candle_series(h1, "1h")

    warmup_end = h4["dt"].iloc[209] + pd.Timedelta(hours=4)
    active = h1[h1["dt"] >= warmup_end].reset_index(drop=True)
    n = len(active)
    idx_50 = int(n * 0.50)
    idx_75 = int(n * 0.75)

    start_d = active["dt"].iloc[0].strftime("%Y-%m-%d")
    train_e = active["dt"].iloc[idx_50].strftime("%Y-%m-%d")
    val_s = (active["dt"].iloc[idx_50] + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    val_e = active["dt"].iloc[idx_75].strftime("%Y-%m-%d")
    test_s = (active["dt"].iloc[idx_75] + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    end_d = active["dt"].iloc[-1].strftime("%Y-%m-%d")

    cap = float(s["futures_capital"])
    base_kw = dict(
        initial_capital=cap, risk_pct=0.5, daily_loss_pct=5.0,
        leverage=float(s["max_leverage"]),
        fee_pct=0.05, slippage_pct=float(s["slippage_pct"]),
        funding_rate_pct=float(s["funding_rate_pct"]),
        adx_min=float(s["adx_min"]), vol_mult=float(s["vol_mult"]),
    )

    full_res = backtester.run_backtest("B-ETH_USDT", "futures", start_d, end_d, h1_df=h1, h4_df=h4, **base_kw)
    tdf = ra.classify_trade_regimes(full_res["trades"], h1, h4)
    regime_map = {"UPTREND": "BULL", "DOWNTREND": "BEAR", "CHOP_TRANSITION": "SIDEWAYS"}
    tdf["market_regime"] = tdf["trend_regime"].map(regime_map).fillna("UNKNOWN")
    tdf.to_csv(os.path.join(out_dir, "eth_futures_trades.csv"), index=False)

    # 1. Directional performance
    directional = {
        "ALL": _metrics_for_subset(tdf, cap),
        "LONG": _metrics_for_subset(tdf[tdf["side"] == "LONG"], cap),
        "SHORT": _metrics_for_subset(tdf[tdf["side"] == "SHORT"], cap),
    }

    # 2. Regime validation (Bull / Bear / Sideways, plus LONG/SHORT inside each)
    regime_stats = {}
    for reg in ("BULL", "BEAR", "SIDEWAYS"):
        sub = tdf[tdf["market_regime"] == reg]
        regime_stats[reg] = {
            "ALL": _metrics_for_subset(sub, cap),
            "LONG": _metrics_for_subset(sub[sub["side"] == "LONG"], cap),
            "SHORT": _metrics_for_subset(sub[sub["side"] == "SHORT"], cap),
        }

    # 3. Train / Validation / Untouched Test + Rolling 30-day Walk-Forward
    splits = []
    for lbl, sd, ed in [("TRAIN (50%)", start_d, train_e), ("VALIDATION (25%)", val_s, val_e), ("TEST_OOS (25%)", test_s, end_d)]:
        r = backtester.run_backtest("B-ETH_USDT", "futures", sd, ed, h1_df=h1, h4_df=h4, **base_kw)
        splits.append({
            "period": lbl, "start": sd, "end": ed, "trades": r["total_trades"],
            "win_rate": round(r["win_rate"], 2) if r["win_rate"] is not None else None,
            "net_pnl": round(r["net_profit"], 2), "return_pct": round(r["total_return_pct"], 2),
            "profit_factor": round(r["profit_factor"], 3) if r["profit_factor"] not in (None, float("inf")) else r["profit_factor"],
            "expectancy": round(r["expectancy"], 2) if r["expectancy"] is not None else None,
            "max_dd_pct": round(r["max_drawdown_pct"], 2),
        })

    wf_windows = []
    cur_dt = pd.Timestamp(start_d, tz="UTC")
    end_ts = pd.Timestamp(end_d, tz="UTC")
    idx_w = 1
    while cur_dt < end_ts:
        nxt_dt = min(cur_dt + pd.Timedelta(days=29), end_ts)
        wf_windows.append((f"WF_{idx_w}", cur_dt.strftime("%Y-%m-%d"), nxt_dt.strftime("%Y-%m-%d")))
        cur_dt = nxt_dt + pd.Timedelta(days=1)
        idx_w += 1
    wf_res = backtester.run_walk_forward("B-ETH_USDT", "futures", h1, h4, wf_windows, **base_kw)
    wf_summary = {
        "total_windows": len(wf_res),
        "positive_windows": sum(1 for x in wf_res if x.get("net_profit", 0.0) > 0),
        "sum_net_pnl": round(sum(x.get("net_profit", 0.0) for x in wf_res), 2),
        "windows": [
            {"window": x["window"], "start": x["start_date"], "end": x["end_date"],
             "trades": x.get("total_trades"), "net_pnl": round(x.get("net_profit", 0.0), 2)}
            for x in wf_res
        ],
    }

    # 4. Cost & Funding stress tests (hypothetical scenarios clearly labeled)
    stress_tests = []
    for label, f_mult, f_rate in [
        ("Stage 5 Baseline (0.05% fee/slip, +0.01%/8h fund)", 1.0, 0.01),
        ("1.5x Tx Costs (0.075% fee/slip, +0.01%/8h fund)", 1.5, 0.01),
        ("2.0x Tx Costs (0.10% fee/slip, +0.01%/8h fund)", 2.0, 0.01),
        ("Hypothetical 2x Adverse Funding (0.05% fee/slip, +0.02%/8h)", 1.0, 0.02),
        ("Hypothetical 3x Adverse Funding (0.05% fee/slip, +0.03%/8h)", 1.0, 0.03),
    ]:
        skw = {**base_kw, "fee_pct": 0.05 * f_mult, "slippage_pct": float(s["slippage_pct"]) * f_mult, "funding_rate_pct": f_rate}
        sr = backtester.run_backtest("B-ETH_USDT", "futures", start_d, end_d, h1_df=h1, h4_df=h4, **skw)
        stress_tests.append({
            "scenario": label,
            "trades": sr["total_trades"],
            "net_pnl": round(sr["net_profit"], 2),
            "return_pct": round(sr["total_return_pct"], 2),
            "profit_factor": round(sr["profit_factor"], 3) if sr["profit_factor"] not in (None, float("inf")) else sr["profit_factor"],
            "max_dd_pct": round(sr["max_drawdown_pct"], 2),
            "fees": round(sr["total_fees"], 2),
            "slippage": round(sr["total_slippage"], 2),
            "funding": round(sr["total_funding"], 2),
        })

    # Reference Stage 15 actual exchange-reported ETH Futures (INR-M)
    s15 = json.load(open(STAGE15_REPORT))
    actual_eth_exchange = s15["fiscal_years"]["FY 2025-26 (1-Apr-2025 to 31-Mar-2026)"]["futures_by_asset"].get("B-ETH_USDT")

    report = {
        "run_id": f"stage17_{run_ts}",
        "data_coverage": val_1h,
        "active_window": f"{start_d} -> {end_d}",
        "regime_methodology": "4H completed candles only (h4_open + 14400 <= opened_at): BULL=(close>EMA50>EMA200), BEAR=(close<EMA50<EMA200), SIDEWAYS=otherwise.",
        "directional": directional,
        "regimes": regime_stats,
        "splits": splits,
        "walk_forward": wf_summary,
        "stress_tests_hypothetical": stress_tests,
        "actual_exchange_eth_futures_inr_separate": actual_eth_exchange,
    }
    with open(os.path.join(out_dir, "stage17_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print(f"Stage 17 saved to: {out_dir}")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
