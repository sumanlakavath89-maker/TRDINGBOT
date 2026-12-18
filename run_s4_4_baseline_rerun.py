"""Fresh Baseline Confirmation Rerun of Original S4.4 (BTC Futures, 1:3 RR, No Breakeven, Read-Only)."""
import json
import os
import sys
import pandas as pd

REPO = os.path.dirname(os.path.abspath(__file__))
ORIG_DIR = os.path.join(REPO, "backtest_results", "s4_4_regime_adaptive")
OUT_DIR = os.path.join(REPO, "backtest_results", "s4_4_baseline_rerun")
sys.path.insert(0, REPO)

import accounting
import market_data
import run_s4_4_regime_adaptive as s44


def open_pos_at_end(h1: pd.DataFrame, sigs: list, meta: dict, ck: str) -> dict | None:
    """Re-inspect the final bar to capture any open position and its unrealized PnL."""
    # Use Stage 40's open-position tracking helper or inspect directly via run_stage40_direction_adx
    import run_stage40_direction_adx as s40
    sides = ("LONG",) if ck == "B_Bullish_LONG_Pullback" else (("SHORT",) if ck == "C_Bearish_SHORT_Breakout" else ("LONG", "SHORT"))
    r = s40.run_s40(h1, sigs, meta, sides, (20.0, None), (20.0, None), ck, 1.0, log_signals=False)
    return r["open_end"]


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    h1 = s44.load_btc_1h()
    h4 = market_data.resample_1h_to_4h(h1)
    h4["ts_sec"] = h4["time"].astype(float) / 1000.0
    sigs, meta = s44.precompute(h1, h4)

    configs = ["B_Bullish_LONG_Pullback", "C_Bearish_SHORT_Breakout", "D_Adaptive_Combined"]
    runs, sum_rows, all_tr = {}, [], []
    for ck in configs:
        r = s44.run_config(h1, sigs, meta, ck, 1.0, log_signals=True)
        runs[ck] = r
        sum_rows.append(s44.summarize(ck, r))
        if len(r["tdf"]):
            all_tr.append(r["tdf"])

    # Also add LONG/SHORT slices of D_Adaptive_Combined
    d_tdf = runs["D_Adaptive_Combined"]["tdf"]
    for side in ["LONG", "SHORT"]:
        sub = d_tdf[d_tdf["side"] == side]
        w, l = sub[sub["net_pnl"] > 0], sub[sub["net_pnl"] <= 0]
        ws, ls = float(w["net_pnl"].sum()), abs(float(l["net_pnl"].sum()))
        sum_rows.append({
            "config": f"D_{side}_slice",
            "trades": len(sub), "longs": len(sub) if side == "LONG" else 0, "shorts": len(sub) if side == "SHORT" else 0,
            "wins": len(w), "losses": len(l), "win_rate_pct": round(len(w) / len(sub) * 100.0, 2) if len(sub) else 0.0,
            "gross_pnl": round(float(sub["gross_pnl"].sum()), 2), "fees": round(float(sub["fees"].sum()), 2),
            "slippage": round(float(sub["slippage"].sum()), 2), "funding": round(float(sub["funding"].sum()), 2),
            "net_pnl": round(float(sub["net_pnl"].sum()), 2), "pf": round(ws / ls, 3) if ls > 0 else 0.0,
            "expectancy": round(float(sub["net_pnl"].mean()), 2) if len(sub) else 0.0,
            "avg_r": round(float(sub["realized_r"].mean()), 3) if len(sub) else 0.0,
            "avg_hold_hrs": round(float(sub["hold_hrs"].mean()), 1) if len(sub) else 0.0,
            "max_dd_pct": None, "avg_mae_r": round(float(sub["mae_r"].mean()), 3) if len(sub) else 0.0,
            "avg_mfe_r": round(float(sub["mfe_r"].mean()), 3) if len(sub) else 0.0,
        })

    tdf_all = pd.concat(all_tr, ignore_index=True)
    tdf_all.to_csv(os.path.join(OUT_DIR, "s4_4_rerun_trades.csv"), index=False)
    pd.DataFrame(sum_rows).to_csv(os.path.join(OUT_DIR, "s4_4_rerun_summary.csv"), index=False)

    mo_df = d_tdf.groupby("month", as_index=False).agg(
        trades=("trade_id", "count"), wins=("net_pnl", lambda s: int((s > 0).sum())),
        gross_pnl=("gross_pnl", "sum"), funding=("funding", "sum"), net_pnl=("net_pnl", "sum")
    )
    mo_df.to_csv(os.path.join(OUT_DIR, "s4_4_rerun_monthly.csv"), index=False)

    wf_windows = [
        ("WF1 (2025-05-06..2025-09-30)", "2025-05-06", "2025-09-30"),
        ("WF2 (2025-10-01..2026-02-28)", "2025-10-01", "2026-02-28"),
        ("WF3 (2026-03-01..2026-07-31)", "2026-03-01", "2026-07-31"),
        ("WF4 (2026-08-01..2026-12-08)", "2026-08-01", "2026-12-08"),
    ]
    wf_rows = []
    for wlbl, sd, ed in wf_windows:
        rw = s44.run_config(h1, sigs, meta, "D_Adaptive_Combined", 1.0, sd, ed)
        wf_rows.append({"window": wlbl, **s44.summarize("D_Adaptive_Combined", rw)})
    pd.DataFrame(wf_rows).to_csv(os.path.join(OUT_DIR, "s4_4_rerun_walkforward.csv"), index=False)

    cs_rows = []
    for mult in [1.0, 1.5, 2.0]:
        rc = s44.run_config(h1, sigs, meta, "D_Adaptive_Combined", mult)
        cs_rows.append({"cost_mult": mult, "cost_status": "ESTIMATED", **s44.summarize("D_Adaptive_Combined", rc)})
    pd.DataFrame(cs_rows).to_csv(os.path.join(OUT_DIR, "s4_4_rerun_cost_sensitivity.csv"), index=False)

    open_ends = [x for x in [open_pos_at_end(h1, sigs, meta, ck) for ck in configs] if x is not None]

    # Exact trade-by-trade comparison against original S4.4
    orig_tdf = pd.read_csv(os.path.join(ORIG_DIR, "s4_4_trade_forensics.csv"))
    orig_d = orig_tdf[orig_tdf["config"] == "D_Adaptive_Combined"].reset_index(drop=True)
    new_d = d_tdf.reset_index(drop=True)
    exact_match = (
        len(orig_d) == len(new_d)
        and (orig_d["opened_at_utc"] == new_d["opened_at_utc"]).all()
        and (orig_d["closed_at_utc"] == new_d["closed_at_utc"]).all()
        and (orig_d["side"] == new_d["side"]).all()
        and (orig_d["net_pnl"] == new_d["net_pnl"]).all()
    )

    with open(os.path.join(OUT_DIR, "s4_4_rerun_summary.json"), "w") as f:
        json.dump({
            "summary": sum_rows,
            "walkforward": wf_rows,
            "cost_sensitivity": cs_rows,
            "open_positions_at_end": open_ends,
            "exact_trade_match_vs_orig_s4_4": bool(exact_match),
        }, f, indent=2)

    print("=== FRESH S4.4 RERUN SUMMARY ===")
    print(pd.DataFrame(sum_rows)[["config", "trades", "longs", "shorts", "wins", "win_rate_pct", "gross_pnl", "fees", "slippage", "funding", "net_pnl", "pf", "expectancy", "max_dd_pct"]].to_string(index=False))
    print("\n=== OPEN POSITIONS AT END ===")
    print(open_ends)
    print("\n=== WALK-FORWARD (D_Adaptive_Combined) ===")
    print(pd.DataFrame(wf_rows)[["window", "trades", "wins", "win_rate_pct", "net_pnl", "pf", "max_dd_pct"]].to_string(index=False))
    print("\n=== COST SENSITIVITY (D_Adaptive_Combined) ===")
    print(pd.DataFrame(cs_rows)[["cost_mult", "trades", "net_pnl", "pf", "max_dd_pct"]].to_string(index=False))
    print(f"\nEXACT TRADE-BY-TRADE MATCH VS ORIGINAL S4.4: {exact_match}")


if __name__ == "__main__":
    main()
