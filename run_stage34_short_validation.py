"""Stage 34 — S4 Futures SHORT-Side & Unseen 2025 Out-of-Sample Validation (Read-Only)."""
import json
import os
import sys
from zoneinfo import ZoneInfo
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.abspath(__file__))
SCRATCH = r"C:\Users\suman\.gemini\antigravity\brain\42c39624-1c39-4d5e-8526-136daf3ca924\scratch"
OUT_DIR = os.path.join(REPO, "backtest_results", "stage34_s4_short_validation")
sys.path.insert(0, REPO)

import market_data
import strategy
import run_stage33_s4_validation as r33

IST = ZoneInfo("Asia/Kolkata")
INIT_CAP = 20000.0


def _pf(s):
    w = float(s[s > 0].sum())
    l = abs(float(s[s < 0].sum()))
    return round(w / l, 3) if l > 0 else (99.0 if w > 0 else 0.0)


def run_period(pair, h1_raw, start_date, end_date, label):
    h1 = h1_raw.copy()
    h1["ts_sec"] = h1["time"].astype(float) / 1000.0
    h1["dt"] = pd.to_datetime(h1["ts_sec"], unit="s", utc=True)
    h4 = market_data.resample_1h_to_4h(h1)
    h4["ts_sec"] = h4["time"].astype(float) / 1000.0

    end_ts = pd.Timestamp(end_date, tz="UTC").timestamp() + 86399.0
    start_ts = pd.Timestamp(start_date, tz="UTC").timestamp()
    h1_in = h1[h1["ts_sec"] <= end_ts].iloc[:-1].reset_index(drop=True)
    h4_in = h4[h4["ts_sec"] <= end_ts].iloc[:-1].reset_index(drop=True)
    h4_ready = h4_in["ts_sec"].values + 10800.0

    sigs = [("NO_TRADE", None, "")] * len(h1_in)
    for i in range(60, len(h1_in)):
        bts = float(h1_in["ts_sec"].iloc[i])
        if bts < start_ts:
            continue
        h4_sl = h4_in[h4_ready <= bts]
        if len(h4_sl) >= 210:
            sigs[i] = strategy.evaluate(h4_sl, h1_in.iloc[max(0, i - 60) : i + 1])

    # Temporarily override r33.START_DATE for this run
    orig_sd = r33.START_DATE
    r33.START_DATE = start_date
    try:
        tdf, meta = r33.run_s4_futures_detailed(pair, h1_in, h4_in, sigs, tp_r=2.0, be_r=1.8, cost_mult=1.0)
    finally:
        r33.START_DATE = orig_sd

    if len(tdf) > 0:
        tdf["period_label"] = label
        tdf["stop_pct"] = (tdf["entry"] - (tdf["entry"] - tdf["mae_price"])).abs()  # placeholder; compute actual risk pct below
        tdf["total_cost"] = tdf["fees"] + tdf["slippage"] + tdf["funding"]
    return tdf, meta


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    df_2026_list, df_2025_list = [], []
    wk_rows, mo_rows = [], []

    fig, axes = plt.subplots(2, 2, figsize=(14, 9))
    for p_idx, pair in enumerate(("B-BTC_USDT", "B-ETH_USDT")):
        h1_26 = pd.read_csv(os.path.join(REPO, "data_cache", f"{pair}_1h.csv"))
        t26, m26 = run_period(pair, h1_26, "2026-01-11", "2026-12-08", "PRIMARY_2026")
        df_2026_list.append(t26)

        h1_25 = pd.read_csv(os.path.join(SCRATCH, f"{pair}_1h_2025_unseen.csv"))
        t25, m25 = run_period(pair, h1_25, "2025-05-06", "2025-12-08", "UNSEEN_2025")
        df_2025_list.append(t25)

        # Weekly & Monthly for Primary 2026
        for freq, lst in [("W-SUN", wk_rows), ("M", mo_rows)]:
            periods = pd.period_range("2026-01-11", "2026-12-08", freq=freq)
            tc = t26.copy()
            tc["period"] = pd.to_datetime(tc["closed_at"], unit="s", utc=True).dt.tz_convert(IST).dt.tz_localize(None).dt.to_period(freq)
            eq_r = INIT_CAP
            for p in periods:
                g = tc[tc["period"] == p]
                net = float(g["pnl"].sum()) if len(g) else 0.0
                sh_net = float(g[g["side"] == "SHORT"]["pnl"].sum()) if len(g) else 0.0
                lg_net = float(g[g["side"] == "LONG"]["pnl"].sum()) if len(g) else 0.0
                lst.append({
                    "pair": pair, "period": str(p), "trades": len(g),
                    "short_net": round(sh_net, 2), "long_net": round(lg_net, 2),
                    "net_pnl": round(net, 2), "return_pct": round(net / eq_r * 100.0, 4),
                })
                eq_r += net

        # Plot 2026 vs Unseen 2025 SHORT vs LONG
        for col_idx, (df_p, ttl) in enumerate([(t26, f"{pair} Primary 2026"), (t25, f"{pair} Unseen 2025")]):
            ax = axes[p_idx, col_idx]
            for side, col in [("SHORT", "#10b981"), ("LONG", "#ef4444")]:
                sub = df_p[df_p["side"] == side]
                if len(sub) > 0:
                    ax.plot(pd.to_datetime(sub["closed_at"], unit="s", utc=True), sub["pnl"].cumsum(), label=f"{side} ({sub['pnl'].sum():+.0f}, n={len(sub)})", color=col, lw=1.5)
            ax.axhline(0, color="gray", ls="--", lw=0.8)
            ax.set_title(f"{ttl} — SHORT vs LONG Cum PnL")
            ax.legend(fontsize=8); ax.grid(True, alpha=0.3)

    fig.tight_layout()
    fig.savefig(os.path.join(OUT_DIR, "stage34_equity_and_short_comparison.png"), dpi=135)
    plt.close(fig)

    t26_all = pd.concat(df_2026_list, ignore_index=True)
    t25_all = pd.concat(df_2025_list, ignore_index=True)
    both = pd.concat([t26_all, t25_all], ignore_index=True)

    t26_all.to_csv(os.path.join(OUT_DIR, "stage34_2026_trades.csv"), index=False)
    t25_all.to_csv(os.path.join(OUT_DIR, "stage34_2025_unseen_trades.csv"), index=False)
    pd.DataFrame(wk_rows).to_csv(os.path.join(OUT_DIR, "stage34_weekly.csv"), index=False)
    pd.DataFrame(mo_rows).to_csv(os.path.join(OUT_DIR, "stage34_monthly.csv"), index=False)

    ls_sum = r33.group_stats(both, ["period_label", "pair", "side"])
    et_sum = r33.group_stats(both, ["period_label", "pair", "entry_type"])
    reg_sum = r33.group_stats(both, ["period_label", "pair", "trend_regime", "side"])
    tot_sum = r33.group_stats(both, ["period_label", "pair"])

    ls_sum.to_csv(os.path.join(OUT_DIR, "stage34_short_vs_long.csv"), index=False)
    et_sum.to_csv(os.path.join(OUT_DIR, "stage34_entry_type_validation.csv"), index=False)
    reg_sum.to_csv(os.path.join(OUT_DIR, "stage34_regime_forensics.csv"), index=False)
    tot_sum.to_csv(os.path.join(OUT_DIR, "stage34_unseen_2025_summary.csv"), index=False)

    with open(os.path.join(OUT_DIR, "stage34_summary.json"), "w", encoding="utf-8") as f:
        json.dump({
            "overall": tot_sum.to_dict(orient="records"),
            "long_vs_short": ls_sum.to_dict(orient="records"),
            "entry_types": et_sum.to_dict(orient="records"),
            "regimes": reg_sum.to_dict(orient="records"),
        }, f, indent=2)

    print("Saved Stage 34 deliverables to:", OUT_DIR)
    print("\n=== OVERALL: PRIMARY 2026 vs UNSEEN 2025 ===")
    print(tot_sum[["period_label", "pair", "trades", "win_rate_pct", "gross_pnl", "fees", "slippage", "funding", "net_pnl", "profit_factor", "max_dd_pct"]].to_string(index=False))
    print("\n=== LONG vs SHORT: PRIMARY 2026 vs UNSEEN 2025 ===")
    print(ls_sum[["period_label", "pair", "side", "trades", "win_rate_pct", "net_pnl", "profit_factor", "expectancy", "avg_mae_r", "avg_mfe_r"]].to_string(index=False))
    print("\n=== ENTRY TYPE: PRIMARY 2026 vs UNSEEN 2025 ===")
    print(et_sum[["period_label", "pair", "entry_type", "trades", "win_rate_pct", "net_pnl", "profit_factor", "expectancy"]].to_string(index=False))
    print("\n=== REGIME x DIRECTION: PRIMARY 2026 vs UNSEEN 2025 ===")
    print(reg_sum[["period_label", "pair", "trend_regime", "side", "trades", "win_rate_pct", "net_pnl", "profit_factor"]].to_string(index=False))


if __name__ == "__main__":
    main()
