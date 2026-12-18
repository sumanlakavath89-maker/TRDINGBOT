"""Stage 35 — S4 Multi-Period Robustness & Cost Validation (Read-Only, Continuous 2025-2026)."""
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
OUT_DIR = os.path.join(REPO, "backtest_results", "stage35_s4_robustness")
sys.path.insert(0, REPO)

import accounting
import market_data
import regime_analysis as ra
import strategy

IST = ZoneInfo("Asia/Kolkata")
START_DATE = "2025-05-06"
END_DATE = "2026-12-08"
INIT_CAP = 20000.0

COST_SCENARIOS = [
    ("Best_Case_MakerEntry_EST", 0.0236, 0.059, 0.0, 0.05, 0.01),
    ("Baseline_1_0x_EST",        0.059,  0.059, 0.05, 0.05, 0.01),
    ("Stress_1_5x_EST",          0.0885, 0.0885, 0.075, 0.075, 0.015),
    ("Stress_2_0x_EST",          0.118,  0.118, 0.10, 0.10, 0.02),
    ("Worst_Case_2_5x_3xF_EST",  0.1475, 0.1475, 0.125, 0.125, 0.03),
]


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


def run_s4_cost_scenario(pair, h1_in, h4_in, sigs, ef_pct, xf_pct, es_pct, xs_pct, fund_pct):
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

            if open_pos["side"] == "LONG":
                if float(bar["low"]) <= open_pos["stop"]:
                    exit_px = min(float(bar["open"]), open_pos["stop"])
                    reason = "breakeven" if abs(open_pos["stop"] - open_pos["entry"]) < 1e-9 else "stop"
                    exited = True
                elif float(bar["high"]) >= open_pos["tp"]:
                    exit_px = open_pos["tp"]
                    reason = "take_profit"
                    exited = True
                elif float(bar["high"]) >= open_pos["entry"] + 1.8 * open_pos["r_dist"] and open_pos["stop"] < open_pos["entry"]:
                    open_pos["stop"] = open_pos["entry"]
            else:
                if float(bar["high"]) >= open_pos["stop"]:
                    exit_px = max(float(bar["open"]), open_pos["stop"])
                    reason = "breakeven" if abs(open_pos["stop"] - open_pos["entry"]) < 1e-9 else "stop"
                    exited = True
                elif float(bar["low"]) <= open_pos["tp"]:
                    exit_px = open_pos["tp"]
                    reason = "take_profit"
                    exited = True
                elif float(bar["low"]) <= open_pos["entry"] - 1.8 * open_pos["r_dist"] and open_pos["stop"] > open_pos["entry"]:
                    open_pos["stop"] = open_pos["entry"]

            if exited:
                closed_bar = True
                qty, entry = open_pos["qty"], open_pos["entry"]
                xf = accounting.calc_fee(exit_px, qty, xf_pct)
                xs = accounting.calc_slippage(exit_px, qty, xs_pct)
                fd = accounting.calc_funding(entry, qty, open_pos["opened_at"], bts, fund_pct, "futures")
                gross = (float(exit_px) - entry) * qty * d
                fees, slip = open_pos["ef"] + xf, open_pos["es"] + xs
                net = gross - fees - slip - fd
                eq += net
                r_d = open_pos["r_dist"]
                trades.append({
                    "pair": pair, "market_type": "futures", "side": open_pos["side"],
                    "entry_type": open_pos["entry_type"], "opened_at": open_pos["opened_at"], "closed_at": bts,
                    "entry": entry, "exit": float(exit_px), "qty": qty, "notional": entry * qty,
                    "gross_pnl": gross, "fees": fees, "slippage": slip, "funding": fd, "pnl": net,
                    "reason": reason, "hold_hrs": (bts - open_pos["opened_at"]) / 3600.0,
                    "mae_r": open_pos["mae_px"] / r_d if r_d > 0 else 0.0,
                    "mfe_r": open_pos["mfe_px"] / r_d if r_d > 0 else 0.0,
                })
                open_pos = None

        if not closed_bar and open_pos is None and blocked_day != uday and eq > 0:
            sig, a, why = sigs[i]
            if sig in ("LONG", "SHORT") and a and a == a and a > 0:
                entry = float(bar["close"])
                stop, tp, r_dist = strategy.swing_stop_and_tp(h1_in.iloc[max(0, i - 60) : i + 1], sig, entry, a)
                if r_dist > 0:
                    loss_u = r_dist + entry * (ef_pct + es_pct) / 100.0 + max(0.0, stop) * (xf_pct + xs_pct) / 100.0
                    qty = min((eq * 0.005) / loss_u, eq * 3.0 / entry) if loss_u > 0 else 0.0
                    if qty > 0:
                        open_pos = {
                            "opened_at": bts, "side": sig,
                            "entry_type": "breakout_volume" if ("break" in why) else "ema20_pullback",
                            "entry": entry, "stop": stop, "tp": tp, "r_dist": r_dist, "qty": qty,
                            "mae_px": 0.0, "mfe_px": 0.0,
                            "ef": accounting.calc_fee(entry, qty, ef_pct),
                            "es": accounting.calc_slippage(entry, qty, es_pct),
                        }
        pk = max(pk, eq)
        max_dd = max(max_dd, (pk - eq) / pk * 100.0 if pk > 0 else 0.0)

    tdf = pd.DataFrame(trades)
    if len(tdf) > 0:
        tdf = ra.classify_trade_regimes(tdf, h1_in, h4_in)
    return tdf, round(max_dd, 2)


def group_table(df, cols):
    rows = []
    for keys, g in df.groupby(cols):
        if not isinstance(keys, tuple):
            keys = (keys,)
        rec = dict(zip(cols, keys))
        n = len(g)
        w = int((g["pnl"] > 0).sum())
        rec.update({
            "trades": n, "wins": w, "losses": n - w,
            "win_rate_pct": round(w / n * 100.0, 2) if n else 0.0,
            "gross_pnl": round(float(g["gross_pnl"].sum()), 2),
            "fees": round(float(g["fees"].sum()), 2), "slippage": round(float(g["slippage"].sum()), 2),
            "funding": round(float(g["funding"].sum()), 2), "net_pnl": round(float(g["pnl"].sum()), 2),
            "profit_factor": _pf(g["pnl"]), "expectancy": round(float(g["pnl"].mean()), 2) if n else 0.0,
            "max_dd_pct": _max_dd(g["pnl"].values),
            "avg_mae_r": round(float(g["mae_r"].mean()), 3) if n else 0.0,
            "avg_mfe_r": round(float(g["mfe_r"].mean()), 3) if n else 0.0,
        })
        rows.append(rec)
    return pd.DataFrame(rows)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    end_ts = pd.Timestamp(END_DATE, tz="UTC").timestamp() + 86399.0
    start_ts = pd.Timestamp(START_DATE, tz="UTC").timestamp()

    base_dfs, cost_rows, wf_rows, wk_rows, mo_rows = [], [], [], [], []
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.5))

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

        for sc_name, ef, xf, es, xs, fd in COST_SCENARIOS:
            tdf, mdd = run_s4_cost_scenario(pair, h1_in, h4_in, sigs, ef, xf, es, xs, fd)
            cost_rows.append({
                "pair": pair, "scenario": sc_name, "cost_status": "ESTIMATED",
                "trades": len(tdf), "win_rate_pct": round((tdf["pnl"] > 0).mean() * 100.0, 2),
                "gross_pnl": round(float(tdf["gross_pnl"].sum()), 2),
                "fees": round(float(tdf["fees"].sum()), 2), "slippage": round(float(tdf["slippage"].sum()), 2),
                "funding": round(float(tdf["funding"].sum()), 2),
                "net_pnl": round(float(tdf["pnl"].sum()), 2),
                "return_pct": round(float(tdf["pnl"].sum()) / INIT_CAP * 100.0, 2),
                "profit_factor": _pf(tdf["pnl"]), "max_dd_pct": mdd,
            })
            axes[p_idx].plot(pd.to_datetime(tdf["closed_at"], unit="s", utc=True), INIT_CAP + tdf["pnl"].cumsum(),
                             label=f"{sc_name} ({tdf['pnl'].sum():+.0f})", lw=1.3)
            if sc_name == "Baseline_1_0x_EST":
                base_dfs.append(tdf)
                fname = "stage35_btc_trades.csv" if "BTC" in pair else "stage35_eth_trades.csv"
                tdf.to_csv(os.path.join(OUT_DIR, fname), index=False)

                # Weekly & Monthly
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

                # Chronological splits + Quarterly Walk-Forward across 2025-2026
                tdf_c = tdf.copy()
                tdf_c["qtr"] = pd.to_datetime(tdf_c["opened_at"], unit="s", utc=True).dt.tz_localize(None).dt.to_period("Q").astype(str)
                for q_val, qg in tdf_c.groupby("qtr", sort=True):
                    wf_rows.append({
                        "pair": pair, "window": q_val, "trades": len(qg),
                        "win_rate_pct": round((qg["pnl"] > 0).mean() * 100.0, 2),
                        "net_pnl": round(float(qg["pnl"].sum()), 2), "profit_factor": _pf(qg["pnl"]),
                    })

        axes[p_idx].set_title(f"{pair} Continuous 2025-2026 — Cost Scenarios (USDT)")
        axes[p_idx].axhline(INIT_CAP, color="gray", ls="--", lw=0.8)
        axes[p_idx].legend(fontsize=7.5); axes[p_idx].grid(True, alpha=0.3)

    fig.tight_layout()
    fig.savefig(os.path.join(OUT_DIR, "stage35_equity_and_cost_curves.png"), dpi=135)
    plt.close(fig)

    base_all = pd.concat(base_dfs, ignore_index=True)
    sum_df = group_table(base_all, ["pair"])
    dir_df = group_table(base_all, ["pair", "side"])
    et_df = group_table(base_all, ["pair", "entry_type"])
    reg_df = group_table(base_all, ["pair", "trend_regime", "side"])
    cost_df = pd.DataFrame(cost_rows)
    wf_df = pd.DataFrame(wf_rows)

    sum_df.to_csv(os.path.join(OUT_DIR, "stage35_summary.csv"), index=False)
    dir_df.to_csv(os.path.join(OUT_DIR, "stage35_direction_analysis.csv"), index=False)
    et_df.to_csv(os.path.join(OUT_DIR, "stage35_entry_type_analysis.csv"), index=False)
    reg_df.to_csv(os.path.join(OUT_DIR, "stage35_regime_analysis.csv"), index=False)
    cost_df.to_csv(os.path.join(OUT_DIR, "stage35_cost_sensitivity.csv"), index=False)
    wf_df.to_csv(os.path.join(OUT_DIR, "stage35_walkforward.csv"), index=False)
    pd.DataFrame(wk_rows).to_csv(os.path.join(OUT_DIR, "stage35_weekly.csv"), index=False)
    pd.DataFrame(mo_rows).to_csv(os.path.join(OUT_DIR, "stage35_monthly.csv"), index=False)

    with open(os.path.join(OUT_DIR, "stage35_summary.json"), "w", encoding="utf-8") as f:
        json.dump({"summary": sum_df.to_dict(orient="records"), "cost_sensitivity": cost_rows, "walkforward": wf_rows}, f, indent=2)

    print("Saved Stage 35 deliverables to:", OUT_DIR)
    print("\n=== CONTINUOUS 2025-2026 SUMMARY (1.0x ESTIMATED COSTS) ===")
    print(sum_df.to_string(index=False))
    print("\n=== DIRECTION (LONG vs SHORT) ===")
    print(dir_df[["pair", "side", "trades", "win_rate_pct", "net_pnl", "profit_factor", "expectancy"]].to_string(index=False))
    print("\n=== ENTRY TYPE ===")
    print(et_df[["pair", "entry_type", "trades", "win_rate_pct", "net_pnl", "profit_factor", "expectancy"]].to_string(index=False))
    print("\n=== COST SENSITIVITY ===")
    print(cost_df.to_string(index=False))
    print("\n=== QUARTERLY WALK-FORWARD (2025-Q2 to 2026-Q4) ===")
    print(wf_df.to_string(index=False))


if __name__ == "__main__":
    main()
