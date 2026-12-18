"""Stage 42 — Experiment F (ADX Momentum + EMA20 Ext <= 1.5 ATR) with Original S4.4 1:3 No-BE Exit Rules."""
import json
import os
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

REPO = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(REPO, "backtest_results", "stage42_exp_f_1to3_nobe")
sys.path.insert(0, REPO)

import market_data
import run_s4_4_regime_adaptive as s44
import run_stage41_exhausted_trend as s41


def long_filter_f(m: dict) -> bool:
    return s41.long_filter_b(m) and s41.long_filter_c(m, 1.5)


def side_stats(df: pd.DataFrame, side: str) -> dict:
    sub = df[df["side"] == side]
    if len(sub) == 0:
        return {"trades": 0, "wins": 0, "losses": 0, "wr_pct": 0.0, "gross_pnl": 0.0, "fees": 0.0, "slippage": 0.0, "funding": 0.0, "net_pnl": 0.0, "pf": 0.0}
    w, l = sub[sub["net_pnl"] > 0], sub[sub["net_pnl"] <= 0]
    ws, ls = float(w["net_pnl"].sum()), abs(float(l["net_pnl"].sum()))
    return {
        "trades": len(sub),
        "wins": len(w),
        "losses": len(l),
        "wr_pct": round(len(w) / len(sub) * 100.0, 2),
        "gross_pnl": round(float(sub["gross_pnl"].sum()), 2),
        "fees": round(float(sub["fees"].sum()), 2),
        "slippage": round(float(sub["slippage"].sum()), 2),
        "funding": round(float(sub["funding"].sum()), 2),
        "net_pnl": round(float(sub["net_pnl"].sum()), 2),
        "pf": round(ws / ls, 3) if ls > 0 else (99.0 if ws > 0 else 0.0),
    }


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    h1 = s44.load_btc_1h()
    h4 = market_data.resample_1h_to_4h(h1)
    h4["ts_sec"] = h4["time"].astype(float) / 1000.0
    sigs, meta = s41.build_features(h1, h4)

    configs = [
        ("Orig_S4_4_1to3_NoBE", s41.long_filter_a, 3.0, None),
        ("S41_ExpF_1to2_BE18", long_filter_f, 2.0, 1.8),
        ("S42_ExpF_1to3_NoBE", long_filter_f, 3.0, None),
    ]

    runs, comp_rows, all_tr = {}, [], []
    for cname, lfn, rr, ber in configs:
        r = s41.run_sim(h1, sigs, meta, lfn, cname, rr=rr, be_r=ber)
        runs[cname] = r
        row = s41.summarize_exp(cname, r)
        row["long_fees"] = side_stats(r["tdf"], "LONG")["fees"]
        row["long_slip"] = side_stats(r["tdf"], "LONG")["slippage"]
        row["long_fund"] = side_stats(r["tdf"], "LONG")["funding"]
        row["short_wr_pct"] = side_stats(r["tdf"], "SHORT")["wr_pct"]
        row["short_pf"] = side_stats(r["tdf"], "SHORT")["pf"]
        row["short_fees"] = side_stats(r["tdf"], "SHORT")["fees"]
        row["short_slip"] = side_stats(r["tdf"], "SHORT")["slippage"]
        row["short_fund"] = side_stats(r["tdf"], "SHORT")["funding"]
        comp_rows.append(row)
        all_tr.append(r["tdf"])

    comp_df = pd.DataFrame(comp_rows)
    comp_df.to_csv(os.path.join(OUT_DIR, "stage42_comparison.csv"), index=False)
    tdf_all = pd.concat(all_tr, ignore_index=True)
    tdf_all.to_csv(os.path.join(OUT_DIR, "stage42_trades.csv"), index=False)

    # Verify SHORT trades vs Original S4.4
    orig_s = runs["Orig_S4_4_1to3_NoBE"]["tdf"]
    orig_s = orig_s[orig_s["side"] == "SHORT"].reset_index(drop=True)
    s42_s = runs["S42_ExpF_1to3_NoBE"]["tdf"]
    s42_s = s42_s[s42_s["side"] == "SHORT"].reset_index(drop=True)
    short_exact = len(orig_s) == len(s42_s) and (orig_s["opened_at_utc"] == s42_s["opened_at_utc"]).all()

    # Standalone SHORT check (must be 100% identical)
    sh_orig = s41.run_sim(h1, sigs, meta, s41.long_filter_a, "Standalone_SHORT", rr=3.0, be_r=None, sides=("SHORT",))
    sh_s42 = s41.run_sim(h1, sigs, meta, long_filter_f, "Standalone_SHORT_S42", rr=3.0, be_r=None, sides=("SHORT",))
    standalone_short_exact = (
        len(sh_orig["tdf"]) == len(sh_s42["tdf"])
        and (sh_orig["tdf"]["opened_at_utc"] == sh_s42["tdf"]["opened_at_utc"]).all()
        and (sh_orig["tdf"]["net_pnl"] == sh_s42["tdf"]["net_pnl"]).all()
    )

    # IS (2025) vs OOS (2026) & 4-fold walk-forward
    wf_windows = [
        ("IS_2025 (2025-05-06..2025-12-31)", "2025-05-06", "2025-12-31"),
        ("OOS_2026 (2026-01-01..2026-12-08)", "2026-01-01", "2026-12-08"),
        ("WF1 (2025-05-06..2025-09-30)", "2025-05-06", "2025-09-30"),
        ("WF2 (2025-10-01..2026-02-28)", "2025-10-01", "2026-02-28"),
        ("WF3 (2026-03-01..2026-07-31)", "2026-03-01", "2026-07-31"),
        ("WF4 (2026-08-01..2026-12-08)", "2026-08-01", "2026-12-08"),
    ]
    wf_rows = []
    for wlbl, sd, ed in wf_windows:
        for cname, lfn, rr, ber in configs:
            rw = s41.run_sim(h1, sigs, meta, lfn, cname, rr=rr, be_r=ber, start_date=sd, end_date=ed)
            wf_rows.append({"window": wlbl, **s41.summarize_exp(cname, rw)})
    wf_df = pd.DataFrame(wf_rows)
    wf_df.to_csv(os.path.join(OUT_DIR, "stage42_walkforward.csv"), index=False)

    # Monthly & Weekly for S42
    s42_t = runs["S42_ExpF_1to3_NoBE"]["tdf"]
    s42_t.groupby(["month", "side"], as_index=False).agg(trades=("net_pnl", "count"), wins=("net_pnl", lambda s: int((s > 0).sum())), net_pnl=("net_pnl", "sum")).to_csv(
        os.path.join(OUT_DIR, "stage42_monthly.csv"), index=False
    )
    s42_t.groupby(["week"], as_index=False).agg(trades=("net_pnl", "count"), net_pnl=("net_pnl", "sum")).to_csv(
        os.path.join(OUT_DIR, "stage42_weekly.csv"), index=False
    )

    # Chart
    fig, axes = plt.subplots(2, 1, figsize=(11, 7.2), sharex=True)
    for cname, col in [("Orig_S4_4_1to3_NoBE", "#0f172a"), ("S41_ExpF_1to2_BE18", "#f59e0b"), ("S42_ExpF_1to3_NoBE", "#16a34a")]:
        eqd = runs[cname]["eq_df"]
        dt = pd.to_datetime(eqd["ts"], unit="s", utc=True)
        srow = [x for x in comp_rows if x["experiment"] == cname][0]
        axes[0].plot(dt, eqd["equity"], label=f"{cname} ({srow['overall_net_pnl']:+.2f}, DD {srow['max_dd_pct']}%)", color=col, linewidth=1.6)
        axes[1].plot(dt, -eqd["dd_pct"], label=cname, color=col, linewidth=1.2)
    axes[0].axhline(20000.0, color="#64748b", linestyle="--", linewidth=0.9)
    axes[0].set_title("Stage 42: Exp F (1:3 No-BE) vs. Original S4.4 & Stage 41 Exp F (1:2 BE18)")
    axes[0].set_ylabel("Equity (USDT)")
    axes[0].legend(fontsize=8.5)
    axes[0].grid(alpha=0.3)
    axes[1].set_ylabel("Drawdown (%)")
    axes[1].grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "stage42_equity_and_drawdown.png"), dpi=140)
    plt.close()

    with open(os.path.join(OUT_DIR, "stage42_summary.json"), "w") as f:
        json.dump({
            "comparison": comp_rows,
            "walkforward": wf_rows,
            "shared_short_exact_match": bool(short_exact),
            "standalone_short_exact_match": bool(standalone_short_exact),
        }, f, indent=2)

    print("=== STAGE 42 COMPARISON ===")
    print(comp_df[["experiment", "long_trades", "long_wr_pct", "long_net_pnl", "long_pf", "exhausted_cnt", "exhausted_abs_loss", "short_trades", "short_wr_pct", "short_net_pnl", "short_pf", "overall_net_pnl", "overall_pf", "max_dd_pct"]].to_string(index=False))
    print(f"\nShared-portfolio SHORT exact match vs S4.4: {short_exact} (Orig={len(orig_s)}, S42={len(s42_s)})")
    print(f"Standalone SHORT exact match vs S4.4: {standalone_short_exact}")
    print("\n=== IS / OOS & WALK-FORWARD ===")
    print(wf_df[["window", "experiment", "long_trades", "long_net_pnl", "short_net_pnl", "overall_net_pnl", "overall_pf", "max_dd_pct"]].to_string(index=False))


if __name__ == "__main__":
    main()
