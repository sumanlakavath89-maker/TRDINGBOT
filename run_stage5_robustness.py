"""Stage 5 — Strategy Robustness Analysis on the audited 365-day CoinDCX dataset.
Preserves entry signals, SL/TP/+1.8R BE/5% daily loss rules, and all prior artifacts.
"""
import datetime
import json
import os
import pandas as pd

import db
import market_data
import backtester
import regime_analysis as ra

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _group_stats(df, col):
    if df.empty or col not in df.columns:
        return {}
    out = {}
    for k, g in df.groupby(col):
        wins = g[g["pnl"] > 0]
        losses = g[g["pnl"] <= 0]
        gp = float(wins["pnl"].sum())
        gl = abs(float(losses["pnl"].sum()))
        pf = (gp / gl) if gl > 0 else (float("inf") if gp > 0 else 0.0)
        hold_hrs = (g["closed_at"] - g["opened_at"]) / 3600.0
        out[str(k)] = {
            "trades": int(len(g)),
            "win_rate": round(float((g["pnl"] > 0).mean() * 100.0), 2),
            "gross_pnl": round(float(g["gross_pnl"].sum()), 2),
            "fees": round(float(g["fees"].sum()), 2),
            "slippage": round(float(g["slippage"].sum()), 2),
            "funding": round(float(g["funding"].sum()), 2),
            "net_pnl": round(float(g["pnl"].sum()), 2),
            "expectancy": round(float(g["pnl"].mean()), 2),
            "profit_factor": round(pf, 3) if pf != float("inf") else "inf",
            "avg_hold_hrs": round(float(hold_hrs.mean()), 2),
        }
    return out


def main():
    db.init()
    s = db.get_settings()
    run_ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_dir = os.path.join(BASE_DIR, "backtest_results", f"stage5_{run_ts}")
    os.makedirs(out_dir, exist_ok=False)

    pairs = ["B-BTC_USDT", "B-ETH_USDT"]
    accounts = ["spot", "futures"]
    report = {"run_id": f"stage5_{run_ts}", "full_runs": [], "splits": [], "walk_forward": [], "cost_sensitivity": [], "benchmarks": {}}

    for pair in pairs:
        h1 = pd.read_csv(os.path.join(BASE_DIR, "data_cache", f"{pair}_1h.csv"))
        h1["dt"] = pd.to_datetime(h1["time"].astype(float) / 1000.0, unit="s", utc=True)
        h4 = market_data.resample_1h_to_4h(h1)

        warmup_end_dt = h4["dt"].iloc[209] + pd.Timedelta(hours=4)
        active_h1 = h1[h1["dt"] >= warmup_end_dt].reset_index(drop=True)
        n = len(active_h1)
        is_end_idx = int(n * 0.50)
        val_end_idx = int(n * 0.75)

        start_d = active_h1["dt"].iloc[0].strftime("%Y-%m-%d")
        is_end = active_h1["dt"].iloc[is_end_idx].strftime("%Y-%m-%d")
        val_start = (active_h1["dt"].iloc[is_end_idx] + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        val_end = active_h1["dt"].iloc[val_end_idx].strftime("%Y-%m-%d")
        oos_start = (active_h1["dt"].iloc[val_end_idx] + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        end_d = active_h1["dt"].iloc[-1].strftime("%Y-%m-%d")

        bh = ra.compute_buy_and_hold(h1, start_d, end_d, initial_capital=float(s["spot_capital"]),
                                      fee_pct=float(s["fee_pct"]), slippage_pct=float(s["slippage_pct"]))
        report["benchmarks"][f"{pair}_buy_and_hold"] = {k: v for k, v in bh.items() if k != "equity_curve"}

        # Rolling 30-day WF windows
        wf_windows = []
        cur_dt = pd.Timestamp(start_d, tz="UTC")
        end_ts = pd.Timestamp(end_d, tz="UTC")
        idx_w = 1
        while cur_dt < end_ts:
            nxt_dt = min(cur_dt + pd.Timedelta(days=29), end_ts)
            wf_windows.append((f"WF_{idx_w}", cur_dt.strftime("%Y-%m-%d"), nxt_dt.strftime("%Y-%m-%d")))
            cur_dt = nxt_dt + pd.Timedelta(days=1)
            idx_w += 1

        split_windows = [("IS (50%)", start_d, is_end), ("VAL (25%)", val_start, val_end), ("OOS (25%)", oos_start, end_d)]

        for mtype in accounts:
            cap = float(s["spot_capital"] if mtype == "spot" else s["futures_capital"])
            kw = dict(
                initial_capital=cap, risk_pct=0.5, daily_loss_pct=5.0,
                leverage=1.0 if mtype == "spot" else float(s["max_leverage"]),
                fee_pct=float(s["fee_pct"]), slippage_pct=float(s["slippage_pct"]),
                funding_rate_pct=float(s["funding_rate_pct"]),
                adx_min=float(s["adx_min"]), vol_mult=float(s["vol_mult"]),
            )
            res = backtester.run_backtest(pair, mtype, start_d, end_d, h1_df=h1, h4_df=h4, **kw)
            tdf = ra.classify_trade_regimes(res["trades"], h1, h4)
            closed_dt = pd.to_datetime(tdf["closed_at"], unit="s", utc=True)
            tdf["month"] = closed_dt.dt.strftime("%Y-%m")
            tdf["quarter"] = closed_dt.dt.to_period("Q").astype(str)
            tdf.to_csv(os.path.join(out_dir, f"{pair}_{mtype}_trades.csv"), index=False)

            ret_stats = ra.compute_return_metrics(res["equity_curve"])
            streaks = ra.max_consecutive_streaks(tdf)
            hold_hrs = (tdf["closed_at"] - tdf["opened_at"]) / 3600.0 if not tdf.empty else pd.Series(dtype=float)

            report["full_runs"].append({
                "pair": pair, "market_type": mtype, "start_date": start_d, "end_date": end_d,
                "total_trades": res["total_trades"],
                "win_rate": round(res["win_rate"], 2) if res["win_rate"] is not None else None,
                "gross_pnl": round(res["gross_pnl"], 2),
                "net_pnl": round(res["net_profit"], 2),
                "total_return_pct": round(res["total_return_pct"], 2),
                "profit_factor": round(res["profit_factor"], 3) if res["profit_factor"] not in (None, float("inf")) else res["profit_factor"],
                "expectancy": round(res["expectancy"], 2) if res["expectancy"] is not None else None,
                "max_drawdown": round(res["max_drawdown"], 2),
                "max_drawdown_pct": round(res["max_drawdown_pct"], 2),
                **ret_stats, **streaks,
                "avg_hold_hrs": round(float(hold_hrs.mean()), 2) if not hold_hrs.empty else None,
                "total_fees": round(res["total_fees"], 2),
                "total_slippage": round(res["total_slippage"], 2),
                "total_funding": round(res["total_funding"], 2),
                "by_direction": _group_stats(tdf, "side"),
                "by_exit_reason": _group_stats(tdf, "reason"),
                "by_month": _group_stats(tdf, "month"),
                "by_quarter": _group_stats(tdf, "quarter"),
                "by_trend_regime": _group_stats(tdf, "trend_regime"),
                "by_vol_regime": _group_stats(tdf, "vol_regime"),
                "by_adx_regime": _group_stats(tdf, "adx_regime"),
            })

            if mtype == "futures":
                report["benchmarks"][f"{pair}_futures_exposure_matched"] = ra.compute_exposure_matched_futures_benchmark(
                    h1, tdf, start_d, end_d, initial_capital=cap
                )

            # Splits
            for sp in backtester.run_walk_forward(pair, mtype, h1, h4, split_windows, **kw):
                report["splits"].append({
                    "pair": pair, "market_type": mtype, "window": sp["window"],
                    "start_date": sp["start_date"], "end_date": sp["end_date"],
                    "trades": sp.get("total_trades"), "net_pnl": round(sp.get("net_profit", 0.0), 2),
                    "return_pct": round(sp.get("total_return_pct", 0.0), 2),
                    "win_rate": round(sp["win_rate"], 2) if sp.get("win_rate") is not None else None,
                    "profit_factor": round(sp["profit_factor"], 3) if sp.get("profit_factor") not in (None, float("inf")) else sp.get("profit_factor"),
                    "max_dd_pct": round(sp.get("max_drawdown_pct", 0.0), 2),
                })

            # Walk-forward
            wf_res = backtester.run_walk_forward(pair, mtype, h1, h4, wf_windows, **kw)
            pos_w = sum(1 for x in wf_res if x.get("net_profit", 0.0) > 0)
            sum_w = sum(x.get("net_profit", 0.0) for x in wf_res)
            report["walk_forward"].append({
                "pair": pair, "market_type": mtype, "total_windows": len(wf_res),
                "positive_windows": pos_w, "sum_net_pnl": round(sum_w, 2),
                "windows": [
                    {"window": x["window"], "start": x["start_date"], "end": x["end_date"],
                     "trades": x.get("total_trades"), "net_pnl": round(x.get("net_profit", 0.0), 2)}
                    for x in wf_res
                ],
            })

            # Cost sensitivity
            for mult in (1.0, 1.5, 2.0):
                ckw = {**kw, "fee_pct": float(s["fee_pct"]) * mult, "slippage_pct": float(s["slippage_pct"]) * mult}
                cres = backtester.run_backtest(pair, mtype, start_d, end_d, h1_df=h1, h4_df=h4, **ckw)
                report["cost_sensitivity"].append({
                    "pair": pair, "market_type": mtype, "cost_mult": mult,
                    "trades": cres["total_trades"], "net_pnl": round(cres["net_profit"], 2),
                    "return_pct": round(cres["total_return_pct"], 2),
                    "profit_factor": round(cres["profit_factor"], 3) if cres["profit_factor"] not in (None, float("inf")) else cres["profit_factor"],
                    "max_dd_pct": round(cres["max_drawdown_pct"], 2),
                })

    with open(os.path.join(out_dir, "stage5_summary.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, default=str)

    print(f"Stage 5 saved to: {out_dir}")
    print("FULL:", json.dumps([{k: v for k, v in r.items() if k not in ("by_month",)} for r in report["full_runs"]], indent=2, default=str))
    print("SPLITS:", json.dumps(report["splits"], indent=2))
    print("WF_SUMMARY:", json.dumps([{k: v for k, v in w.items() if k != "windows"} for w in report["walk_forward"]], indent=2))
    print("COST_SENSITIVITY:", json.dumps(report["cost_sensitivity"], indent=2))
    print("BENCHMARKS:", json.dumps(report["benchmarks"], indent=2))


if __name__ == "__main__":
    main()
