"""Stage 3 Runner — Test 4 Baseline vs IST Schedule + Causal ATR Volatility Filter + Exit Toggle."""
import json
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

import market_data
import backtester_macd_exp as bmacd
import backtester_macd_stage3 as s3

OUT_DIR = os.path.join("backtest_results", "macd_stage3")
CACHE_15M = os.path.join("data_cache", "B-BTC_USDT_15m.csv")
CACHE_1H = os.path.join("data_cache", "B-BTC_USDT_1h.csv")

TRAIN_END = pd.Timestamp("2026-05-31 23:59:59+00:00").timestamp()
VAL_END = pd.Timestamp("2026-08-31 23:59:59+00:00").timestamp()


def _split_stats(tdf: pd.DataFrame) -> dict:
    if tdf.empty:
        return {
            "Train": {"trades": 0, "net_pnl": 0.0, "wr": 0.0},
            "Validation": {"trades": 0, "net_pnl": 0.0, "wr": 0.0},
            "OOS": {"trades": 0, "net_pnl": 0.0, "wr": 0.0},
        }
    splits = {
        "Train": tdf[tdf["entry_ts"] <= TRAIN_END],
        "Validation": tdf[(tdf["entry_ts"] > TRAIN_END) & (tdf["entry_ts"] <= VAL_END)],
        "OOS": tdf[tdf["entry_ts"] > VAL_END],
    }
    out = {}
    for k, sub in splits.items():
        out[k] = {
            "trades": int(len(sub)),
            "net_pnl": round(float(sub["net_pnl"].sum()), 2) if len(sub) else 0.0,
            "wr": round(float((sub["net_pnl"] > 0).mean() * 100.0), 2) if len(sub) else 0.0,
        }
    return out


def _ttest_stats(tdf: pd.DataFrame) -> dict:
    if len(tdf) < 2:
        return {"mean": 0.0, "ci_lo": 0.0, "ci_hi": 0.0, "p_val": 1.0}
    vals = tdf["net_pnl"].values
    t_stat, p_val = stats.ttest_1samp(vals, 0.0)
    mean = float(np.mean(vals))
    se = float(stats.sem(vals))
    return {
        "mean": round(mean, 2),
        "ci_lo": round(mean - 1.96 * se, 2),
        "ci_hi": round(mean + 1.96 * se, 2),
        "p_val": round(float(p_val), 4),
    }


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    df15 = pd.read_csv(CACHE_15M)
    df1h = pd.read_csv(CACHE_1H)
    h4_df = market_data.resample_1h_to_4h(df1h)

    exps = [
        ("Exp A: Baseline (Test 4 Unchanged)", True, True, False, False, True, "exp_a_baseline.csv"),
        ("Exp B: SHORT + IST + VolFilter (OppMACD)", False, True, True, True, True, "exp_b_short_vol_opp.csv"),
        ("Exp C: LONG+SHORT + IST + VolFilter (OppMACD)", True, True, True, True, True, "exp_c_both_vol_opp.csv"),
        ("Exp D1: SHORT + IST + VolFilter (SL/TP Only)", False, True, True, True, False, "exp_d1_short_vol_sltp.csv"),
        ("Exp D2: LONG+SHORT + IST + VolFilter (SL/TP Only)", True, True, True, True, False, "exp_d2_both_vol_sltp.csv"),
    ]

    results = {}
    fig, (ax_eq, ax_dd) = plt.subplots(2, 1, figsize=(12, 8), sharex=True)

    for label, allow_l, allow_s, use_sched, use_vol, use_opp, csv_name in exps:
        res = s3.run_stage3_backtest(
            df15, h4_df,
            allow_long=allow_l,
            allow_short=allow_s,
            use_schedule=use_sched,
            use_vol_filter=use_vol,
            use_opposite_macd_exit=use_opp,
        )
        tdf = res["trades_df"]
        tdf.to_csv(os.path.join(OUT_DIR, csv_name), index=False)
        res["splits"] = _split_stats(tdf)
        res["ttest"] = _ttest_stats(tdf)
        results[label] = res

        eq_df = res["equity_curve"]
        if not eq_df.empty:
            dts = pd.to_datetime(eq_df["ts"], unit="s", utc=True)
            ax_eq.plot(dts, eq_df["equity"], label=f"{label} ({res['net_pnl']:+.0f})")
            ax_dd.plot(dts, -eq_df["drawdown_pct"], label=f"{label} (Max {res['max_drawdown_pct']:.2f}%)")

    # Verify Exp A reproduces Test 4 exactly
    t4_orig = bmacd.run_macd_backtest(df15, h4_df, timeframe="15m", use_4h_filter=True)
    reproduced = (
        results["Exp A: Baseline (Test 4 Unchanged)"]["total_trades"] == t4_orig["total_trades"]
        and abs(results["Exp A: Baseline (Test 4 Unchanged)"]["net_pnl"] - t4_orig["net_pnl"]) < 0.05
    )

    ax_eq.set_title("Stage 3 — 15M MACD + 4H Filter: IST Schedule & Volatility Filter Equity Curves")
    ax_eq.set_ylabel("Equity (USDT)")
    ax_eq.grid(True, alpha=0.3)
    ax_eq.legend(fontsize=8)
    ax_dd.set_title("Drawdown (%)")
    ax_dd.set_ylabel("Drawdown (%)")
    ax_dd.grid(True, alpha=0.3)
    ax_dd.legend(fontsize=8)
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "stage3_equity_drawdown.png"), dpi=150)
    plt.close(fig)

    lines = [
        "# Stage 3 — MACD Strategy Improvement Comparison Report",
        "",
        f"- **Baseline Reproduction Check (`Exp A == Test 4`):** `{'REPRODUCED' if reproduced else 'MISMATCH'}` ({t4_orig['total_trades']} trades, {t4_orig['net_pnl']:+.2f} USDT)",
        "- **Trading Window (Exp B–D2):** `06:30 AM IST` to `11:30 PM IST` (`session_cutoff` closes open trades at `23:30 IST`)",
        "- **Volatility Filter (Exp B–D2):** `ATR(14)% > causal rolling 30-day 33rd percentile` (strictly preceding bars only)",
        "- **Costs (ESTIMATED):** `0.059%` fee/side, `0.05%` slippage/side, `0.01%` 8h UTC funding | Capital `20,000 USDT`, Risk `0.5%` incl. charges, `3x` max leverage.",
        "",
        "## Overall Comparison",
        "| Experiment | Trades | Filtered (Sess / Vol) | Win Rate | Net P&L | PF | Max DD | Avg Hold | LONG Net | SHORT Net | 95% CI (p-val) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for label, res in results.items():
        tt = res["ttest"]
        lines.append(
            f"| {label} | {res['total_trades']} | {res['session_filtered_count']} / {res['vol_filtered_count']} | "
            f"{res['win_rate_pct']:.2f}% | {res['net_pnl']:+,.2f} | {res['profit_factor']:.3f} | "
            f"{res['max_drawdown_pct']:.2f}% | {res['avg_holding_hours']:.2f}h | "
            f"{res['long_net_pnl']:+,.2f} | {res['short_net_pnl']:+,.2f} | "
            f"[{tt['ci_lo']:+.2f}, {tt['ci_hi']:+.2f}] (p={tt['p_val']:.4f}) |"
        )

    lines.extend([
        "",
        "## Chronological Train / Validation / Untouched OOS Splits",
        "| Experiment | Train (`<= 2026-05-31`) | Validation (`2026-06..08`) | Untouched OOS (`>= 2026-09-01`) |",
        "|---|---|---|---|",
    ])
    for label, res in results.items():
        sp = res["splits"]
        lines.append(
            f"| {label} | {sp['Train']['trades']}t / {sp['Train']['wr']:.1f}% / {sp['Train']['net_pnl']:+,.2f} | "
            f"{sp['Validation']['trades']}t / {sp['Validation']['wr']:.1f}% / {sp['Validation']['net_pnl']:+,.2f} | "
            f"{sp['OOS']['trades']}t / {sp['OOS']['wr']:.1f}% / {sp['OOS']['net_pnl']:+,.2f} |"
        )

    lines.extend(["", "## Exit Breakdown", "| Experiment | Stop-Loss | Take-Profit (1:2) | Opposite MACD | Session Cutoff (23:30 IST) | End of Data |", "|---|---:|---:|---:|---:|---:|"])
    for label, res in results.items():
        eb = res["exit_breakdown"]
        lines.append(
            f"| {label} | {eb['stop_loss']} | {eb['take_profit']} | {eb['opposite_macd']} | {eb.get('session_cutoff', 0)} | {eb['end_of_data']} |"
        )

    with open(os.path.join(OUT_DIR, "STAGE3_COMPARISON_REPORT.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    summary_json = {
        "baseline_reproduced": reproduced,
        "experiments": {
            k: {sk: sv for sk, sv in v.items() if sk not in ("trades_df", "equity_curve")}
            for k, v in results.items()
        },
    }
    with open(os.path.join(OUT_DIR, "stage3_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary_json, f, indent=2)

    print("Baseline reproduced:", reproduced)
    for k, v in summary_json["experiments"].items():
        print(
            f"{k}: trades={v['total_trades']} (sess_filt={v['session_filtered_count']}, vol_filt={v['vol_filtered_count']}) "
            f"wr={v['win_rate_pct']}% net={v['net_pnl']:+.2f} pf={v['profit_factor']} dd={v['max_drawdown_pct']}% "
            f"Train={v['splits']['Train']['net_pnl']:+.2f} Val={v['splits']['Validation']['net_pnl']:+.2f} OOS={v['splits']['OOS']['net_pnl']:+.2f}"
        )


if __name__ == "__main__":
    main()
