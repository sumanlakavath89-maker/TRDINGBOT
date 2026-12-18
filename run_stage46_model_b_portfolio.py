"""Stage 46 — Combined LONG Model B (Fresh Trend) + Original S4.4 SHORT Strategy Backtest (Read-Only)."""
import json
import os
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

REPO = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(REPO, "backtest_results", "stage46_long_model_b_plus_short")
sys.path.insert(0, REPO)

import market_data
import run_s4_4_regime_adaptive as s44
import run_stage41_exhausted_trend as s41
import run_stage43_optimization as s43

INIT_CAP = 20000.0
START_DATE = "2025-05-06"
END_DATE = "2026-12-08"


def model_b_long(m: dict) -> bool:
    """Exact Stage 45 Model B (Fresh Trend): Stage 42 LONG + 4H EMA50/EMA200 sep <= 4.0%."""
    return s41.long_filter_b(m) and s41.long_filter_c(m, 1.5) and m["h4_ema50_200_sep_pct"] <= 4.0


def full_metrics(name: str, res: dict) -> dict:
    df = res["tdf"]
    base = s41.summarize_exp(name, res)
    costs = s43.split_costs(df)
    ydf = df.copy()
    ydf["year"] = pd.to_datetime(ydf["opened_at_utc"]).dt.year if len(df) else []
    is_df = ydf[ydf["year"] == 2025] if len(df) else df
    oos_df = ydf[ydf["year"] == 2026] if len(df) else df
    base.update({
        "overall_wr_pct": round(float((df["net_pnl"] > 0).mean() * 100.0), 2) if len(df) else 0.0,
        "overall_gross_pnl": round(float(df["gross_pnl"].sum()), 2) if len(df) else 0.0,
        "overall_avg_r": round(float(df["realized_r"].mean()), 3) if len(df) else 0.0,
        "short_wr_pct": round(float((df[df["side"] == "SHORT"]["net_pnl"] > 0).mean() * 100.0), 2) if len(df[df["side"] == "SHORT"]) else 0.0,
        "short_pf": s41.summarize_exp(name, {"tdf": df[df["side"] == "SHORT"].assign(side="LONG"), "max_dd_pct": 0.0})["long_pf"] if len(df[df["side"] == "SHORT"]) else 0.0,
        "cont_IS_2025_trades": len(is_df),
        "cont_IS_2025_net": round(float(is_df["net_pnl"].sum()), 2) if len(is_df) else 0.0,
        "cont_OOS_2026_trades": len(oos_df),
        "cont_OOS_2026_net": round(float(oos_df["net_pnl"].sum()), 2) if len(oos_df) else 0.0,
        **costs,
    })
    return base


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    h1 = s44.load_btc_1h()
    h4 = market_data.resample_1h_to_4h(h1)
    h4["ts_sec"] = h4["time"].astype(float) / 1000.0
    sigs, meta = s43.build_rich_features(h1, h4)

    runs = {
        "A_SHORT_Only": s41.run_sim(h1, sigs, meta, s41.long_filter_a, "A_SHORT_Only", rr=3.0, be_r=None, sides=("SHORT",)),
        "B_ModelB_LONG_plus_SHORT": s41.run_sim(h1, sigs, meta, model_b_long, "B_ModelB_LONG_plus_SHORT", rr=3.0, be_r=None, sides=("LONG", "SHORT")),
        "C_ModelB_LONG_Standalone": s41.run_sim(h1, sigs, meta, model_b_long, "C_ModelB_LONG_Standalone", rr=3.0, be_r=None, sides=("LONG",)),
    }

    comp_rows = [full_metrics(k, v) for k, v in runs.items()]
    comp_df = pd.DataFrame(comp_rows)
    comp_df.to_csv(os.path.join(OUT_DIR, "stage46_comparison.csv"), index=False)

    tdf_all = pd.concat([v["tdf"] for v in runs.values()], ignore_index=True)
    tdf_all.to_csv(os.path.join(OUT_DIR, "stage46_trades.csv"), index=False)

    # Signal blocking check: compare standalone A SHORT vs B SHORT, and standalone C LONG vs B LONG
    a_sh_ts = set(runs["A_SHORT_Only"]["tdf"]["opened_at_utc"])
    b_sh_ts = set(runs["B_ModelB_LONG_plus_SHORT"]["tdf"].query("side == 'SHORT'")["opened_at_utc"])
    c_lg_ts = set(runs["C_ModelB_LONG_Standalone"]["tdf"]["opened_at_utc"])
    b_lg_ts = set(runs["B_ModelB_LONG_plus_SHORT"]["tdf"].query("side == 'LONG'")["opened_at_utc"])

    short_blocked_by_long = runs["A_SHORT_Only"]["tdf"][runs["A_SHORT_Only"]["tdf"]["opened_at_utc"].isin(a_sh_ts - b_sh_ts)][["opened_at_utc", "closed_at_utc", "net_pnl"]].to_dict(orient="records")
    long_blocked_by_short = runs["C_ModelB_LONG_Standalone"]["tdf"][runs["C_ModelB_LONG_Standalone"]["tdf"]["opened_at_utc"].isin(c_lg_ts - b_lg_ts)][["opened_at_utc", "closed_at_utc", "net_pnl"]].to_dict(orient="records")

    # Losing trade analysis for B
    b_losers = runs["B_ModelB_LONG_plus_SHORT"]["tdf"].query("net_pnl <= 0")
    loss_df = b_losers.groupby(["side", "loss_category"], as_index=False).agg(
        losses=("net_pnl", "count"), net_loss=("net_pnl", "sum"), avg_hold_hrs=("hold_hrs", "mean"), avg_mfe_r=("mfe_r", "mean")
    )
    loss_df.to_csv(os.path.join(OUT_DIR, "stage46_losing_trades_summary.csv"), index=False)

    # Walk-forward (4 folds)
    wf_windows = [
        ("WF1 (2025-05-06..2025-09-30)", "2025-05-06", "2025-09-30"),
        ("WF2 (2025-10-01..2026-02-28)", "2025-10-01", "2026-02-28"),
        ("WF3 (2026-03-01..2026-07-31)", "2026-03-01", "2026-07-31"),
        ("WF4 (2026-08-01..2026-12-08)", "2026-08-01", "2026-12-08"),
    ]
    wf_rows = []
    for wlbl, sd, ed in wf_windows:
        for cname, lfn, sides in [("A_SHORT_Only", s41.long_filter_a, ("SHORT",)), ("B_ModelB_LONG_plus_SHORT", model_b_long, ("LONG", "SHORT")), ("C_ModelB_LONG_Standalone", model_b_long, ("LONG",))]:
            rw = s41.run_sim(h1, sigs, meta, lfn, cname, rr=3.0, be_r=None, start_date=sd, end_date=ed, sides=sides)
            wf_rows.append({"window": wlbl, **full_metrics(cname, rw)})
    wf_df = pd.DataFrame(wf_rows)
    wf_df.to_csv(os.path.join(OUT_DIR, "stage46_walkforward.csv"), index=False)

    # Cost sensitivity (1.0x, 1.5x, 2.0x)
    cs_rows = []
    fee_old, slip_old, fund_old = s44.FEE_PCT, s44.SLIP_PCT, s44.FUND_PCT
    for cname, lfn, sides in [("A_SHORT_Only", s41.long_filter_a, ("SHORT",)), ("B_ModelB_LONG_plus_SHORT", model_b_long, ("LONG", "SHORT")), ("C_ModelB_LONG_Standalone", model_b_long, ("LONG",))]:
        for mult in [1.0, 1.5, 2.0]:
            s44.FEE_PCT, s44.SLIP_PCT, s44.FUND_PCT = fee_old * mult, slip_old * mult, fund_old * mult
            rc = s41.run_sim(h1, sigs, meta, lfn, cname, rr=3.0, be_r=None, sides=sides)
            cs_rows.append({"cost_mult": mult, "cost_status": "ESTIMATED", **full_metrics(cname, rc)})
    s44.FEE_PCT, s44.SLIP_PCT, s44.FUND_PCT = fee_old, slip_old, fund_old
    cs_df = pd.DataFrame(cs_rows)
    cs_df.to_csv(os.path.join(OUT_DIR, "stage46_cost_sensitivity.csv"), index=False)

    # Monthly & Weekly
    tdf_all.groupby(["experiment", "month", "side"], as_index=False).agg(trades=("net_pnl", "count"), wins=("net_pnl", lambda s: int((s > 0).sum())), net_pnl=("net_pnl", "sum")).to_csv(os.path.join(OUT_DIR, "stage46_monthly.csv"), index=False)
    tdf_all.groupby(["experiment", "week"], as_index=False).agg(trades=("net_pnl", "count"), net_pnl=("net_pnl", "sum")).to_csv(os.path.join(OUT_DIR, "stage46_weekly.csv"), index=False)

    # Chart
    fig, axes = plt.subplots(2, 1, figsize=(11, 7.2), sharex=True)
    for cname, col in [("A_SHORT_Only", "#16a34a"), ("B_ModelB_LONG_plus_SHORT", "#0f172a"), ("C_ModelB_LONG_Standalone", "#2563eb")]:
        eqd = runs[cname]["eq_df"]
        dt = pd.to_datetime(eqd["ts"], unit="s", utc=True)
        srow = [x for x in comp_rows if x["experiment"] == cname][0]
        axes[0].plot(dt, eqd["equity"], label=f"{cname} ({srow['overall_net_pnl']:+.2f}, PF {srow['overall_pf']}, DD {srow['max_dd_pct']}%)", color=col, linewidth=1.6)
        axes[1].plot(dt, -eqd["dd_pct"], label=cname, color=col, linewidth=1.2)
    axes[0].axhline(INIT_CAP, color="#64748b", linestyle="--", linewidth=0.9)
    axes[0].set_title("Stage 46: LONG Model B + Original SHORT vs. Benchmarks")
    axes[0].set_ylabel("Equity (USDT)")
    axes[0].legend(fontsize=8.5)
    axes[0].grid(alpha=0.3)
    axes[1].set_ylabel("Drawdown (%)")
    axes[1].grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "stage46_equity_and_drawdown.png"), dpi=140)
    plt.close()

    with open(os.path.join(OUT_DIR, "stage46_summary.json"), "w") as f:
        json.dump({
            "comparison": comp_rows,
            "short_blocked_by_long": short_blocked_by_long,
            "long_blocked_by_short": long_blocked_by_short,
            "walkforward": wf_rows,
            "cost_sensitivity": cs_rows,
        }, f, indent=2)

    print("=== STAGE 46 COMPARISON ===")
    print(comp_df[["experiment", "overall_trades", "overall_wr_pct", "overall_gross_pnl", "overall_net_pnl", "overall_pf", "overall_avg_r", "max_dd_pct", "long_net_pnl", "short_net_pnl", "cont_IS_2025_net", "cont_OOS_2026_net", "base_fee_est", "gst_18pct_est", "slippage_est", "funding_est"]].to_string(index=False))
    print("\nSHORT blocked by LONG:", short_blocked_by_long)
    print("LONG blocked by SHORT:", long_blocked_by_short)
    print("\n=== WALK-FORWARD ===")
    print(wf_df[["window", "experiment", "overall_trades", "overall_net_pnl", "overall_pf", "max_dd_pct"]].to_string(index=False))
    print("\n=== COST SENSITIVITY ===")
    print(cs_df[["experiment", "cost_mult", "overall_net_pnl", "overall_pf", "max_dd_pct"]].to_string(index=False))


if __name__ == "__main__":
    main()
