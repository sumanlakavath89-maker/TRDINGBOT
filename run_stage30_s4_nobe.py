"""Stage 30 — S4 Backtest Without Breakeven (3-Variant Comparison & P&L Graph)."""
import datetime
import json
import os
import sys
from zoneinfo import ZoneInfo
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

REPO = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, REPO)

import market_data
import strategy
import backtester_s4_exp as s4exp

IST = ZoneInfo("Asia/Kolkata")
START_DATE = "2026-01-11"
END_DATE = "2026-12-08"
INIT_CAP = 20000.0

COST_CFG = {
    "spot": {"fee": 0.59, "slip": 0.05, "fund": 0.0},
    "futures": {"fee": 0.059, "slip": 0.05, "fund": 0.01},
}

VARIANTS = [
    ("V1_S4_1to2_BE18", 2.0, 1.8, "1:2 RR (BE +1.8R)", "#1f77b4"),
    ("V2_S4_1to3_BE25", 3.0, 2.5, "1:3 RR (BE +2.5R)", "#ff7f0e"),
    ("V3_S4_1to3_NoBE", 3.0, None, "1:3 RR (No BE)", "#2ca02c"),
]


def _pf(s):
    w = float(s[s > 0].sum())
    l = abs(float(s[s < 0].sum()))
    return round(w / l, 3) if l > 0 else (99.0 if w > 0 else 0.0)


def _max_cl(pnls):
    m = c = 0
    for p in pnls:
        if p < 0:
            c += 1; m = max(m, c)
        else:
            c = 0
    return m


def _period_df(tdf, variant, pair, mtype, freq):
    periods = pd.period_range(START_DATE, END_DATE, freq=freq)
    tc = tdf.copy()
    if len(tc) > 0:
        dt_ist = pd.to_datetime(tc["closed_at"], unit="s", utc=True).dt.tz_convert(IST).dt.tz_localize(None)
        tc["period"] = dt_ist.dt.to_period(freq)
    rows, eq = [], INIT_CAP
    for p in periods:
        g = tc[tc["period"] == p] if len(tc) > 0 else tc
        n = len(g)
        net = float(g["pnl"].sum()) if n else 0.0
        rows.append({
            "variant": variant, "pair": pair, "market_type": mtype, "period": str(p),
            "trades": n, "net_pnl": round(net, 2),
            "return_pct": round(net / eq * 100.0 if eq > 0 else 0.0, 4),
            "end_equity": round(eq + net, 2),
        })
        eq += net
    return pd.DataFrame(rows)


def _summarize(tdf, meta, variant, pair, mtype):
    n = len(tdf)
    w = int((tdf["pnl"] > 0).sum()) if n else 0
    l = int((tdf["pnl"] < 0).sum()) if n else 0
    be_exits = int((tdf["reason"] == "breakeven").sum()) if n else 0
    net = float(tdf["pnl"].sum()) if n else 0.0
    t0 = pd.Timestamp(START_DATE, tz="UTC").timestamp()
    t1 = pd.Timestamp(END_DATE, tz="UTC").timestamp() + 86399.0
    s1, s2 = t0 + 0.50 * (t1 - t0), t0 + 0.75 * (t1 - t0)
    trn = tdf[(tdf["opened_at"] >= t0) & (tdf["opened_at"] < s1)] if n else tdf
    val = tdf[(tdf["opened_at"] >= s1) & (tdf["opened_at"] < s2)] if n else tdf
    oos = tdf[(tdf["opened_at"] >= s2) & (tdf["opened_at"] <= t1)] if n else tdf
    lg, sh = (tdf[tdf["side"] == "LONG"], tdf[tdf["side"] == "SHORT"]) if n else (tdf, tdf)
    exits = tdf["reason"].value_counts().to_dict() if n else {}
    return {
        "variant": variant, "pair": pair, "market_type": mtype,
        "trades": n, "wins": w, "losses": l, "breakeven_exits": be_exits,
        "win_rate_pct": round((w / n * 100.0) if n else 0.0, 2),
        "avg_win": round(float(tdf[tdf["pnl"] > 0]["pnl"].mean()), 2) if w else 0.0,
        "avg_loss": round(float(tdf[tdf["pnl"] < 0]["pnl"].mean()), 2) if l else 0.0,
        "gross_pnl": round(float(tdf["gross_pnl"].sum()), 2) if n else 0.0,
        "fees": round(float(tdf["fees"].sum()), 2) if n else 0.0,
        "slippage": round(float(tdf["slippage"].sum()), 2) if n else 0.0,
        "funding": round(float(tdf["funding"].sum()), 2) if n else 0.0,
        "net_pnl": round(net, 2), "return_pct": round(net / INIT_CAP * 100.0, 2),
        "profit_factor": _pf(tdf["pnl"]) if n else 0.0, "max_dd_pct": meta["max_dd_pct"],
        "max_consec_losses": _max_cl(tdf["pnl"].values) if n else 0,
        "avg_hold_hrs": round(float(tdf["hold_hrs"].mean()), 2) if n else 0.0,
        "long_n": len(lg), "long_net": round(float(lg["pnl"].sum()), 2) if len(lg) else 0.0,
        "short_n": len(sh), "short_net": round(float(sh["pnl"].sum()), 2) if len(sh) else 0.0,
        "train_n": len(trn), "train_net": round(float(trn["pnl"].sum()), 2) if len(trn) else 0.0,
        "val_n": len(val), "val_net": round(float(val["pnl"].sum()), 2) if len(val) else 0.0,
        "oos_n": len(oos), "oos_net": round(float(oos["pnl"].sum()), 2) if len(oos) else 0.0,
        "exits": exits,
    }


def main():
    run_ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_dir = os.path.join(REPO, "backtest_results", f"stage30_nobe_{run_ts}")
    os.makedirs(out_dir, exist_ok=False)

    end_ts = pd.Timestamp(END_DATE, tz="UTC").timestamp() + 86399.0
    start_ts = pd.Timestamp(START_DATE, tz="UTC").timestamp()

    all_trades = {v[0]: [] for v in VARIANTS}
    wk_all, mo_all, summaries = [], [], []

    fig, axes = plt.subplots(2, 2, figsize=(14, 9))
    panel = 0

    for pair in ("B-BTC_USDT", "B-ETH_USDT"):
        h1 = pd.read_csv(os.path.join(REPO, "data_cache", f"{pair}_1h.csv"))
        h1["ts_sec"] = h1["time"].astype(float) / 1000.0
        h1["dt"] = pd.to_datetime(h1["ts_sec"], unit="s", utc=True)
        h4 = market_data.resample_1h_to_4h(h1)
        h4["ts_sec"] = h4["time"].astype(float) / 1000.0

        h1_in = h1[h1["ts_sec"] <= end_ts].iloc[:-1].reset_index(drop=True)
        h4_in = h4[h4["ts_sec"] <= end_ts].iloc[:-1].reset_index(drop=True)
        h4_ready = h4_in["ts_sec"].values + 10800.0

        sigs = [("NO_TRADE", None)] * len(h1_in)
        for i in range(60, len(h1_in)):
            bts = float(h1_in["ts_sec"].iloc[i])
            if bts < start_ts:
                continue
            h4_sl = h4_in[h4_ready <= bts]
            if len(h4_sl) >= 210:
                s, a, _ = strategy.evaluate(h4_sl, h1_in.iloc[max(0, i - 60) : i + 1])
                sigs[i] = (s, a)

        for mtype in ("spot", "futures"):
            cc = COST_CFG[mtype]
            r_idx, c_idx = divmod(panel, 2)
            ax = axes[r_idx, c_idx]
            for v_id, tp_r, be_r, lbl, color in VARIANTS:
                tdf, meta = s4exp.run_s4_experimental(
                    pair, mtype, h1, h4, START_DATE, END_DATE,
                    initial_capital=INIT_CAP, risk_pct=0.5, daily_loss_pct=5.0,
                    fee_pct=cc["fee"], slippage_pct=cc["slip"], funding_rate_pct=cc["fund"],
                    tp_r=tp_r, be_r=be_r, precomputed_sigs=sigs,
                )
                if len(tdf) > 0:
                    all_trades[v_id].append(tdf)
                    dt_c = pd.to_datetime(tdf["closed_at"], unit="s", utc=True)
                    cum_pnl = tdf["pnl"].cumsum()
                    ax.plot(dt_c, cum_pnl, label=f"{lbl} ({cum_pnl.iloc[-1]:+.0f})", color=color, lw=1.6)
                wk_all.append(_period_df(tdf, v_id, pair, mtype, "W-SUN"))
                mo_all.append(_period_df(tdf, v_id, pair, mtype, "M"))
                summaries.append(_summarize(tdf, meta, v_id, pair, mtype))

            ax.axhline(0.0, color="gray", ls="--", lw=0.8)
            ax.set_title(f"{pair} {mtype.upper()} — Cumulative Net P&L (USDT)")
            ax.legend(fontsize=8)
            ax.grid(True, alpha=0.3)
            panel += 1

    fig.tight_layout()
    chart_path = os.path.join(out_dir, "s4_pnl_comparison.png")
    fig.savefig(chart_path, dpi=140)
    plt.close(fig)

    for v_id in all_trades:
        if all_trades[v_id]:
            pd.concat(all_trades[v_id], ignore_index=True).to_csv(os.path.join(out_dir, f"{v_id}_trades.csv"), index=False)
    pd.concat(wk_all, ignore_index=True).to_csv(os.path.join(out_dir, "s4_weekly_comparison.csv"), index=False)
    pd.concat(mo_all, ignore_index=True).to_csv(os.path.join(out_dir, "s4_monthly_comparison.csv"), index=False)

    with open(os.path.join(out_dir, "s4_3variant_summary.json"), "w", encoding="utf-8") as f:
        json.dump({"initial_capital": INIT_CAP, "summaries": summaries}, f, indent=2)

    print("Saved Stage 30 No-BE comparison to:", out_dir)
    sdf = pd.DataFrame(summaries).drop(columns=["exits"])
    print(sdf.to_string(index=False))
    for s in summaries:
        print(f"EXITS {s['pair']} {s['market_type']} {s['variant']}: {s['exits']}")


if __name__ == "__main__":
    main()
