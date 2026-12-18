"""Stage 4F Runner — Compare Baseline A vs EMA20 Ext B vs 2-Bar Breakout C vs Combined D."""
import json
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

import market_data
import backtester_macd_exp as bmacd
import backtester_macd_stage4f as s4f

OUT_DIR = os.path.join("backtest_results", "macd_stage4f")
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


def _max_consec_losses(tdf: pd.DataFrame) -> int:
    m, c = 0, 0
    for v in tdf["net_pnl"].values if not tdf.empty else []:
        if v <= 0:
            c += 1
            m = max(m, c)
        else:
            c = 0
    return int(m)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    df15 = pd.read_csv(CACHE_15M)
    df1h = pd.read_csv(CACHE_1H)
    h4_df = market_data.resample_1h_to_4h(df1h)

    cfgs = [
        ("A: Baseline LONG", False, False, "stage4f_a_baseline.csv", "#EF4444"),
        ("B: EMA20 Ext <= 1.5 ATR", True, False, "stage4f_b_ema20_ext.csv", "#F0B90B"),
        ("C: 2-Bar Breakout Confirm", False, True, "stage4f_c_2bar_bo.csv", "#3B82F6"),
        ("D: Combined (B + C)", True, True, "stage4f_d_combined.csv", "#10B981"),
    ]

    results = {}
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11, 7), sharex=True)

    for label, use_ext, use_bo, csv_name, col in cfgs:
        r = s4f.run_stage4f_long_backtest(df15, h4_df, use_ema20_ext_filter=use_ext, use_two_bar_bo=use_bo)
        tdf = r["trades_df"]
        tdf.to_csv(os.path.join(OUT_DIR, csv_name), index=False)
        r["splits"] = _splits(tdf)
        r["max_consec_losses"] = _max_consec_losses(tdf)
        r["wins"] = int((tdf["net_pnl"] > 0).sum()) if not tdf.empty else 0
        r["losses"] = int((tdf["net_pnl"] <= 0).sum()) if not tdf.empty else 0
        r["avg_ema20_ext_atr"] = round(float(tdf["ema20_ext_atr"].mean()), 3) if not tdf.empty else 0.0
        # Cost sensitivity (0.5x, 1.5x, 2.0x)
        r["cost_1_5x_net"] = s4f.run_stage4f_long_backtest(
            df15, h4_df, use_ema20_ext_filter=use_ext, use_two_bar_bo=use_bo,
            fee_pct=bmacd.DEFAULT_FEE_PCT * 1.5, slippage_pct=bmacd.DEFAULT_SLIPPAGE_PCT * 1.5,
        )["net_pnl"]
        results[label] = r

        eq = r["equity_curve"]
        dts = pd.to_datetime(eq["ts"], unit="s", utc=True)
        ax1.plot(dts, eq["equity"], label=f"{label} ({r['net_pnl']:+.2f})", color=col)
        ax2.plot(dts, -eq["drawdown_pct"], label=f"{label} (Max {r['max_drawdown_pct']:.2f}%)", color=col)

    base = results["A: Baseline LONG"]
    for label, r in results.items():
        r["trades_removed_vs_A"] = base["total_trades"] - r["total_trades"]
        r["wins_removed_vs_A"] = base["wins"] - r["wins"]
        r["losses_removed_vs_A"] = base["losses"] - r["losses"]

    ax1.set_title("Stage 4F — MACD LONG Entry Quality Comparison")
    ax1.set_ylabel("Equity (USDT)")
    ax1.grid(True, alpha=0.3)
    ax1.legend()
    ax2.set_ylabel("Drawdown (%)")
    ax2.grid(True, alpha=0.3)
    ax2.legend()
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "stage4f_long_comparison.png"), dpi=150)
    plt.close(fig)

    summary = {k: {sk: sv for sk, sv in v.items() if sk not in ("trades_df", "equity_curve")} for k, v in results.items()}
    with open(os.path.join(OUT_DIR, "stage4f_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    for k, v in summary.items():
        print(
            f"{k}: trades={v['total_trades']} (W={v['wins']}, L={v['losses']}, wr={v['win_rate_pct']}%) "
            f"removed={v['trades_removed_vs_A']} (W-{v['wins_removed_vs_A']}, L-{v['losses_removed_vs_A']}) "
            f"gross={v['gross_pnl']:+.2f} net={v['net_pnl']:+.2f} pf={v['profit_factor']} dd={v['max_drawdown_pct']}% "
            f"exp={v['expectancy']:+.2f} hold={v['avg_holding_hours']}h cl={v['max_consec_losses']} "
            f"splits={v['splits']} 1.5x_net={v['cost_1_5x_net']:+.2f}"
        )


if __name__ == "__main__":
    main()
