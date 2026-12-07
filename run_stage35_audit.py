"""Stage 3.5 — Baseline Integrity and Robustness Audit.
1. Audits saved baseline_20261207_141045/ trades independently (without modifying them).
2. Runs corrected, zero-look-ahead backtest on genuine CoinDCX candles.
3. Tests cost sensitivity (1.0x, 1.5x, 2.0x fees & slippage).
4. Breaks down performance by pair, account, direction, and day.
5. Saves all audit artifacts to backtest_results/audit_<timestamp>/.
"""
import datetime
import json
import os
import pandas as pd

import db
import backtester
import market_data


def audit_saved_baseline(baseline_dir):
    audit = {}
    for fname in sorted(os.listdir(baseline_dir)):
        if not fname.endswith("_trades.csv"):
            continue
        fpath = os.path.join(baseline_dir, fname)
        try:
            df = pd.read_csv(fpath)
        except pd.errors.EmptyDataError:
            audit[fname] = {"trades": 0}
            continue
        if df.empty:
            audit[fname] = {"trades": 0}
            continue

        # Independent P&L check
        d = df["side"].map({"LONG": 1, "SHORT": -1})
        calc_gross = (df["exit"] - df["entry"]) * df["qty"] * d
        calc_net = calc_gross - df["fees"] - df["slippage"] - df["funding"]
        max_gross_err = float((df["gross_pnl"] - calc_gross).abs().max())
        max_net_err = float((df["pnl"] - calc_net).abs().max())

        # Holding periods & same-bar re-entries
        hold_hrs = (df["closed_at"] - df["opened_at"]) / 3600.0
        same_bar_reentries = int((df["opened_at"].iloc[1:].values == df["closed_at"].iloc[:-1].values).sum())
        overlaps = int((df["opened_at"].iloc[1:].values < df["closed_at"].iloc[:-1].values).sum())

        first_open = pd.to_datetime(df["opened_at"].min(), unit="s", utc=True)
        last_close = pd.to_datetime(df["closed_at"].max(), unit="s", utc=True)

        audit[fname] = {
            "trades": len(df),
            "first_opened_utc": str(first_open),
            "last_closed_utc": str(last_close),
            "active_span_days": round((last_close - first_open).total_seconds() / 86400.0, 2),
            "max_gross_err": max_gross_err,
            "max_net_err": max_net_err,
            "avg_hold_hrs": round(float(hold_hrs.mean()), 2),
            "min_hold_hrs": round(float(hold_hrs.min()), 2),
            "max_hold_hrs": round(float(hold_hrs.max()), 2),
            "same_bar_reentries": same_bar_reentries,
            "overlapping_positions": overlaps,
        }
    return audit


def main():
    db.init()
    s = db.get_settings()
    base_root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backtest_results")
    baseline_dir = os.path.join(base_root, "baseline_20261207_141045")

    run_ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")
    audit_dir = os.path.join(base_root, f"audit_{run_ts}")
    os.makedirs(audit_dir, exist_ok=False)

    # 1. Audit original saved baseline CSVs
    saved_audit = audit_saved_baseline(baseline_dir)

    # 2. Run corrected backtests across 1.0x, 1.5x, 2.0x fee & slippage multipliers
    pairs = ["B-BTC_USDT", "B-ETH_USDT"]
    account_types = ["spot", "futures"]
    cost_multipliers = [1.0, 1.5, 2.0]

    corrected_results = []
    daily_breakdowns = {}
    direction_breakdowns = {}

    for pair in pairs:
        h1_all = market_data.candles(pair, "1h", limit=1000)
        h4_all = market_data.candles(pair, "4h", limit=1000)
        start_date = h1_all["dt"].iloc[0].strftime("%Y-%m-%d")
        end_date = h1_all["dt"].iloc[-1].strftime("%Y-%m-%d")

        # Reuse the already-fetched genuine CoinDCX candles for cost-sensitivity runs
        orig_candles = market_data.candles
        market_data.candles = lambda p, iv, limit=300, _h1=h1_all, _h4=h4_all: (_h1.copy() if iv == "1h" else _h4.copy())
        try:
            for mtype in account_types:
                cap = float(s["spot_capital"] if mtype == "spot" else s["futures_capital"])
                for mult in cost_multipliers:
                    res = backtester.run_backtest(
                        pair=pair,
                        market_type=mtype,
                        start_date=start_date,
                        end_date=end_date,
                        initial_capital=cap,
                        risk_pct=float(s["risk_pct"]),
                        leverage=1.0 if mtype == "spot" else float(s["max_leverage"]),
                        fee_pct=float(s["fee_pct"]) * mult,
                        slippage_pct=float(s["slippage_pct"]) * mult,
                        funding_rate_pct=float(s["funding_rate_pct"]),
                        atr_stop_mult=float(s["atr_stop_mult"]),
                        atr_trail_mult=float(s["atr_trail_mult"]),
                        adx_min=float(s["adx_min"]),
                        vol_mult=float(s["vol_mult"]),
                    )
                    row = {
                        "pair": pair,
                        "market_type": mtype,
                        "cost_mult": mult,
                        "fee_pct": float(s["fee_pct"]) * mult,
                        "slippage_pct": float(s["slippage_pct"]) * mult,
                        "h1_candles": res.get("h1_count"),
                        "h4_candles": res.get("h4_count"),
                        "h4_time_ms_valid": bool(h4_all["time"].iloc[0] > 1e12),
                        "total_trades": res.get("total_trades"),
                        "net_profit": res.get("net_profit"),
                        "total_return_pct": res.get("total_return_pct"),
                        "win_rate": res.get("win_rate"),
                        "profit_factor": res.get("profit_factor"),
                        "expectancy": res.get("expectancy"),
                        "max_drawdown": res.get("max_drawdown"),
                        "max_drawdown_pct": res.get("max_drawdown_pct"),
                        "avg_win": res.get("avg_win"),
                        "avg_loss": res.get("avg_loss"),
                        "avg_rr": res.get("avg_rr"),
                    }
                    corrected_results.append(row)

                    if mult == 1.0 and res.get("ok"):
                        tdf = res["trades"]
                        tdf.to_csv(os.path.join(audit_dir, f"{pair}_{mtype}_corrected_trades.csv"), index=False)
                        res["equity_curve"].to_csv(os.path.join(audit_dir, f"{pair}_{mtype}_corrected_equity.csv"), index=False)
                        key = f"{pair}_{mtype}"
                        if not tdf.empty:
                            tdf_copy = tdf.copy()
                            tdf_copy["day"] = pd.to_datetime(tdf_copy["closed_at"], unit="s", utc=True).dt.strftime("%Y-%m-%d")
                            daily_breakdowns[key] = tdf_copy.groupby("day")["pnl"].agg(["count", "sum"]).to_dict("index")
                            direction_breakdowns[key] = tdf_copy.groupby("side")["pnl"].agg(["count", "sum"]).to_dict("index")
                        else:
                            daily_breakdowns[key] = {}
                            direction_breakdowns[key] = {}
        finally:
            market_data.candles = orig_candles

    report = {
        "audit_run_id": f"audit_{run_ts}",
        "saved_baseline_audit": saved_audit,
        "corrected_results": corrected_results,
        "daily_breakdowns": daily_breakdowns,
        "direction_breakdowns": direction_breakdowns,
    }
    with open(os.path.join(audit_dir, "audit_summary.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, default=str)

    print(f"Audit saved to: {audit_dir}")
    print("SAVED_AUDIT:", json.dumps(saved_audit, indent=2))
    print("CORRECTED_RESULTS:", json.dumps(corrected_results, indent=2, default=str))
    print("DAILY:", json.dumps(daily_breakdowns, indent=2, default=str))
    print("DIRECTION:", json.dumps(direction_breakdowns, indent=2, default=str))


if __name__ == "__main__":
    main()
