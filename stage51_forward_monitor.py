"""Stage 51 — Forward Paper Trading Performance Monitoring (Built on Stage 49/50, Read-Only Strategy)."""
import json
import os
import shutil
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

REPO = os.path.dirname(os.path.abspath(__file__))
S46_DIR = os.path.join(REPO, "backtest_results", "stage46_long_model_b_plus_short")
S49_DIR = os.path.join(REPO, "backtest_results", "stage49_automated_daily_paper")
OUT_DIR = os.path.join(REPO, "backtest_results", "stage51_forward_monitoring")
sys.path.insert(0, REPO)

import stage49_daily_paper_runner as s49


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    # 1. Execute Stage 49 daily cycle (fetches any new closed 1H candles without resetting state)
    cycle_out = s49.run_daily_cycle(fetch_live=True)

    with open(os.path.join(S49_DIR, "stage49_summary.json")) as f:
        s49_sum = json.load(f)
    with open(os.path.join(S49_DIR, "stage49_paper_state.json")) as f:
        s49_state = json.load(f)

    # Copy/mirror Stage 49 CSVs into Stage 51 monitoring folder
    for fname, dest in [
        ("stage49_trades.csv", "stage51_trades.csv"),
        ("stage49_signals.csv", "stage51_signals.csv"),
        ("stage49_daily.csv", "stage51_daily.csv"),
        ("stage49_weekly.csv", "stage51_weekly.csv"),
        ("stage49_monthly.csv", "stage51_monthly.csv"),
        ("stage49_costs.csv", "stage51_costs.csv"),
    ]:
        shutil.copy2(os.path.join(S49_DIR, fname), os.path.join(OUT_DIR, dest))

    tdf = pd.read_csv(os.path.join(OUT_DIR, "stage51_trades.csv")) if os.path.getsize(os.path.join(OUT_DIR, "stage51_trades.csv")) > 2 else pd.DataFrame()
    sdf = pd.read_csv(os.path.join(OUT_DIR, "stage51_signals.csv"))
    daily = pd.read_csv(os.path.join(OUT_DIR, "stage51_daily.csv"))

    # Separate LONG & SHORT forward reports
    dir_rows = []
    for side in ["LONG", "SHORT"]:
        sub = tdf[tdf["side"] == side] if len(tdf) and "side" in tdf.columns else pd.DataFrame()
        w = sub[sub["net_pnl"] > 0] if len(sub) else sub
        l = sub[sub["net_pnl"] <= 0] if len(sub) else sub
        ws = float(w["net_pnl"].sum()) if len(w) else 0.0
        ls = abs(float(l["net_pnl"].sum())) if len(l) else 0.0
        op = s49_sum.get("open_position")
        is_open = op is not None and op.get("side") == side
        dir_rows.append({
            "side": side,
            "closed_trades": len(sub),
            "wins": len(w),
            "losses": len(l),
            "win_rate_pct": round(len(w) / len(sub) * 100.0, 2) if len(sub) else 0.0,
            "net_pnl": round(float(sub["net_pnl"].sum()), 2) if len(sub) else 0.0,
            "profit_factor": round(ws / ls, 3) if ls > 0 else (99.0 if ws > 0 else 0.0),
            "avg_r": round(float(sub["realized_r"].mean()), 3) if len(sub) else 0.0,
            "open_position_count": 1 if is_open else 0,
            "open_unrealized_mtm": round(s49_sum["mtm_final_equity"] - 20000.0 - float(tdf["net_pnl"].sum() if len(tdf) else 0.0), 2) if is_open else 0.0,
        })
    dir_df = pd.DataFrame(dir_rows)
    dir_df.to_csv(os.path.join(OUT_DIR, "stage51_direction_report.csv"), index=False)

    # Benchmark comparison vs Stage 46
    s46_comp = pd.read_csv(os.path.join(S46_DIR, "stage46_comparison.csv")).set_index("experiment")
    b46 = s46_comp.loc["B_ModelB_LONG_plus_SHORT"]
    bench_rows = [
        {"metric": "Calendar Days", "stage51_forward": s49_sum["calendar_days_observed"], "stage46_historical": 581.0, "target": ">= 60.0"},
        {"metric": "Closed Trades", "stage51_forward": s49_sum["closed_trades"], "stage46_historical": int(b46["overall_trades"]), "target": ">= 30"},
        {"metric": "Win Rate (%)", "stage51_forward": "N/A (0 closed)" if s49_sum["closed_trades"] == 0 else round(float((tdf["net_pnl"] > 0).mean() * 100.0), 2), "stage46_historical": float(b46["overall_wr_pct"]), "target": "> 35%"},
        {"metric": "Closed Net PnL (USDT)", "stage51_forward": s49_sum["costs"]["net_pnl"], "stage46_historical": float(b46["overall_net_pnl"]), "target": "> 0"},
        {"metric": "MTM Equity (USDT)", "stage51_forward": s49_sum["mtm_final_equity"], "stage46_historical": 20000.0 + float(b46["overall_net_pnl"]), "target": "> 20,000"},
        {"metric": "Profit Factor", "stage51_forward": "N/A (0 closed)" if s49_sum["closed_trades"] == 0 else 0.0, "stage46_historical": float(b46["overall_pf"]), "target": "> 1.0"},
        {"metric": "Max Drawdown (%)", "stage51_forward": s49_sum["max_dd_pct"], "stage46_historical": float(b46["max_dd_pct"]), "target": "<= 5.0%"},
    ]
    pd.DataFrame(bench_rows).to_csv(os.path.join(OUT_DIR, "stage51_benchmark_comparison.csv"), index=False)

    # Chart from Stage 49 daily equity curve
    fig, axes = plt.subplots(2, 1, figsize=(10.5, 6.0), sharex=True)
    axes[0].plot(daily["day"], daily["equity_end"], marker="o", color="#0f172a", linewidth=1.7, label=f"Forward MTM Equity ({s49_sum['mtm_final_equity']:.2f})")
    axes[0].axhline(20000.0, color="#64748b", linestyle="--", linewidth=0.9)
    axes[0].set_title("Stage 51: Forward Paper Trading Daily Equity & Drawdown")
    axes[0].set_ylabel("Equity (USDT)")
    axes[0].legend()
    axes[0].grid(alpha=0.3)
    axes[1].bar(daily["day"], -daily["max_dd_pct"], color="#dc2626", alpha=0.8)
    axes[1].set_ylabel("Max Daily Drawdown (%)")
    axes[1].tick_params(axis="x", rotation=20)
    axes[1].grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "stage51_equity_and_drawdown.png"), dpi=140)
    plt.close()

    summary = {
        "cycle_status": cycle_out["status"],
        "paper_only": s49_sum["paper_only"],
        "last_processed_ts": s49_state["last_processed_ts"],
        "forward_window_utc": f"{s49_sum['forward_start_utc']} .. {s49_sum['forward_end_utc']}",
        "calendar_days_observed": s49_sum["calendar_days_observed"],
        "closed_trades": s49_sum["closed_trades"],
        "mtm_final_equity": s49_sum["mtm_final_equity"],
        "max_dd_pct": s49_sum["max_dd_pct"],
        "direction_report": dir_rows,
        "signal_counts": sdf["status"].value_counts().to_dict() if len(sdf) else {},
        "data_integrity": s49_sum["data_integrity"],
        "classification": s49_sum["classification"],
    }
    with open(os.path.join(OUT_DIR, "stage51_summary.json"), "w") as f:
        json.dump(summary, f, indent=2)

    print("=== STAGE 51 MONITORING SUMMARY ===")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
