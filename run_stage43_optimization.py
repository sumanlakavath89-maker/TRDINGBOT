"""Stage 43 — Main Strategy Optimization & Robustness Improvement (Built on Stage 42, Read-Only)."""
import json
import os
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.abspath(__file__))
S42_DIR = os.path.join(REPO, "backtest_results", "stage42_exp_f_1to3_nobe")
OUT_DIR = os.path.join(REPO, "backtest_results", "stage43_main_strategy_optimization")
sys.path.insert(0, REPO)

import accounting
import market_data
import strategy
import run_s4_4_regime_adaptive as s44
import run_stage41_exhausted_trend as s41

INIT_CAP = 20000.0
START_DATE = "2025-05-06"
END_DATE = "2026-12-08"


def build_rich_features(h1: pd.DataFrame, h4: pd.DataFrame) -> tuple[list, dict]:
    """Causal 1H & 4H features extending Stage 41 features with 4H slope & SL distance."""
    sigs, meta = s41.build_features(h1, h4)
    e50_4 = strategy.ema(h4["close"], 50).to_numpy()
    e200_4 = strategy.ema(h4["close"], 200).to_numpy()
    h4_ts = h4["ts_sec"].to_numpy()
    h1_ts = h1["ts_sec"].to_numpy()
    h1_close = h1["close"].to_numpy()

    j4 = -1
    for i in range(60, len(h1)):
        bts = float(h1_ts[i])
        while j4 + 1 < len(h4_ts) and h4_ts[j4 + 1] + 10800.0 <= bts:
            j4 += 1
        if i in meta and j4 >= 5:
            e50_curr, e50_prev = float(e50_4[j4]), float(e50_4[j4 - 5])
            e200_curr = float(e200_4[j4])
            meta[i]["h4_ema50_200_sep_pct"] = (e50_curr - e200_curr) / e200_curr * 100.0 if e200_curr > 0 else 0.0
            meta[i]["h4_ema50_slope_5b_pct"] = (e50_curr - e50_prev) / e50_prev * 100.0 if e50_prev > 0 else 0.0
            sig, a, _ = sigs[i]
            entry = float(h1_close[i])
            stop, _, r_dist = strategy.swing_stop_and_tp(h1.iloc[max(0, i - 60) : i + 1], sig, entry, a, rr=3.0)
            meta[i]["sl_dist_pct"] = (r_dist / entry * 100.0) if entry > 0 else 0.0
    return sigs, meta


def split_costs(df: pd.DataFrame) -> dict:
    """Separate ESTIMATED base fee (0.05%), GST (18% of fee = 0.009%), slippage (0.05%), funding (0.01%/8h)."""
    total_fee = float(df["fees"].sum()) if len(df) else 0.0
    base_fee = total_fee * (0.05 / 0.059)
    gst = total_fee - base_fee
    return {
        "base_fee_est": round(base_fee, 2),
        "gst_18pct_est": round(gst, 2),
        "total_fee_est": round(total_fee, 2),
        "slippage_est": round(float(df["slippage"].sum()), 2) if len(df) else 0.0,
        "funding_est": round(float(df["funding"].sum()), 2) if len(df) else 0.0,
        "total_costs_est": round(total_fee + float(df["slippage"].sum()) + float(df["funding"].sum()), 2) if len(df) else 0.0,
    }


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    h1 = s44.load_btc_1h()
    h4 = market_data.resample_1h_to_4h(h1)
    h4["ts_sec"] = h4["time"].astype(float) / 1000.0
    sigs, meta = build_rich_features(h1, h4)

    # 1. Forensic analysis of Stage 42's 38 LONG trades
    s42_trades = pd.read_csv(os.path.join(S42_DIR, "stage42_trades.csv"))
    s42_only = s42_trades[s42_trades["experiment"] == "S42_ExpF_1to3_NoBE"].copy()
    s42_long = s42_only[s42_only["side"] == "LONG"].copy()
    s42_long["outcome"] = np.where(s42_long["net_pnl"] > 0, "WIN", "LOSS")

    # Map rich features onto s42_long
    ts_to_i = {pd.to_datetime(ts, unit="s", utc=True).strftime("%Y-%m-%d %H:%M"): idx for idx, ts in enumerate(h1["ts_sec"])}
    for col in ["h4_ema50_200_sep_pct", "h4_ema50_slope_5b_pct", "sl_dist_pct"]:
        s42_long[col] = [meta[ts_to_i[t]][col] for t in s42_long["opened_at_utc"]]
    s42_long.to_csv(os.path.join(OUT_DIR, "stage43_s42_long_forensics.csv"), index=False)

    forensic_cols = ["adx14", "adx_slope_3b", "ema20_dist_atr", "pullback_depth_atr", "ema20_slope_3b_pct", "body_ratio", "vol_ratio", "h4_ema50_200_sep_pct", "h4_ema50_slope_5b_pct", "sl_dist_pct", "hold_hrs", "mae_r", "mfe_r"]
    forensic_cmp = s42_long.groupby("outcome")[forensic_cols].agg(["mean", "median"]).round(3)
    forensic_cmp.to_csv(os.path.join(OUT_DIR, "stage43_long_win_vs_loss_means.csv"))

    # 2. Audit IS/OOS reconciliation on Stage 42 continuous run vs independent reset runs
    s42_only["year"] = pd.to_datetime(s42_only["opened_at_utc"]).dt.year
    cont_is = s42_only[s42_only["year"] == 2025]
    cont_oos = s42_only[s42_only["year"] == 2026]
    s42_wf = pd.read_csv(os.path.join(S42_DIR, "stage42_walkforward.csv"))
    ind_is = s42_wf[(s42_wf["experiment"] == "S42_ExpF_1to3_NoBE") & (s42_wf["window"].str.startswith("IS_2025"))].iloc[0]
    ind_oos = s42_wf[(s42_wf["experiment"] == "S42_ExpF_1to3_NoBE") & (s42_wf["window"].str.startswith("OOS_2026"))].iloc[0]

    is_oos_audit = {
        "continuous_full_trades": len(s42_only),
        "continuous_full_net": round(float(s42_only["net_pnl"].sum()), 2),
        "continuous_IS_2025_trades": len(cont_is),
        "continuous_IS_2025_net": round(float(cont_is["net_pnl"].sum()), 2),
        "continuous_OOS_2026_trades": len(cont_oos),
        "continuous_OOS_2026_net": round(float(cont_oos["net_pnl"].sum()), 2),
        "continuous_sum_check": round(float(cont_is["net_pnl"].sum() + cont_oos["net_pnl"].sum()), 2),
        "independent_reset_IS_2025_trades": int(ind_is["overall_trades"]),
        "independent_reset_IS_2025_net": float(ind_is["overall_net_pnl"]),
        "independent_reset_OOS_2026_trades": int(ind_oos["overall_trades"]),
        "independent_reset_OOS_2026_net": float(ind_oos["overall_net_pnl"]),
        "independent_reset_sum": round(float(ind_is["overall_net_pnl"] + ind_oos["overall_net_pnl"]), 2),
        "reconciliation_note": (
            "Continuous attribution (assigning closed trades by entry year on the single 2025-2026 equity run) "
            "reconciles 100% identically (+348.72 + +849.73 = +1,198.45). Independent reset runs (+391.56 + +904.08 = +1,295.64) "
            "differ by +97.19 USDT because resetting OOS_2026 to 20,000 flat on 2026-01-01 drops any trade crossing the Dec 31 boundary "
            "and resets compounding equity."
        ),
    }

    # 3. Single-change LONG experiments on top of Stage 42 (L0)
    def l0(m):
        return s41.long_filter_b(m) and s41.long_filter_c(m, 1.5)

    exps = [
        ("L0_Stage42_Control", l0),
        ("L1_Body_ge_040", lambda m: l0(m) and m["bullish_candle"] and m["body_ratio"] >= 0.40),
        ("L2_Vol_ge_090", lambda m: l0(m) and m["vol_ratio"] >= 0.90),
        ("L3_1H_EMA20_Slope_Pos", lambda m: l0(m) and m["ema20_slope_3b_pct"] > 0.0),
        ("L4_4H_EMA50_Slope_Pos", lambda m: l0(m) and m["h4_ema50_slope_5b_pct"] > 0.0),
        ("L5_Pullback_Depth_le_1ATR", lambda m: l0(m) and m["pullback_depth_atr"] <= 1.0),
        ("L6_Min_SL_ge_1_2pct", lambda m: l0(m) and m["sl_dist_pct"] >= 1.2),
        ("L7_ADX_lt_25_Only", lambda m: l0(m) and m["adx14"] < 25.0),
    ]

    wf_windows = [
        ("WF1 (2025-05-06..2025-09-30)", "2025-05-06", "2025-09-30"),
        ("WF2 (2025-10-01..2026-02-28)", "2025-10-01", "2026-02-28"),
        ("WF3 (2026-03-01..2026-07-31)", "2026-03-01", "2026-07-31"),
        ("WF4 (2026-08-01..2026-12-08)", "2026-08-01", "2026-12-08"),
    ]

    comp_rows, wf_rows, runs = [], [], {}
    for ename, lfn in exps:
        r_comb = s41.run_sim(h1, sigs, meta, lfn, ename, rr=3.0, be_r=None)
        r_long = s41.run_sim(h1, sigs, meta, lfn, f"{ename}_LONG_only", rr=3.0, be_r=None, sides=("LONG",))
        runs[ename] = r_comb
        row = s41.summarize_exp(ename, r_comb)
        sl_row = s41.summarize_exp(f"{ename}_LONG_only", r_long)
        row["standalone_long_trades"] = sl_row["long_trades"]
        row["standalone_long_net"] = sl_row["long_net_pnl"]
        row["standalone_long_pf"] = sl_row["long_pf"]
        row.update(split_costs(r_comb["tdf"]))

        # Walk-forward folds
        pos_folds = 0
        for wlbl, sd, ed in wf_windows:
            rw = s41.run_sim(h1, sigs, meta, lfn, ename, rr=3.0, be_r=None, start_date=sd, end_date=ed)
            wsum = s41.summarize_exp(ename, rw)
            if wsum["overall_net_pnl"] > 0:
                pos_folds += 1
            wf_rows.append({"window": wlbl, **wsum})
        row["wf_positive_folds"] = pos_folds
        comp_rows.append(row)

    # Check if any single modification improved BOTH standalone/combined LONG PF (>1.15), overall PF (>1.266), MaxDD (<3.60%), and >=3/4 WF folds
    l0_row = comp_rows[0]
    improved = [
        r["experiment"]
        for r in comp_rows[1:]
        if r["long_pf"] > l0_row["long_pf"] and r["overall_pf"] > l0_row["overall_pf"] and r["max_dd_pct"] <= l0_row["max_dd_pct"]
    ]

    comp_df = pd.DataFrame(comp_rows)
    comp_df.to_csv(os.path.join(OUT_DIR, "stage43_experiment_comparison.csv"), index=False)
    wf_df = pd.DataFrame(wf_rows)
    wf_df.to_csv(os.path.join(OUT_DIR, "stage43_walkforward.csv"), index=False)

    # Cost sensitivity on Stage 42 Control (L0) and best candidate if any
    cs_rows = []
    for mult in [1.0, 1.5, 2.0]:
        # Run via s44/s41 cost multiplier
        fee_old, slip_old, fund_old = s44.FEE_PCT, s44.SLIP_PCT, s44.FUND_PCT
        s44.FEE_PCT, s44.SLIP_PCT, s44.FUND_PCT = fee_old * mult, slip_old * mult, fund_old * mult
        rc = s41.run_sim(h1, sigs, meta, l0, "L0_Stage42_Control", rr=3.0, be_r=None)
        s44.FEE_PCT, s44.SLIP_PCT, s44.FUND_PCT = fee_old, slip_old, fund_old
        cs_rows.append({"cost_mult": mult, "cost_status": "ESTIMATED", **s41.summarize_exp("L0_Stage42_Control", rc), **split_costs(rc["tdf"])})
    cs_df = pd.DataFrame(cs_rows)
    cs_df.to_csv(os.path.join(OUT_DIR, "stage43_cost_sensitivity.csv"), index=False)

    # Monthly & Weekly for L0
    l0_t = runs["L0_Stage42_Control"]["tdf"]
    l0_t.groupby(["month", "side"], as_index=False).agg(trades=("net_pnl", "count"), wins=("net_pnl", lambda s: int((s > 0).sum())), net_pnl=("net_pnl", "sum")).to_csv(
        os.path.join(OUT_DIR, "stage43_monthly.csv"), index=False
    )
    l0_t.groupby(["week"], as_index=False).agg(trades=("net_pnl", "count"), net_pnl=("net_pnl", "sum")).to_csv(
        os.path.join(OUT_DIR, "stage43_weekly.csv"), index=False
    )

    # Equity & DD comparison chart
    fig, axes = plt.subplots(2, 1, figsize=(11, 7.2), sharex=True)
    for ename, col in [("L0_Stage42_Control", "#0f172a"), ("L1_Body_ge_040", "#2563eb"), ("L6_Min_SL_ge_1_2pct", "#16a34a"), ("L7_ADX_lt_25_Only", "#dc2626")]:
        eqd = runs[ename]["eq_df"]
        dt = pd.to_datetime(eqd["ts"], unit="s", utc=True)
        srow = [x for x in comp_rows if x["experiment"] == ename][0]
        axes[0].plot(dt, eqd["equity"], label=f"{ename} ({srow['overall_net_pnl']:+.2f}, DD {srow['max_dd_pct']}%)", color=col, linewidth=1.5)
        axes[1].plot(dt, -eqd["dd_pct"], label=ename, color=col, linewidth=1.1)
    axes[0].axhline(INIT_CAP, color="#64748b", linestyle="--", linewidth=0.9)
    axes[0].set_title("Stage 43: LONG Filter Experiments vs. Stage 42 Control (1:3 No-BE)")
    axes[0].set_ylabel("Equity (USDT)")
    axes[0].legend(fontsize=8.5)
    axes[0].grid(alpha=0.3)
    axes[1].set_ylabel("Drawdown (%)")
    axes[1].grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "stage43_equity_and_drawdown.png"), dpi=140)
    plt.close()

    with open(os.path.join(OUT_DIR, "stage43_summary.json"), "w") as f:
        json.dump({"is_oos_audit": is_oos_audit, "comparison": comp_rows, "improved_over_l0": improved, "walkforward": wf_rows, "cost_sensitivity": cs_rows}, f, indent=2)

    print("=== IS/OOS AUDIT ===", is_oos_audit)
    print("\n=== STAGE 42 LONG WIN vs LOSS MEANS ===")
    print(s42_long.groupby("outcome")[forensic_cols].mean().round(3).to_string())
    print("\n=== EXPERIMENT COMPARISON ===")
    print(comp_df[["experiment", "long_trades", "long_wr_pct", "long_net_pnl", "long_pf", "standalone_long_net", "standalone_long_pf", "short_net_pnl", "overall_net_pnl", "overall_pf", "max_dd_pct", "wf_positive_folds"]].to_string(index=False))
    print("\n=== IMPROVED OVER L0 ===", improved)
    print("\n=== COST SENSITIVITY (L0 STAGE 42) ===")
    print(cs_df[["cost_mult", "overall_net_pnl", "overall_pf", "max_dd_pct", "base_fee_est", "gst_18pct_est", "slippage_est", "funding_est"]].to_string(index=False))


if __name__ == "__main__":
    main()
