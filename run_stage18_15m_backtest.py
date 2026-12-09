"""Stage 18 — 365-Day 15-Minute Support/Resistance Breakout Backtest & Robustness Runner."""
import datetime
import json
import os
import pandas as pd

import db
import market_data
import backtester_15m as bt15
import regime_analysis as ra

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STAGE5_SUMMARY = os.path.join(BASE_DIR, "backtest_results", "stage5_20261208_040935", "stage5_summary.json")


def main():
    db.init()
    s = db.get_settings()
    run_ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_dir = os.path.join(BASE_DIR, "backtest_results", f"stage18_{run_ts}")
    os.makedirs(out_dir, exist_ok=False)

    s5 = json.load(open(STAGE5_SUMMARY))
    s5_map = {(r["pair"], r["market_type"]): r for r in s5["full_runs"]}

    report = {"run_id": f"stage18_{run_ts}", "data_quality": {}, "results": [], "splits": [], "walk_forward": [], "stress_tests": []}

    for pair in ("B-BTC_USDT", "B-ETH_USDT"):
        m15 = pd.read_csv(os.path.join(BASE_DIR, "data_cache", f"{pair}_15m.csv"))
        m15["dt"] = pd.to_datetime(m15["time"].astype(float) / 1000.0, unit="s", utc=True)
        report["data_quality"][pair] = market_data.validate_candle_series(m15, "15m")

        h1 = pd.read_csv(os.path.join(BASE_DIR, "data_cache", f"{pair}_1h.csv"))
        h1["dt"] = pd.to_datetime(h1["time"].astype(float) / 1000.0, unit="s", utc=True)
        h4 = market_data.resample_1h_to_4h(h1)

        active_s = (m15["dt"].iloc[30]).strftime("%Y-%m-%d")
        active_e = (m15["dt"].iloc[-1]).strftime("%Y-%m-%d")
        n = len(m15)
        d50 = m15["dt"].iloc[int(n * 0.50)]
        d75 = m15["dt"].iloc[int(n * 0.75)]
        train_e = d50.strftime("%Y-%m-%d")
        val_s = (d50 + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        val_e = d75.strftime("%Y-%m-%d")
        oos_s = (d75 + pd.Timedelta(days=1)).strftime("%Y-%m-%d")

        for mtype in ("spot", "futures"):
            cap = float(s["spot_capital"] if mtype == "spot" else s["futures_capital"])
            kw = dict(
                initial_capital=cap, risk_pct=0.5, daily_loss_pct=5.0,
                leverage=1.0 if mtype == "spot" else float(s["max_leverage"]),
                fee_pct=0.05, slippage_pct=float(s["slippage_pct"]),
                funding_rate_pct=float(s["funding_rate_pct"]), vol_mult=1.5,
            )
            res = bt15.run_15m_backtest(pair, mtype, m15, active_s, active_e, **kw)
            tdf = res["trades"]
            if not tdf.empty:
                tdf = ra.classify_trade_regimes(tdf, h1, h4)
                tdf["month"] = pd.to_datetime(tdf["closed_at"], unit="s", utc=True).dt.strftime("%Y-%m")
                tdf.to_csv(os.path.join(out_dir, f"{pair}_{mtype}_15m_trades.csv"), index=False)
                monthly = tdf.groupby("month")["pnl"].agg(["count", "sum"]).reset_index()
                monthly.to_csv(os.path.join(out_dir, f"{pair}_{mtype}_15m_monthly.csv"), index=False)

                long_df = tdf[tdf["side"] == "LONG"]
                short_df = tdf[tdf["side"] == "SHORT"]
                hold_hrs = (tdf["closed_at"] - tdf["opened_at"]) / 3600.0
                wins = tdf[tdf["gross_pnl"] > 0]
                losses = tdf[tdf["gross_pnl"] <= 0]
                reg_summary = {
                    str(k): {"trades": int(len(g)), "net_pnl": round(float(g["pnl"].sum()), 2)}
                    for k, g in tdf.groupby("trend_regime")
                }
            else:
                long_df = short_df = tdf
                hold_hrs = pd.Series(dtype=float)
                wins = losses = tdf
                reg_summary = {}

            s5_ref = s5_map.get((pair, mtype), {})
            days_span = max(1.0, (m15["dt"].iloc[-1] - m15["dt"].iloc[30]).total_seconds() / 86400.0)
            report["results"].append({
                "pair": pair, "market_type": mtype,
                "start": active_s, "end": active_e,
                "total_trades": res["total_trades"],
                "trades_per_day": round(res["total_trades"] / days_span, 3),
                "long_trades": int(len(long_df)), "short_trades": int(len(short_df)),
                "long_net_pnl": round(float(long_df["pnl"].sum()), 2) if not long_df.empty else 0.0,
                "short_net_pnl": round(float(short_df["pnl"].sum()), 2) if not short_df.empty else 0.0,
                "win_rate": round(res["win_rate"], 2) if res["win_rate"] is not None else None,
                "gross_pnl": round(float(tdf["gross_pnl"].sum()), 2) if not tdf.empty else 0.0,
                "net_pnl": round(res["net_profit"], 2),
                "return_pct": round(res["total_return_pct"], 2),
                "profit_factor": round(res["profit_factor"], 3) if res["profit_factor"] not in (None, float("inf")) else res["profit_factor"],
                "expectancy": round(res["expectancy"], 2) if res["expectancy"] is not None else None,
                "max_dd_pct": round(res["max_drawdown_pct"], 2),
                "avg_hold_hrs": round(float(hold_hrs.mean()), 2) if not hold_hrs.empty else None,
                "avg_qty": round(float(tdf["qty"].mean()), 6) if not tdf.empty else None,
                "avg_notional": round(float(tdf["notional"].mean()), 2) if not tdf.empty else None,
                "avg_gross_win": round(float(wins["gross_pnl"].mean()), 2) if not wins.empty else None,
                "avg_gross_loss": round(float(losses["gross_pnl"].mean()), 2) if not losses.empty else None,
                "fees": round(float(tdf["fees"].sum()), 2) if not tdf.empty else 0.0,
                "slippage": round(float(tdf["slippage"].sum()), 2) if not tdf.empty else 0.0,
                "funding": round(float(tdf["funding"].sum()), 2) if not tdf.empty else 0.0,
                "daily_forced_closes": res["daily_forced_closes"],
                "daily_loss_breaches": res["daily_loss_breaches"],
                "session_rejected_signals": res["session_rejected_signals"],
                "by_regime": reg_summary,
                "stage5_baseline_net_pnl": s5_ref.get("net_pnl"),
                "stage5_baseline_trades": s5_ref.get("total_trades"),
            })

            # Splits (Train 50% / Val 25% / OOS 25%)
            for lbl, sd, ed in [("TRAIN (50%)", active_s, train_e), ("VAL (25%)", val_s, val_e), ("OOS (25%)", oos_s, active_e)]:
                sr = bt15.run_15m_backtest(pair, mtype, m15, sd, ed, **kw)
                report["splits"].append({
                    "pair": pair, "market_type": mtype, "window": lbl,
                    "trades": sr["total_trades"], "net_pnl": round(sr["net_profit"], 2),
                    "return_pct": round(sr["total_return_pct"], 2), "max_dd_pct": round(sr["max_drawdown_pct"], 2),
                })

            # Stress tests (1.5x, 2.0x costs; 2x, 3x funding for futures)
            stress_cases = [("1.5x_cost", 1.5, 0.01), ("2.0x_cost", 2.0, 0.01)]
            if mtype == "futures":
                stress_cases.extend([("2x_funding", 1.0, 0.02), ("3x_funding", 1.0, 0.03)])
            for slbl, mult, frate in stress_cases:
                skw = {**kw, "fee_pct": 0.05 * mult, "slippage_pct": float(s["slippage_pct"]) * mult, "funding_rate_pct": frate}
                sr = bt15.run_15m_backtest(pair, mtype, m15, active_s, active_e, **skw)
                report["stress_tests"].append({
                    "pair": pair, "market_type": mtype, "scenario": slbl,
                    "trades": sr["total_trades"], "net_pnl": round(sr["net_profit"], 2),
                    "return_pct": round(sr["total_return_pct"], 2), "max_dd_pct": round(sr["max_drawdown_pct"], 2),
                })

    with open(os.path.join(out_dir, "stage18_summary.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, default=str)

    print(f"Stage 18 saved to: {out_dir}")
    print("RESULTS:", json.dumps(report["results"], indent=2))
    print("SPLITS:", json.dumps(report["splits"], indent=2))
    print("STRESS:", json.dumps(report["stress_tests"], indent=2))


if __name__ == "__main__":
    main()
