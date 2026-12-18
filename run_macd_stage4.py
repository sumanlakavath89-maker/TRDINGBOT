"""Stage 4 — Exp D1 SHORT-Only MACD Robustness and Out-of-Sample Validation."""
import json
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import market_data
import backtester_macd_exp as bmacd
import backtester_macd_stage3 as s3

OUT_DIR = os.path.join("backtest_results", "macd_stage4")
STAGE3_D1_CSV = os.path.join("backtest_results", "macd_stage3", "exp_d1_short_vol_sltp.csv")
CACHE_15M = os.path.join("data_cache", "B-BTC_USDT_15m.csv")
CACHE_1H = os.path.join("data_cache", "B-BTC_USDT_1h.csv")

TRAIN_END = pd.Timestamp("2026-05-31 23:59:59+00:00").timestamp()
VAL_END = pd.Timestamp("2026-08-31 23:59:59+00:00").timestamp()


def _bootstrap_ci(vals: np.ndarray, n_boot: int = 2000, seed: int = 42) -> dict:
    if len(vals) < 2:
        return {"exp_ci": [0.0, 0.0], "pf_ci": [0.0, 0.0]}
    rng = np.random.default_rng(seed)
    exp_samples = []
    pf_samples = []
    for _ in range(n_boot):
        s = rng.choice(vals, size=len(vals), replace=True)
        exp_samples.append(float(np.mean(s)))
        pos = float(np.sum(s[s > 0]))
        neg = abs(float(np.sum(s[s <= 0])))
        pf_samples.append((pos / neg) if neg > 0 else 999.0)
    return {
        "exp_ci": [round(float(np.percentile(exp_samples, 2.5)), 2), round(float(np.percentile(exp_samples, 97.5)), 2)],
        "pf_ci": [round(float(np.percentile(pf_samples, 2.5)), 3), round(float(np.percentile(pf_samples, 97.5)), 3)],
    }


def _consec_and_recovery(tdf: pd.DataFrame) -> dict:
    if tdf.empty:
        return {"max_consec_losses": 0, "max_consec_wins": 0, "max_dd_recovery_days": 0.0}
    max_cl, cur_cl, max_cw, cur_cw = 0, 0, 0, 0
    for pnl in tdf["net_pnl"].values:
        if pnl <= 0:
            cur_cl += 1
            cur_cw = 0
            max_cl = max(max_cl, cur_cl)
        else:
            cur_cw += 1
            cur_cl = 0
            max_cw = max(max_cw, cur_cw)

    # Longest time spent below peak equity
    eq = tdf["equity_after"].values
    ts = tdf["exit_ts"].values
    peak = 20000.0
    peak_ts = ts[0]
    max_rec_days = 0.0
    for e, t in zip(eq, ts):
        if e >= peak:
            max_rec_days = max(max_rec_days, (t - peak_ts) / 86400.0)
            peak = e
            peak_ts = t
    max_rec_days = max(max_rec_days, (ts[-1] - peak_ts) / 86400.0)
    return {
        "max_consec_losses": int(max_cl),
        "max_consec_wins": int(max_cw),
        "max_dd_recovery_days": round(float(max_rec_days), 1),
    }


def _run_d1(df15, h4_df, fee_pct=bmacd.DEFAULT_FEE_PCT, slip_pct=bmacd.DEFAULT_SLIPPAGE_PCT, fund_pct=bmacd.DEFAULT_FUNDING_PCT, q=0.33):
    return s3.run_stage3_backtest(
        df15, h4_df,
        allow_long=False,
        allow_short=True,
        use_schedule=True,
        use_vol_filter=True,
        use_opposite_macd_exit=False,
        atr_quantile=q,
        fee_pct=fee_pct,
        slippage_pct=slip_pct,
        funding_rate_pct=fund_pct,
    )


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    df15 = pd.read_csv(CACHE_15M)
    df1h = pd.read_csv(CACHE_1H)
    h4_df = market_data.resample_1h_to_4h(df1h)

    # 1. Exact reproduction of Stage 3 Exp D1
    d1 = _run_d1(df15, h4_df)
    tdf = d1["trades_df"].copy()
    orig_d1 = pd.read_csv(STAGE3_D1_CSV)
    reproduced = (len(tdf) == len(orig_d1)) and abs(float(tdf["net_pnl"].sum()) - float(orig_d1["net_pnl"].sum())) < 0.01

    # 2. Untouched OOS trades (>= 2026-09-01)
    oos_df = tdf[tdf["entry_ts"] > VAL_END].copy()
    oos_df.to_csv(os.path.join(OUT_DIR, "stage4_oos_trades.csv"), index=False)

    # 3. Monthly and Weekly performance
    tdf["month"] = pd.to_datetime(tdf["exit_ts"], unit="s", utc=True).dt.strftime("%Y-%m")
    tdf["week"] = pd.to_datetime(tdf["exit_ts"], unit="s", utc=True).dt.to_period("W-SUN").astype(str)
    monthly = tdf.groupby("month", as_index=False).agg(
        trades=("trade_id", "count"),
        wins=("net_pnl", lambda s: int((s > 0).sum())),
        gross_pnl=("gross_pnl", "sum"),
        fees=("fees", "sum"),
        slippage=("slippage", "sum"),
        funding=("funding", "sum"),
        net_pnl=("net_pnl", "sum"),
    )
    monthly.to_csv(os.path.join(OUT_DIR, "stage4_monthly.csv"), index=False)

    weekly = tdf.groupby("week", as_index=False).agg(
        trades=("trade_id", "count"),
        wins=("net_pnl", lambda s: int((s > 0).sum())),
        gross_pnl=("gross_pnl", "sum"),
        net_pnl=("net_pnl", "sum"),
    )
    weekly.to_csv(os.path.join(OUT_DIR, "stage4_weekly.csv"), index=False)

    # 4. Cost sensitivity (fee & slippage multipliers, ESTIMATED)
    cost_rows = []
    for label, mult in [("Zero Cost (0x)", 0.0), ("Half Cost (0.5x)", 0.5), ("Baseline (1.0x EST.)", 1.0), ("Stressed (1.5x EST.)", 1.5), ("Severe (2.0x EST.)", 2.0)]:
        r = _run_d1(df15, h4_df, fee_pct=bmacd.DEFAULT_FEE_PCT * mult, slip_pct=bmacd.DEFAULT_SLIPPAGE_PCT * mult)
        st_oos = r["trades_df"][r["trades_df"]["entry_ts"] > VAL_END]
        cost_rows.append({
            "scenario": label,
            "trades": r["total_trades"],
            "net_pnl": r["net_pnl"],
            "pf": r["profit_factor"],
            "max_dd_pct": r["max_drawdown_pct"],
            "oos_net_pnl": round(float(st_oos["net_pnl"].sum()), 2) if len(st_oos) else 0.0,
        })
    pd.DataFrame(cost_rows).to_csv(os.path.join(OUT_DIR, "stage4_cost_sensitivity.csv"), index=False)

    # 5. Funding sensitivity (0x, 1x, 2x, 3x)
    fund_rows = []
    for label, fm in [("0x Funding", 0.0), ("1x Funding (0.01%/8h EST.)", 1.0), ("2x Funding (0.02%/8h EST.)", 2.0), ("3x Funding (0.03%/8h EST.)", 3.0)]:
        r = _run_d1(df15, h4_df, fund_pct=bmacd.DEFAULT_FUNDING_PCT * fm)
        fund_rows.append({"scenario": label, "funding_usdt": r["total_funding"], "net_pnl": r["net_pnl"], "pf": r["profit_factor"]})
    pd.DataFrame(fund_rows).to_csv(os.path.join(OUT_DIR, "stage4_funding_sensitivity.csv"), index=False)

    # 6. Predefined ATR percentile sensitivity (25, 33, 40)
    atr_rows = []
    for q in (0.25, 0.33, 0.40):
        r = _run_d1(df15, h4_df, q=q)
        sub = r["trades_df"]
        tr_net = float(sub.loc[sub["entry_ts"] <= TRAIN_END, "net_pnl"].sum())
        va_net = float(sub.loc[(sub["entry_ts"] > TRAIN_END) & (sub["entry_ts"] <= VAL_END), "net_pnl"].sum())
        oo_net = float(sub.loc[sub["entry_ts"] > VAL_END, "net_pnl"].sum())
        atr_rows.append({
            "atr_pct_quantile": int(q * 100),
            "trades": r["total_trades"],
            "vol_filtered": r["vol_filtered_count"],
            "win_rate_pct": r["win_rate_pct"],
            "net_pnl": r["net_pnl"],
            "pf": r["profit_factor"],
            "max_dd_pct": r["max_drawdown_pct"],
            "train_net": round(tr_net, 2),
            "val_net": round(va_net, 2),
            "oos_net": round(oo_net, 2),
        })
    pd.DataFrame(atr_rows).to_csv(os.path.join(OUT_DIR, "stage4_atr_quantile_sensitivity.csv"), index=False)

    # 7. Chronological 4-fold walk-forward
    t0, t1 = float(tdf["entry_ts"].min()), float(tdf["entry_ts"].max())
    edges = np.linspace(t0, t1 + 1.0, 5)
    wf_rows = []
    for k in range(4):
        sub = tdf[(tdf["entry_ts"] >= edges[k]) & (tdf["entry_ts"] < edges[k + 1])]
        w = sub[sub["net_pnl"] > 0]
        l = sub[sub["net_pnl"] <= 0]
        pf = float(w["net_pnl"].sum() / abs(l["net_pnl"].sum())) if abs(l["net_pnl"].sum()) > 0 else 999.0
        wf_rows.append({
            "fold": f"WF{k+1}",
            "start": str(pd.to_datetime(edges[k], unit="s", utc=True))[:10],
            "end": str(pd.to_datetime(edges[k + 1], unit="s", utc=True))[:10],
            "trades": int(len(sub)),
            "win_rate_pct": round(float((sub["net_pnl"] > 0).mean() * 100.0), 2) if len(sub) else 0.0,
            "net_pnl": round(float(sub["net_pnl"].sum()), 2),
            "pf": round(pf, 3),
        })
    pd.DataFrame(wf_rows).to_csv(os.path.join(OUT_DIR, "stage4_walkforward.csv"), index=False)

    # 8. Consecutive losses & recovery
    dd_stats = _consec_and_recovery(tdf)

    # 9. Concentration / outlier dependence
    sorted_wins = tdf.sort_values("net_pnl", ascending=False)
    tot_net = float(tdf["net_pnl"].sum())
    conc = {}
    for top_k in (1, 3, 5):
        rem = float(sorted_wins.iloc[top_k:]["net_pnl"].sum())
        conc[f"net_without_top_{top_k}"] = round(rem, 2)
        conc[f"top_{top_k}_share_pct"] = round((tot_net - rem) / tot_net * 100.0, 2) if tot_net > 0 else 0.0

    # 10. Bootstrap CIs
    ci_all = _bootstrap_ci(tdf["net_pnl"].values)
    ci_oos = _bootstrap_ci(oos_df["net_pnl"].values)

    # Chart
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11, 7), sharex=True)
    eq_df = d1["equity_curve"]
    dts = pd.to_datetime(eq_df["ts"], unit="s", utc=True)
    ax1.plot(dts, eq_df["equity"], color="#10B981", label=f"Exp D1 Equity ({d1['net_pnl']:+.2f} USDT)")
    ax1.axvline(pd.to_datetime(VAL_END, unit="s", utc=True), color="#F0B90B", linestyle="--", label="OOS Start (2026-09-01)")
    ax1.set_title("Stage 4 — Exp D1 SHORT-Only MACD Equity & Drawdown")
    ax1.set_ylabel("Equity (USDT)")
    ax1.grid(True, alpha=0.3)
    ax1.legend()
    ax2.plot(dts, -eq_df["drawdown_pct"], color="#EF4444", label=f"Max DD: {d1['max_drawdown_pct']:.2f}%")
    ax2.axvline(pd.to_datetime(VAL_END, unit="s", utc=True), color="#F0B90B", linestyle="--")
    ax2.set_ylabel("Drawdown (%)")
    ax2.grid(True, alpha=0.3)
    ax2.legend()
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "stage4_d1_robustness.png"), dpi=150)
    plt.close(fig)

    summary = {
        "reproduced_exact": reproduced,
        "overall": {k: v for k, v in d1.items() if k not in ("trades_df", "equity_curve")},
        "dd_and_recovery": dd_stats,
        "concentration": conc,
        "bootstrap_ci_all": ci_all,
        "bootstrap_ci_oos": ci_oos,
        "oos_count": int(len(oos_df)),
        "oos_net_pnl": round(float(oos_df["net_pnl"].sum()), 2),
        "oos_win_rate_pct": round(float((oos_df["net_pnl"] > 0).mean() * 100.0), 2) if len(oos_df) else 0.0,
        "cost_sensitivity": cost_rows,
        "funding_sensitivity": fund_rows,
        "atr_quantile_sensitivity": atr_rows,
        "walk_forward": wf_rows,
        "verdict": "NEEDS MORE DATA",
    }
    with open(os.path.join(OUT_DIR, "stage4_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
