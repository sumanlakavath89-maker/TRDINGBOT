"""Stage 4H Runner — Control vs 5-Hour Max Holding Time for LONG and SHORT Independently."""
import json
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

import market_data
import backtester_macd_stage4h as s4h

OUT_DIR = os.path.join("backtest_results", "macd_stage4h")
CACHE_15M = os.path.join("data_cache", "B-BTC_USDT_15m.csv")
CACHE_1H = os.path.join("data_cache", "B-BTC_USDT_1h.csv")

TRAIN_END = pd.Timestamp("2026-05-31 23:59:59+00:00").timestamp()
VAL_END = pd.Timestamp("2026-08-31 23:59:59+00:00").timestamp()


def _splits(tdf: pd.DataFrame) -> dict:
    if tdf.empty:
        return {"Train": 0.0, "Validation": 0.0, "OOS": 0.0}
    return {
        "Train": round(float(tdf.loc[tdf["entry_ts"] <= TRAIN_END, "net_pnl"].sum()), 2),
        "Validation": round(float(tdf.loc[(tdf["entry_ts"] > TRAIN_END) & (tdf["entry_ts"] <= VAL_END), "net_pnl"].sum()), 2),
        "OOS": round(float(tdf.loc[tdf["entry_ts"] > VAL_END, "net_pnl"].sum()), 2),
    }


def _counterfactual(ctrl_df: pd.DataFrame, exp_df: pd.DataFrame) -> dict:
    merged = exp_df.merge(ctrl_df[["entry_ts", "exit_reason", "net_pnl"]], on="entry_ts", how="left", suffixes=("_5h", "_ctrl"))
    t5 = merged[merged["exit_reason_5h"] == "time_exit_5h"]
    saved_from_sl = int(((t5["exit_reason_ctrl"] == "stop_loss") & (t5["net_pnl_5h"] > t5["net_pnl_ctrl"])).sum())
    prof_closed_early = int(((t5["exit_reason_ctrl"] == "take_profit") | (t5["net_pnl_ctrl"] > t5["net_pnl_5h"])).sum())
    return {
        "time_exit_5h_count": int(len(t5)),
        "saved_from_sl": saved_from_sl,
        "profitable_or_better_ctrl_closed_early": prof_closed_early,
    }


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    df15 = pd.read_csv(CACHE_15M)
    df1h = pd.read_csv(CACHE_1H)
    h4_df = market_data.resample_1h_to_4h(df1h)

    l_ctrl = s4h.run_stage4h_backtest(df15, h4_df, side_mode="LONG", max_hold_hours=None)
    l_5h = s4h.run_stage4h_backtest(df15, h4_df, side_mode="LONG", max_hold_hours=5.0)
    s_ctrl = s4h.run_stage4h_backtest(df15, h4_df, side_mode="SHORT", max_hold_hours=None)
    s_5h = s4h.run_stage4h_backtest(df15, h4_df, side_mode="SHORT", max_hold_hours=5.0)

    for name, r in [("long_control", l_ctrl), ("long_5h", l_5h), ("short_control", s_ctrl), ("short_5h", s_5h)]:
        r["trades_df"].to_csv(os.path.join(OUT_DIR, f"stage4h_{name}.csv"), index=False)
        r["splits"] = _splits(r["trades_df"])

    l_cf = _counterfactual(l_ctrl["trades_df"], l_5h["trades_df"])
    s_cf = _counterfactual(s_ctrl["trades_df"], s_5h["trades_df"])

    fig, axes = plt.subplots(1, 2, figsize=(13, 5))
    for label, r, col in [("LONG Control", l_ctrl, "#EF4444"), ("LONG 5h Max", l_5h, "#F0B90B")]:
        eq = r["equity_curve"]
        axes[0].plot(pd.to_datetime(eq["ts"], unit="s", utc=True), eq["equity"], label=f"{label} ({r['net_pnl']:+.2f})", color=col)
    axes[0].set_title("LONG: Control vs 5-Hour Max Hold")
    axes[0].set_ylabel("Equity (USDT)")
    axes[0].grid(True, alpha=0.3)
    axes[0].legend()

    for label, r, col in [("SHORT Control", s_ctrl, "#10B981"), ("SHORT 5h Max", s_5h, "#3B82F6")]:
        eq = r["equity_curve"]
        axes[1].plot(pd.to_datetime(eq["ts"], unit="s", utc=True), eq["equity"], label=f"{label} ({r['net_pnl']:+.2f})", color=col)
    axes[1].set_title("SHORT: Control vs 5-Hour Max Hold")
    axes[1].grid(True, alpha=0.3)
    axes[1].legend()

    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "stage4h_5h_comparison.png"), dpi=150)
    plt.close(fig)

    summary = {
        "long_control": {k: v for k, v in l_ctrl.items() if k not in ("trades_df", "equity_curve")},
        "long_5h": {k: v for k, v in l_5h.items() if k not in ("trades_df", "equity_curve")},
        "long_counterfactual": l_cf,
        "short_control": {k: v for k, v in s_ctrl.items() if k not in ("trades_df", "equity_curve")},
        "short_5h": {k: v for k, v in s_5h.items() if k not in ("trades_df", "equity_curve")},
        "short_counterfactual": s_cf,
    }
    with open(os.path.join(OUT_DIR, "stage4h_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    for k in ("long_control", "long_5h", "short_control", "short_5h"):
        v = summary[k]
        print(
            f"{k}: trades={v['total_trades']} (W={v['wins']}, L={v['losses']}, wr={v['win_rate_pct']}%) "
            f"net={v['net_pnl']:+.2f} pf={v['profit_factor']} exp={v['expectancy']:+.2f} dd={v['max_drawdown_pct']}% "
            f"hold={v['avg_holding_hours']}h exits={v['exit_breakdown']} splits={v['splits']}"
        )
    print("LONG CF:", l_cf)
    print("SHORT CF:", s_cf)


if __name__ == "__main__":
    main()
