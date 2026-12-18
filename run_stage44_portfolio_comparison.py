"""Stage 44 — SHORT-Only vs LONG + SHORT Portfolio Investigation (Read-Only)."""
import json
import os
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

REPO = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(REPO, "backtest_results", "stage44_long_short_portfolio_comparison")
sys.path.insert(0, REPO)

import market_data
import run_s4_4_regime_adaptive as s44
import run_stage41_exhausted_trend as s41

INIT_CAP = 20000.0
START_DATE = "2025-05-06"
END_DATE = "2026-12-08"


def l_s42(m: dict) -> bool:
    return s41.long_filter_b(m) and s41.long_filter_c(m, 1.5)


def l_s43_l5(m: dict) -> bool:
    return l_s42(m) and m["pullback_depth_atr"] <= 1.0


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    h1 = s44.load_btc_1h()
    h4 = market_data.resample_1h_to_4h(h1)
    h4["ts_sec"] = h4["time"].astype(float) / 1000.0
    sigs, meta = s41.build_features(h1, h4)

    configs = [
        ("A_SHORT_Only", s41.long_filter_a, ("SHORT",)),
        ("B_SHORT_plus_S42_LONG", l_s42, ("LONG", "SHORT")),
        ("C_SHORT_plus_S43_L5_LONG", l_s43_l5, ("LONG", "SHORT")),
        ("Standalone_S42_LONG", l_s42, ("LONG",)),
        ("Standalone_S43_L5_LONG", l_s43_l5, ("LONG",)),
    ]

    runs, comp_rows, all_tr = {}, [], []
    for cname, lfn, sides in configs:
        r = s41.run_sim(h1, sigs, meta, lfn, cname, rr=3.0, be_r=None, sides=sides)
        runs[cname] = r
        tdf = r["tdf"]
        row = s41.summarize_exp(cname, r)
        row["gross_pnl"] = round(float(tdf["gross_pnl"].sum()), 2) if len(tdf) else 0.0
        row["fees_est"] = round(float(tdf["fees"].sum()), 2) if len(tdf) else 0.0
        row["slippage_est"] = round(float(tdf["slippage"].sum()), 2) if len(tdf) else 0.0
        row["funding_est"] = round(float(tdf["funding"].sum()), 2) if len(tdf) else 0.0
        row["overall_wr_pct"] = round(float((tdf["net_pnl"] > 0).mean() * 100.0), 2) if len(tdf) else 0.0
        row["overall_avg_r"] = round(float(tdf["realized_r"].mean()), 3) if len(tdf) else 0.0

        # Continuous IS (2025) vs OOS (2026) attribution (reconciles 100% with overall_net_pnl)
        tdf_y = tdf.copy()
        tdf_y["year"] = pd.to_datetime(tdf_y["opened_at_utc"]).dt.year
        is_sub = tdf_y[tdf_y["year"] == 2025]
        oos_sub = tdf_y[tdf_y["year"] == 2026]
        row["cont_IS_2025_trades"] = len(is_sub)
        row["cont_IS_2025_net"] = round(float(is_sub["net_pnl"].sum()), 2)
        row["cont_OOS_2026_trades"] = len(oos_sub)
        row["cont_OOS_2026_net"] = round(float(oos_sub["net_pnl"].sum()), 2)
        row["cont_IS_plus_OOS_check"] = round(row["cont_IS_2025_net"] + row["cont_OOS_2026_net"], 2)
        comp_rows.append(row)
        all_tr.append(tdf)

    comp_df = pd.DataFrame(comp_rows)
    comp_df.to_csv(os.path.join(OUT_DIR, "stage44_comparison.csv"), index=False)
    tdf_all = pd.concat(all_tr, ignore_index=True)
    tdf_all.to_csv(os.path.join(OUT_DIR, "stage44_trades.csv"), index=False)

    # Check which SHORT trades in A were blocked in B and C
    a_short_ts = set(runs["A_SHORT_Only"]["tdf"]["opened_at_utc"])
    b_short_ts = set(runs["B_SHORT_plus_S42_LONG"]["tdf"].query("side == 'SHORT'")["opened_at_utc"])
    c_short_ts = set(runs["C_SHORT_plus_S43_L5_LONG"]["tdf"].query("side == 'SHORT'")["opened_at_utc"])
    a_df = runs["A_SHORT_Only"]["tdf"]
    blocked_in_b = a_df[a_df["opened_at_utc"].isin(a_short_ts - b_short_ts)][["opened_at_utc", "closed_at_utc", "net_pnl"]].to_dict(orient="records")
    blocked_in_c = a_df[a_df["opened_at_utc"].isin(a_short_ts - c_short_ts)][["opened_at_utc", "closed_at_utc", "net_pnl"]].to_dict(orient="records")

    # 4-fold Walk-Forward for A, B, C
    wf_windows = [
        ("WF1 (2025-05-06..2025-09-30)", "2025-05-06", "2025-09-30"),
        ("WF2 (2025-10-01..2026-02-28)", "2025-10-01", "2026-02-28"),
        ("WF3 (2026-03-01..2026-07-31)", "2026-03-01", "2026-07-31"),
        ("WF4 (2026-08-01..2026-12-08)", "2026-08-01", "2026-12-08"),
    ]
    wf_rows = []
    for wlbl, sd, ed in wf_windows:
        for cname, lfn, sides in configs[:3]:
            rw = s41.run_sim(h1, sigs, meta, lfn, cname, rr=3.0, be_r=None, start_date=sd, end_date=ed, sides=sides)
            wf_rows.append({"window": wlbl, **s41.summarize_exp(cname, rw)})
    wf_df = pd.DataFrame(wf_rows)
    wf_df.to_csv(os.path.join(OUT_DIR, "stage44_walkforward.csv"), index=False)

    # Cost sensitivity (1.0x, 1.5x, 2.0x) for A, B, C
    cs_rows = []
    fee_old, slip_old, fund_old = s44.FEE_PCT, s44.SLIP_PCT, s44.FUND_PCT
    for cname, lfn, sides in configs[:3]:
        for mult in [1.0, 1.5, 2.0]:
            s44.FEE_PCT, s44.SLIP_PCT, s44.FUND_PCT = fee_old * mult, slip_old * mult, fund_old * mult
            rc = s41.run_sim(h1, sigs, meta, lfn, cname, rr=3.0, be_r=None, sides=sides)
            cs_rows.append({"cost_mult": mult, "cost_status": "ESTIMATED", **s41.summarize_exp(cname, rc)})
    s44.FEE_PCT, s44.SLIP_PCT, s44.FUND_PCT = fee_old, slip_old, fund_old
    cs_df = pd.DataFrame(cs_rows)
    cs_df.to_csv(os.path.join(OUT_DIR, "stage44_cost_sensitivity.csv"), index=False)

    # Monthly & Weekly for A, B, C
    abc_t = tdf_all[tdf_all["experiment"].isin(["A_SHORT_Only", "B_SHORT_plus_S42_LONG", "C_SHORT_plus_S43_L5_LONG"])]
    abc_t.groupby(["experiment", "month", "side"], as_index=False).agg(trades=("net_pnl", "count"), wins=("net_pnl", lambda s: int((s > 0).sum())), net_pnl=("net_pnl", "sum")).to_csv(
        os.path.join(OUT_DIR, "stage44_monthly.csv"), index=False
    )
    abc_t.groupby(["experiment", "week"], as_index=False).agg(trades=("net_pnl", "count"), net_pnl=("net_pnl", "sum")).to_csv(
        os.path.join(OUT_DIR, "stage44_weekly.csv"), index=False
    )

    # Chart
    fig, axes = plt.subplots(2, 1, figsize=(11, 7.2), sharex=True)
    for cname, col in [("A_SHORT_Only", "#16a34a"), ("B_SHORT_plus_S42_LONG", "#0f172a"), ("C_SHORT_plus_S43_L5_LONG", "#2563eb")]:
        eqd = runs[cname]["eq_df"]
        dt = pd.to_datetime(eqd["ts"], unit="s", utc=True)
        srow = [x for x in comp_rows if x["experiment"] == cname][0]
        axes[0].plot(dt, eqd["equity"], label=f"{cname} ({srow['overall_net_pnl']:+.2f}, PF {srow['overall_pf']}, DD {srow['max_dd_pct']}%)", color=col, linewidth=1.6)
        axes[1].plot(dt, -eqd["dd_pct"], label=cname, color=col, linewidth=1.2)
    axes[0].axhline(INIT_CAP, color="#64748b", linestyle="--", linewidth=0.9)
    axes[0].set_title("Stage 44: SHORT-Only (A) vs. SHORT + Stage 42 LONG (B) vs. SHORT + L5 LONG (C)")
    axes[0].set_ylabel("Equity (USDT)")
    axes[0].legend(fontsize=8.5)
    axes[0].grid(alpha=0.3)
    axes[1].set_ylabel("Drawdown (%)")
    axes[1].grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "stage44_equity_and_drawdown.png"), dpi=140)
    plt.close()

    with open(os.path.join(OUT_DIR, "stage44_summary.json"), "w") as f:
        json.dump({
            "comparison": comp_rows,
            "walkforward": wf_rows,
            "cost_sensitivity": cs_rows,
            "short_blocked_in_b": blocked_in_b,
            "short_blocked_in_c": blocked_in_c,
        }, f, indent=2)

    print("=== STAGE 44 COMPARISON ===")
    print(comp_df[["experiment", "overall_trades", "overall_wr_pct", "gross_pnl", "overall_net_pnl", "overall_pf", "overall_avg_r", "max_dd_pct", "long_net_pnl", "short_net_pnl", "cont_IS_2025_net", "cont_OOS_2026_net"]].to_string(index=False))
    print("\nSHORT blocked in B:", blocked_in_b)
    print("SHORT blocked in C:", blocked_in_c)
    print("\n=== WALK-FORWARD ===")
    print(wf_df[["window", "experiment", "overall_trades", "overall_net_pnl", "overall_pf", "max_dd_pct"]].to_string(index=False))
    print("\n=== COST SENSITIVITY ===")
    print(cs_df[["experiment", "cost_mult", "overall_net_pnl", "overall_pf", "max_dd_pct"]].to_string(index=False))


if __name__ == "__main__":
    main()
