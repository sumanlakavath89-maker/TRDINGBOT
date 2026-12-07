"""Stage 4.2 — Baseline Benchmark & Market Regime Analysis Runner."""
import datetime
import json
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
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
        }
    return out


def main():
    db.init()
    s = db.get_settings()
    run_ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_dir = os.path.join(BASE_DIR, "backtest_results", f"stage42_{run_ts}")
    os.makedirs(out_dir, exist_ok=False)

    pairs = ["B-BTC_USDT", "B-ETH_USDT"]
    accounts = ["spot", "futures"]
    full_report = {"run_id": f"stage42_{run_ts}", "results": [], "benchmarks": {}}

    fig_eq, axes_eq = plt.subplots(1, 2, figsize=(13, 5))
    fig_reg, axes_reg = plt.subplots(1, 2, figsize=(13, 5))
    cost_rows = []
    monthly_all = {}

    for idx, pair in enumerate(pairs):
        h1 = pd.read_csv(os.path.join(BASE_DIR, "data_cache", f"{pair}_1h.csv"))
        h1["dt"] = pd.to_datetime(h1["time"].astype(float) / 1000.0, unit="s", utc=True)
        h4 = market_data.resample_1h_to_4h(h1)

        warmup_end_dt = h4["dt"].iloc[209] + pd.Timedelta(hours=4)
        active_h1 = h1[h1["dt"] >= warmup_end_dt].reset_index(drop=True)
        start_d = active_h1["dt"].iloc[0].strftime("%Y-%m-%d")
        end_d = active_h1["dt"].iloc[-1].strftime("%Y-%m-%d")

        bh = ra.compute_buy_and_hold(h1, start_d, end_d, initial_capital=float(s["spot_capital"]),
                                      fee_pct=float(s["fee_pct"]), slippage_pct=float(s["slippage_pct"]))
        full_report["benchmarks"][f"{pair}_buy_and_hold"] = {k: v for k, v in bh.items() if k != "equity_curve"}

        ax_e = axes_eq[idx]
        ax_e.plot(bh["equity_curve"]["dt"], bh["equity_curve"]["equity"], label=f"Buy & Hold ({bh['total_return_pct']:+.1f}%)", linestyle="--", color="#94A3B8")

        for mtype in accounts:
            cap = float(s["spot_capital"] if mtype == "spot" else s["futures_capital"])
            res = backtester.run_backtest(
                pair=pair, market_type=mtype, start_date=start_d, end_date=end_d,
                initial_capital=cap, risk_pct=float(s["risk_pct"]),
                leverage=1.0 if mtype == "spot" else float(s["max_leverage"]),
                fee_pct=float(s["fee_pct"]), slippage_pct=float(s["slippage_pct"]),
                funding_rate_pct=float(s["funding_rate_pct"]),
                atr_stop_mult=float(s["atr_stop_mult"]), atr_trail_mult=float(s["atr_trail_mult"]),
                adx_min=float(s["adx_min"]), vol_mult=float(s["vol_mult"]),
                h1_df=h1, h4_df=h4,
            )

            tdf = ra.classify_trade_regimes(res["trades"], h1, h4)
            tdf["month"] = pd.to_datetime(tdf["closed_at"], unit="s", utc=True).dt.strftime("%Y-%m")
            tdf.to_csv(os.path.join(out_dir, f"{pair}_{mtype}_regime_trades.csv"), index=False)

            ret_stats = ra.compute_return_metrics(res["equity_curve"])
            streaks = ra.max_consecutive_streaks(tdf)

            gross_sum = float(tdf["gross_pnl"].sum()) if not tdf.empty else 0.0
            fees_sum = float(tdf["fees"].sum()) if not tdf.empty else 0.0
            slip_sum = float(tdf["slippage"].sum()) if not tdf.empty else 0.0
            fund_sum = float(tdf["funding"].sum()) if not tdf.empty else 0.0
            net_sum = float(tdf["pnl"].sum()) if not tdf.empty else 0.0

            entry = {
                "pair": pair,
                "market_type": mtype,
                "start_date": start_d,
                "end_date": end_d,
                "total_trades": res["total_trades"],
                "win_rate": round(float(res["win_rate"]), 2) if res["win_rate"] is not None else None,
                "profit_factor": round(float(res["profit_factor"]), 3) if res["profit_factor"] not in (None, float("inf")) else res["profit_factor"],
                "expectancy": round(float(res["expectancy"]), 2) if res["expectancy"] is not None else None,
                "avg_win": round(float(res["avg_win"]), 2) if res["avg_win"] is not None else None,
                "avg_loss": round(float(res["avg_loss"]), 2) if res["avg_loss"] is not None else None,
                "avg_rr": round(float(res["avg_rr"]), 2) if res["avg_rr"] is not None else None,
                "max_drawdown": round(float(res["max_drawdown"]), 2),
                "max_drawdown_pct": round(float(res["max_drawdown_pct"]), 2),
                **ret_stats,
                **streaks,
                "gross_pnl": round(gross_sum, 2),
                "fees": round(fees_sum, 2),
                "slippage": round(slip_sum, 2),
                "funding": round(fund_sum, 2),
                "net_pnl": round(net_sum, 2),
                "total_return_pct": round(float(res["total_return_pct"]), 2),
                "by_direction": _group_stats(tdf, "side"),
                "by_trend_regime": _group_stats(tdf, "trend_regime"),
                "by_vol_regime": _group_stats(tdf, "vol_regime"),
                "by_adx_regime": _group_stats(tdf, "adx_regime"),
                "by_month": _group_stats(tdf, "month"),
            }
            full_report["results"].append(entry)
            monthly_all[f"{pair}_{mtype}"] = entry["by_month"]
            cost_rows.append({"label": f"{pair}\n{mtype}", "gross": gross_sum, "costs": -(fees_sum + slip_sum + fund_sum), "net": net_sum})

            eq_df = res["equity_curve"]
            ax_e.plot(eq_df["dt"], eq_df["equity"], label=f"{mtype.upper()} ({res['total_return_pct']:+.1f}%)")

            if mtype == "futures":
                fut_bm = ra.compute_exposure_matched_futures_benchmark(h1, tdf, start_d, end_d, initial_capital=cap)
                full_report["benchmarks"][f"{pair}_futures_exposure_matched"] = fut_bm
                reg_dict = entry["by_trend_regime"]
                if reg_dict:
                    axes_reg[idx].bar(list(reg_dict.keys()), [v["expectancy"] for v in reg_dict.values()], color=["#10B981" if v["expectancy"] >= 0 else "#EF4444" for v in reg_dict.values()])
                    axes_reg[idx].axhline(0, color="#64748B", linewidth=0.8)
                    axes_reg[idx].set_title(f"{pair} Futures Expectancy by 4H Trend Regime")
                    axes_reg[idx].set_ylabel("Expectancy (USDT / trade)")

        ax_e.set_title(f"{pair} Equity vs Buy-and-Hold")
        ax_e.legend()
        ax_e.grid(alpha=0.25)

    fig_eq.tight_layout()
    fig_eq.savefig(os.path.join(out_dir, "equity_vs_buyhold.png"), dpi=140)
    plt.close(fig_eq)

    fig_reg.tight_layout()
    fig_reg.savefig(os.path.join(out_dir, "regime_expectancy.png"), dpi=140)
    plt.close(fig_reg)

    fig_cost, ax_c = plt.subplots(figsize=(9, 4.5))
    cdf = pd.DataFrame(cost_rows)
    x = range(len(cdf))
    ax_c.bar([i - 0.25 for i in x], cdf["gross"], width=0.25, label="Gross P&L", color="#38BDF8")
    ax_c.bar(x, cdf["costs"], width=0.25, label="Fees+Slip+Funding", color="#F59E0B")
    ax_c.bar([i + 0.25 for i in x], cdf["net"], width=0.25, label="Net P&L", color="#EF4444")
    ax_c.set_xticks(list(x))
    ax_c.set_xticklabels(cdf["label"])
    ax_c.axhline(0, color="#64748B", linewidth=0.8)
    ax_c.set_title("Cost Attribution: Gross P&L vs Transaction Costs vs Net P&L")
    ax_c.legend()
    fig_cost.tight_layout()
    fig_cost.savefig(os.path.join(out_dir, "cost_attribution.png"), dpi=140)
    plt.close(fig_cost)

    with open(os.path.join(out_dir, "stage42_summary.json"), "w", encoding="utf-8") as f:
        json.dump(full_report, f, indent=2, default=str)

    print(f"Stage 4.2 results saved to: {out_dir}")
    print(json.dumps(full_report, indent=2, default=str))


if __name__ == "__main__":
    main()
