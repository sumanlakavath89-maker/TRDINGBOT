"""Read-Only Forensic Analysis of the 23 Stop-Loss Trades in Stage 4F Configuration A (Baseline LONG)."""
import os
import numpy as np
import pandas as pd

TRADES_CSV = os.path.join("backtest_results", "macd_stage4f", "stage4f_a_baseline.csv")
CACHE_15M = os.path.join("data_cache", "B-BTC_USDT_15m.csv")
OUT_MD = os.path.join("backtest_results", "macd_stage4f", "STAGE4F_A_SL_MFE_FORENSIC_REPORT.md")
OUT_CSV = os.path.join("backtest_results", "macd_stage4f", "stage4f_a_sl_mfe_forensics.csv")


def main():
    tdf = pd.read_csv(TRADES_CSV)
    df15 = pd.read_csv(CACHE_15M)
    ts15 = (df15["time"].astype(float).values) / 1000.0
    opens = df15["open"].astype(float).values
    highs = df15["high"].astype(float).values
    lows = df15["low"].astype(float).values

    total_baseline = len(tdf)  # 38
    total_losers = int((tdf["net_pnl"] <= 0).sum())  # 27
    sl_df = tdf[tdf["exit_reason"] == "stop_loss"].copy().reset_index(drop=True)

    rows = []
    for _, tr in sl_df.iterrows():
        entry_ts = float(tr["entry_ts"])
        exit_ts = float(tr["exit_ts"])
        entry_px = float(tr["entry_price"])
        sl_px = float(tr["stop_loss"])
        tp_px = float(tr["take_profit"])
        r_dist = max(1e-9, entry_px - sl_px)

        ent_idx = int(np.searchsorted(ts15, entry_ts, side="left"))
        # exit_ts is either bar_open_sec (gap open <= SL) or bar_close_sec (bar_open_sec + 900)
        ex_open_ts = exit_ts if abs(ts15[min(len(ts15) - 1, int(np.searchsorted(ts15, exit_ts, side="left")))] - exit_ts) < 1.0 else (exit_ts - 900.0)
        ex_idx = int(np.searchsorted(ts15, ex_open_ts, side="left"))

        # Prior bars strictly before the exit bar (guaranteed before SL)
        if ex_idx > ent_idx:
            prior_max_high = float(np.max(highs[ent_idx:ex_idx]))
            prior_mfe_r = (prior_max_high - entry_px) / r_dist
        else:
            prior_max_high = entry_px
            prior_mfe_r = 0.0

        # Exit bar itself (SL was hit on this bar)
        ex_bar_high = float(highs[ex_idx])
        ex_bar_mfe_r = (ex_bar_high - entry_px) / r_dist
        # If gap open <= SL, no post-entry favorable move before SL on exit bar
        gap_sl = float(opens[ex_idx]) <= sl_px
        same_bar_ambig = (not gap_sl) and (ex_bar_mfe_r > max(0.0, prior_mfe_r))

        confirmed_mfe_r = max(0.0, prior_mfe_r)
        confirmed_max_px = max(entry_px, prior_max_high)
        reversal_from_max_to_sl = confirmed_max_px - sl_px

        rows.append({
            "trade_id": int(tr["trade_id"]),
            "entry_dt": tr["entry_dt"],
            "exit_dt": tr["exit_dt"],
            "entry_price": round(entry_px, 2),
            "stop_loss": round(sl_px, 2),
            "take_profit": round(tp_px, 2),
            "max_favorable_px_confirmed": round(confirmed_max_px, 2),
            "max_favorable_r_confirmed": round(confirmed_mfe_r, 3),
            "exit_bar_high": round(ex_bar_high, 2),
            "exit_bar_mfe_r": round(ex_bar_mfe_r, 3),
            "ambiguous_exit_bar": bool(same_bar_ambig),
            "reversal_to_sl_usdt": round(reversal_from_max_to_sl, 2),
            "exit_reason": tr["exit_reason"],
            "holding_hours": float(tr["holding_hours"]),
            "net_pnl": float(tr["net_pnl"]),
        })

    out_df = pd.DataFrame(rows)
    out_df.to_csv(OUT_CSV, index=False)

    # Counts (confirmed strictly before exit bar vs ambiguous on exit bar)
    def _counts(thresh: float):
        conf = int((out_df["max_favorable_r_confirmed"] > thresh if thresh == 0.0 else out_df["max_favorable_r_confirmed"] >= thresh).sum())
        ambig = int(((~(out_df["max_favorable_r_confirmed"] > thresh if thresh == 0.0 else out_df["max_favorable_r_confirmed"] >= thresh)) & out_df["ambiguous_exit_bar"] & (out_df["exit_bar_mfe_r"] > thresh if thresh == 0.0 else out_df["exit_bar_mfe_r"] >= thresh)).sum())
        return conf, ambig

    c_gt0, a_gt0 = _counts(0.0)
    c_025, a_025 = _counts(0.25)
    c_050, a_050 = _counts(0.50)
    c_075, a_075 = _counts(0.75)
    c_100, a_100 = _counts(1.00)
    c_150, a_150 = _counts(1.50)

    avg_mfe_r = float(out_df["max_favorable_r_confirmed"].mean())
    med_mfe_r = float(out_df["max_favorable_r_confirmed"].median())

    lines = [
        "# Stage 4F Configuration A (Baseline LONG) — Stop-Loss MFE Forensic Report (Read-Only)",
        "",
        f"- **Source CSV:** `backtest_results/macd_stage4f/stage4f_a_baseline.csv` ({total_baseline} baseline LONG trades, {total_losers} losing trades, {len(out_df)} `stop_loss` trades)",
        "- **Ordering Rule:** Bars strictly prior to the SL exit bar establish **confirmed** favorable movement before SL. If a threshold was touched only on the SL exit bar itself, it is marked **AMBIGUOUS** (never assumed).",
        "",
        "## Summary of Pre-SL Favorable Excursion (23 Stop-Loss Trades)",
        "| Threshold | Confirmed Before SL | Ambiguous (Exit Bar Only) | % of 23 SL Trades (Confirmed) | % of 27 Losers (Confirmed) | % of 38 Baseline (Confirmed) |",
        "|---|---:|---:|---:|---:|---:|",
        f"| MFE > 0 | {c_gt0} | {a_gt0} | {c_gt0/len(out_df)*100:.1f}% | {c_gt0/total_losers*100:.1f}% | {c_gt0/total_baseline*100:.1f}% |",
        f"| >= +0.25R | {c_025} | {a_025} | {c_025/len(out_df)*100:.1f}% | {c_025/total_losers*100:.1f}% | {c_025/total_baseline*100:.1f}% |",
        f"| >= +0.50R | {c_050} | {a_050} | {c_050/len(out_df)*100:.1f}% | {c_050/total_losers*100:.1f}% | {c_050/total_baseline*100:.1f}% |",
        f"| >= +0.75R | {c_075} | {a_075} | {c_075/len(out_df)*100:.1f}% | {c_075/total_losers*100:.1f}% | {c_075/total_baseline*100:.1f}% |",
        f"| >= +1.00R | {c_100} | {a_100} | {c_100/len(out_df)*100:.1f}% | {c_100/total_losers*100:.1f}% | {c_100/total_baseline*100:.1f}% |",
        f"| >= +1.50R (Near 2R TP) | {c_150} | {a_150} | {c_150/len(out_df)*100:.1f}% | {c_150/total_losers*100:.1f}% | {c_150/total_baseline*100:.1f}% |",
        "",
        f"- **Average Confirmed MFE before SL:** `{avg_mfe_r:.3f}R`",
        f"- **Median Confirmed MFE before SL:** `{med_mfe_r:.3f}R`",
        "",
        "## Trade-by-Trade Table (All 23 Stop-Loss Trades)",
        "| ID | Entry | SL | TP (2R) | Max Fav Px (Conf.) | Max Fav R (Conf.) | Reversal to SL ($) | Exit Bar Ambig? | Exit Reason | Hold (h) | Net PnL |",
        "|---:|---:|---:|---:|---:|---:|---:|:---:|---|---:|---:|",
    ]
    for _, r in out_df.iterrows():
        lines.append(
            f"| {r['trade_id']} | {r['entry_price']:.2f} | {r['stop_loss']:.2f} | {r['take_profit']:.2f} | "
            f"{r['max_favorable_px_confirmed']:.2f} | {r['max_favorable_r_confirmed']:.3f}R | {r['reversal_to_sl_usdt']:.2f} | "
            f"{'AMBIGUOUS' if r['ambiguous_exit_bar'] else 'No'} | {r['exit_reason']} | {r['holding_hours']:.2f} | {r['net_pnl']:+.2f} |"
        )

    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print("\n".join(lines[:25]))
    print(f"\nSaved {OUT_MD} and {OUT_CSV} (rows={len(out_df)})")


if __name__ == "__main__":
    main()
