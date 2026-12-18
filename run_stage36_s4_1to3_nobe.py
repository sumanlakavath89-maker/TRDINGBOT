"""Stage 36 — S4 BTC & ETH Futures: Fixed 1:3 RR, No Breakeven (2025-05-06 to 2026-12-08)."""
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
S35_DIR = os.path.join(REPO, "backtest_results", "stage35_s4_robustness")
OUT_DIR = os.path.join(REPO, "backtest_results", "stage36_s4_1to3_nobe")
sys.path.insert(0, REPO)

import accounting
import market_data
import strategy

IST = ZoneInfo("Asia/Kolkata")
START_DATE = "2025-05-06"
END_DATE = "2026-12-08"
INIT_CAP = 20000.0
FEE_PCT = 0.059   # ESTIMATED (0.05% + 18% GST)
SLIP_PCT = 0.05   # ESTIMATED
FUND_PCT = 0.01   # ESTIMATED


def _pf(s):
    w = float(s[s > 0].sum())
    l = abs(float(s[s < 0].sum()))
    return round(w / l, 3) if l > 0 else (99.0 if w > 0 else 0.0)


def _max_dd(pnls):
    eq, pk, mdd = INIT_CAP, INIT_CAP, 0.0
    for p in pnls:
        eq += float(p)
        pk = max(pk, eq)
        mdd = max(mdd, (pk - eq) / pk * 100.0 if pk > 0 else 0.0)
    return round(mdd, 2)


def load_continuous_1h(pair):
    df25 = pd.read_csv(os.path.join(SCRATCH, f"{pair}_1h_2025_unseen.csv"))
    df26 = pd.read_csv(os.path.join(REPO, "data_cache", f"{pair}_1h.csv"))
    comb = pd.concat([df25[["time", "open", "high", "low", "close", "volume"]],
                      df26[["time", "open", "high", "low", "close", "volume"]]], ignore_index=True)
    comb = comb.drop_duplicates(subset=["time"]).sort_values("time").reset_index(drop=True)
    comb["ts_sec"] = comb["time"].astype(float) / 1000.0
    comb["dt"] = pd.to_datetime(comb["ts_sec"], unit="s", utc=True)
    return comb


def run_1to3_nobe(pair, h1_in, sigs, cost_mult=1.0):
    fee, slip, fund = FEE_PCT * cost_mult, SLIP_PCT * cost_mult, FUND_PCT * cost_mult
    start_ts = pd.Timestamp(START_DATE, tz="UTC").timestamp()
    eq, pk, max_dd = INIT_CAP, INIT_CAP, 0.0
    open_pos, trades = None, []
    cur_day, day_start_eq, blocked_day = None, INIT_CAP, None

    for i in range(60, len(h1_in)):
        bar = h1_in.iloc[i]
        bts = float(bar["ts_sec"])
        if bts < start_ts:
            continue
        uday = int(bts // 86400)
        if uday != cur_day:
            cur_day = uday
            day_start_eq = eq

        closed_bar = False
        if open_pos is not None:
            exited, exit_px, reason = False, None, None
            d = 1 if open_pos["side"] == "LONG" else -1
            fav_px = max(0.0, float(bar["high"]) - open_pos["entry"]) if d == 1 else max(0.0, open_pos["entry"] - float(bar["low"]))
            adv_px = max(0.0, open_pos["entry"] - float(bar["low"])) if d == 1 else max(0.0, float(bar["high"]) - open_pos["entry"])
            open_pos["mfe_px"] = max(open_pos["mfe_px"], fav_px)
            open_pos["mae_px"] = max(open_pos["mae_px"], adv_px)

            # Breakeven is COMPLETELY DISABLED: only check SL and 3R TP
            if open_pos["side"] == "LONG":
                if float(bar["low"]) <= open_pos["stop"]:
                    exit_px, reason, exited = min(float(bar["open"]), open_pos["stop"]), "stop", True
                elif float(bar["high"]) >= open_pos["tp"]:
                    exit_px, reason, exited = open_pos["tp"], "take_profit", True
            else:
                if float(bar["high"]) >= open_pos["stop"]:
                    exit_px, reason, exited = max(float(bar["open"]), open_pos["stop"]), "stop", True
                elif float(bar["low"]) <= open_pos["tp"]:
                    exit_px, reason, exited = open_pos["tp"], "take_profit", True

            if exited:
                closed_bar = True
                qty, entry = open_pos["qty"], open_pos["entry"]
                xf, xs = accounting.calc_fee(exit_px, qty, fee), accounting.calc_slippage(exit_px, qty, slip)
                fd = accounting.calc_funding(entry, qty, open_pos["opened_at"], bts, fund, "futures")
                gross = (float(exit_px) - entry) * qty * d
                fees, slp = open_pos["ef"] + xf, open_pos["es"] + xs
                net = gross - fees - slp - fd
                eq += net
                r_d = open_pos["r_dist"]
                trades.append({
                    "pair": pair, "market_type": "futures", "side": open_pos["side"],
                    "opened_at": open_pos["opened_at"], "closed_at": bts,
                    "entry": entry, "exit": float(exit_px), "sl": open_pos["stop"], "tp": open_pos["tp"],
                    "tp_rr_check": round(abs(open_pos["tp"] - entry) / r_d, 6),
                    "qty": qty, "notional": entry * qty,
                    "gross_pnl": gross, "fees": fees, "slippage": slp, "funding": fd, "pnl": net,
                    "reason": reason, "hold_hrs": (bts - open_pos["opened_at"]) / 3600.0,
                    "mae_r": open_pos["mae_px"] / r_d if r_d > 0 else 0.0,
                    "mfe_r": open_pos["mfe_px"] / r_d if r_d > 0 else 0.0,
                })
                open_pos = None

        if not closed_bar and open_pos is None and blocked_day != uday and eq > 0:
            sig, a, _ = sigs[i]
            if sig in ("LONG", "SHORT") and a and a == a and a > 0:
                entry = float(bar["close"])
                stop, _, r_dist = strategy.swing_stop_and_tp(h1_in.iloc[max(0, i - 60) : i + 1], sig, entry, a)
                if r_dist > 0:
                    tp = entry + 3.0 * r_dist if sig == "LONG" else entry - 3.0 * r_dist
                    assert abs(abs(tp - entry) / r_dist - 3.0) < 1e-6
                    ch_rate = (fee + slip) / 100.0
                    loss_u = r_dist + (entry + max(0.0, stop)) * ch_rate
                    qty = min((eq * 0.005) / loss_u, eq * 3.0 / entry) if loss_u > 0 else 0.0
                    if qty > 0:
                        open_pos = {
                            "opened_at": bts, "side": sig, "entry": entry, "stop": stop, "tp": tp,
                            "r_dist": r_dist, "qty": qty, "mae_px": 0.0, "mfe_px": 0.0,
                            "ef": accounting.calc_fee(entry, qty, fee),
                            "es": accounting.calc_slippage(entry, qty, slip),
                        }
        pk = max(pk, eq)
        max_dd = max(max_dd, (pk - eq) / pk * 100.0 if pk > 0 else 0.0)

    tdf = pd.DataFrame(trades)
    if len(tdf) > 0:
        assert (tdf["reason"] == "breakeven").sum() == 0
    return tdf, round(max_dd, 2)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    end_ts = pd.Timestamp(END_DATE, tz="UTC").timestamp() + 86399.0
    start_ts = pd.Timestamp(START_DATE, tz="UTC").timestamp()

    s35_sum = pd.read_csv(os.path.join(S35_DIR, "stage35_summary.csv")).set_index("pair")
    sum_rows, dir_rows, cost_rows, wk_rows, mo_rows, q_rows = [], [], [], [], [], []
    base_dfs = {}

    fig_eq, axes_eq = plt.subplots(1, 2, figsize=(14, 5.2))
    fig_cmp, axes_cmp = plt.subplots(1, 2, figsize=(14, 5.2))

    for p_idx, pair in enumerate(("B-BTC_USDT", "B-ETH_USDT")):
        h1 = load_continuous_1h(pair)
        h4 = market_data.resample_1h_to_4h(h1)
        h4["ts_sec"] = h4["time"].astype(float) / 1000.0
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

        tdf, mdd = run_1to3_nobe(pair, h1_in, sigs, cost_mult=1.0)
        base_dfs[pair] = tdf
        fname = "stage36_btc_trades.csv" if "BTC" in pair else "stage36_eth_trades.csv"
        tdf.to_csv(os.path.join(OUT_DIR, fname), index=False)

        n = len(tdf)
        w, l = int((tdf["pnl"] > 0).sum()), int((tdf["pnl"] < 0).sum())
        top3 = float(tdf.sort_values("pnl", ascending=False)["pnl"].head(3).sum())
        sum_rows.append({
            "pair": pair, "trades": n, "wins": w, "losses": l, "breakeven_exits": 0,
            "win_rate_pct": round(w / n * 100.0, 2), "gross_pnl": round(float(tdf["gross_pnl"].sum()), 2),
            "fees": round(float(tdf["fees"].sum()), 2), "slippage": round(float(tdf["slippage"].sum()), 2),
            "funding": round(float(tdf["funding"].sum()), 2), "net_pnl": round(float(tdf["pnl"].sum()), 2),
            "return_pct": round(float(tdf["pnl"].sum()) / INIT_CAP * 100.0, 2),
            "profit_factor": _pf(tdf["pnl"]), "max_dd_pct": mdd,
            "avg_win": round(float(tdf[tdf["pnl"] > 0]["pnl"].mean()), 2) if w else 0.0,
            "avg_loss": round(float(tdf[tdf["pnl"] < 0]["pnl"].mean()), 2) if l else 0.0,
            "avg_hold_hrs": round(float(tdf["hold_hrs"].mean()), 2),
            "avg_mae_r": round(float(tdf["mae_r"].mean()), 3), "avg_mfe_r": round(float(tdf["mfe_r"].mean()), 3),
            "top3_winners_pnl": round(top3, 2),
            "s35_1to2_net": float(s35_sum.loc[pair, "net_pnl"]),
            "s35_1to2_trades": int(s35_sum.loc[pair, "trades"]),
        })

        for side in ("LONG", "SHORT"):
            sg = tdf[tdf["side"] == side]
            dir_rows.append({
                "pair": pair, "side": side, "trades": len(sg),
                "wins": int((sg["pnl"] > 0).sum()), "win_rate_pct": round((sg["pnl"] > 0).mean() * 100.0, 2) if len(sg) else 0.0,
                "net_pnl": round(float(sg["pnl"].sum()), 2), "profit_factor": _pf(sg["pnl"]),
                "avg_hold_hrs": round(float(sg["hold_hrs"].mean()), 2) if len(sg) else 0.0,
            })

        # Weekly, Monthly, Quarterly
        for freq, lst in [("W-SUN", wk_rows), ("M", mo_rows)]:
            periods = pd.period_range(START_DATE, END_DATE, freq=freq)
            tc = tdf.copy()
            tc["period"] = pd.to_datetime(tc["closed_at"], unit="s", utc=True).dt.tz_convert(IST).dt.tz_localize(None).dt.to_period(freq)
            eq_r = INIT_CAP
            for p in periods:
                g = tc[tc["period"] == p]
                net = float(g["pnl"].sum()) if len(g) else 0.0
                lst.append({"pair": pair, "period": str(p), "trades": len(g), "net_pnl": round(net, 2), "return_pct": round(net / eq_r * 100.0, 4)})
                eq_r += net

        tc_q = tdf.copy()
        tc_q["qtr"] = pd.to_datetime(tc_q["opened_at"], unit="s", utc=True).dt.tz_localize(None).dt.to_period("Q").astype(str)
        for q_val, qg in tc_q.groupby("qtr", sort=True):
            q_rows.append({"pair": pair, "quarter": q_val, "trades": len(qg), "win_rate_pct": round((qg["pnl"] > 0).mean() * 100.0, 2), "net_pnl": round(float(qg["pnl"].sum()), 2), "profit_factor": _pf(qg["pnl"])})

        # Cost sensitivity 1.0x, 1.5x, 2.0x, 2.5x
        for cm in (1.0, 1.5, 2.0, 2.5):
            tc_df, tc_dd = run_1to3_nobe(pair, h1_in, sigs, cost_mult=cm)
            cost_rows.append({
                "pair": pair, "cost_mult": cm, "cost_status": "ESTIMATED",
                "trades": len(tc_df), "gross_pnl": round(float(tc_df["gross_pnl"].sum()), 2),
                "fees": round(float(tc_df["fees"].sum()), 2), "slippage": round(float(tc_df["slippage"].sum()), 2),
                "funding": round(float(tc_df["funding"].sum()), 2), "net_pnl": round(float(tc_df["pnl"].sum()), 2),
                "profit_factor": _pf(tc_df["pnl"]), "max_dd_pct": tc_dd,
            })

        # Plot Equity & Stage 35 vs Stage 36 comparison
        s35_tdf = pd.read_csv(os.path.join(S35_DIR, "stage35_btc_trades.csv" if "BTC" in pair else "stage35_eth_trades.csv"))
        axes_eq[p_idx].plot(pd.to_datetime(tdf["closed_at"], unit="s", utc=True), INIT_CAP + tdf["pnl"].cumsum(), label=f"Stage 36 1:3 No-BE ({tdf['pnl'].sum():+.0f})", color="#2ca02c", lw=1.6)
        axes_eq[p_idx].axhline(INIT_CAP, color="gray", ls="--", lw=0.8)
        axes_eq[p_idx].set_title(f"{pair} Futures — Stage 36 Equity (USDT)"); axes_eq[p_idx].legend(); axes_eq[p_idx].grid(True, alpha=0.3)

        axes_cmp[p_idx].plot(pd.to_datetime(tdf["closed_at"], unit="s", utc=True), tdf["pnl"].cumsum(), label=f"Stage 36 1:3 No-BE ({tdf['pnl'].sum():+.0f}, n={len(tdf)})", color="#2ca02c", lw=1.6)
        axes_cmp[p_idx].plot(pd.to_datetime(s35_tdf["closed_at"], unit="s", utc=True), s35_tdf["pnl"].cumsum(), label=f"Stage 35 1:2 BE+1.8R ({s35_tdf['pnl'].sum():+.0f}, n={len(s35_tdf)})", color="#1f77b4", lw=1.4)
        axes_cmp[p_idx].axhline(0, color="gray", ls="--", lw=0.8)
        axes_cmp[p_idx].set_title(f"{pair} Futures — Stage 36 vs Stage 35 Cum PnL"); axes_cmp[p_idx].legend(fontsize=8); axes_cmp[p_idx].grid(True, alpha=0.3)

    fig_eq.tight_layout(); fig_eq.savefig(os.path.join(OUT_DIR, "stage36_equity_curves.png"), dpi=135); plt.close(fig_eq)
    fig_cmp.tight_layout(); fig_cmp.savefig(os.path.join(OUT_DIR, "stage36_comparison.png"), dpi=135); plt.close(fig_cmp)

    pd.DataFrame(sum_rows).to_csv(os.path.join(OUT_DIR, "stage36_summary.csv"), index=False)
    pd.DataFrame(dir_rows).to_csv(os.path.join(OUT_DIR, "stage36_direction_analysis.csv"), index=False)
    pd.DataFrame(cost_rows).to_csv(os.path.join(OUT_DIR, "stage36_cost_sensitivity.csv"), index=False)
    pd.DataFrame(wk_rows).to_csv(os.path.join(OUT_DIR, "stage36_weekly.csv"), index=False)
    pd.DataFrame(mo_rows).to_csv(os.path.join(OUT_DIR, "stage36_monthly.csv"), index=False)
    pd.DataFrame(q_rows).to_csv(os.path.join(OUT_DIR, "stage36_quarterly.csv"), index=False)

    with open(os.path.join(OUT_DIR, "stage36_summary.json"), "w", encoding="utf-8") as f:
        json.dump({"summary": sum_rows, "direction": dir_rows, "cost_sensitivity": cost_rows, "quarterly": q_rows}, f, indent=2)

    print("Saved Stage 36 deliverables to:", OUT_DIR)
    print("\n=== STAGE 36 SUMMARY vs STAGE 35 ===")
    print(pd.DataFrame(sum_rows).to_string(index=False))
    print("\n=== DIRECTION ===")
    print(pd.DataFrame(dir_rows).to_string(index=False))
    print("\n=== COST SENSITIVITY ===")
    print(pd.DataFrame(cost_rows).to_string(index=False))
    print("\n=== QUARTERLY ===")
    print(pd.DataFrame(q_rows).to_string(index=False))


if __name__ == "__main__":
    main()
