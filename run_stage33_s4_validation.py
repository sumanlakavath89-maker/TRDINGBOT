"""Stage 33 — S4 Futures Deep Validation & Condition Analysis (Read-Only)."""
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
sys.path.insert(0, REPO)

import accounting
import market_data
import regime_analysis as ra
import strategy

IST = ZoneInfo("Asia/Kolkata")
START_DATE = "2026-01-11"
END_DATE = "2026-12-08"
INIT_CAP = 20000.0
FEE_PCT = 0.059   # ESTIMATED: 0.05% + 18% GST
SLIP_PCT = 0.05   # ESTIMATED
FUND_PCT = 0.01   # ESTIMATED

OUT_DIR = os.path.join(REPO, "backtest_results", "stage33_s4_futures_validation")


def _pf(s):
    w = float(s[s > 0].sum())
    l = abs(float(s[s < 0].sum()))
    return round(w / l, 3) if l > 0 else (99.0 if w > 0 else 0.0)


def _max_dd_and_recovery(pnls):
    if len(pnls) == 0:
        return 0.0, 0
    eq = INIT_CAP
    peak = eq
    max_dd = 0.0
    cur_uw = 0
    max_uw = 0
    for p in pnls:
        eq += float(p)
        if eq >= peak:
            peak = eq
            cur_uw = 0
        else:
            cur_uw += 1
            max_uw = max(max_uw, cur_uw)
            dd = (peak - eq) / peak * 100.0 if peak > 0 else 0.0
            max_dd = max(max_dd, dd)
    return round(max_dd, 2), int(max_uw)


def run_s4_futures_detailed(pair, h1_in, h4_in, sigs, tp_r=2.0, be_r=1.8, cost_mult=1.0):
    fee = FEE_PCT * cost_mult
    slip = SLIP_PCT * cost_mult
    fund = FUND_PCT * cost_mult
    start_ts = pd.Timestamp(START_DATE, tz="UTC").timestamp()

    equity = INIT_CAP
    peak = equity
    max_dd_pct = 0.0
    trades = []
    open_pos = None
    cur_day = None
    day_start_eq = equity
    blocked_day = None
    blocked_signals_while_open = 0

    for i in range(60, len(h1_in)):
        bar = h1_in.iloc[i]
        bar_ts = float(bar["ts_sec"])
        if bar_ts < start_ts:
            continue
        uday = int(bar_ts // 86400)
        if uday != cur_day:
            cur_day = uday
            day_start_eq = equity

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
                elif be_r is not None and float(bar["high"]) >= open_pos["entry"] + float(be_r) * open_pos["r_dist"] and open_pos["stop"] < open_pos["entry"]:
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
                elif be_r is not None and float(bar["low"]) <= open_pos["entry"] - float(be_r) * open_pos["r_dist"] and open_pos["stop"] > open_pos["entry"]:
                    open_pos["stop"] = open_pos["entry"]

            if exited:
                closed_bar = True
                qty, entry = open_pos["qty"], open_pos["entry"]
                xf, xs = accounting.calc_fee(exit_px, qty, fee), accounting.calc_slippage(exit_px, qty, slip)
                fd = accounting.calc_funding(entry, qty, open_pos["opened_at"], bar_ts, fund, "futures")
                gross = (float(exit_px) - entry) * qty * d
                fees, slp = open_pos["ef"] + xf, open_pos["es"] + xs
                net = gross - fees - slp - fd
                equity += net
                r_d = open_pos["r_dist"]
                trades.append({
                    "pair": pair, "market_type": "futures", "side": open_pos["side"],
                    "entry_type": open_pos["entry_type"], "opened_at": open_pos["opened_at"], "closed_at": bar_ts,
                    "entry": entry, "exit": float(exit_px), "qty": qty, "notional": entry * qty,
                    "gross_pnl": gross, "fees": fees, "slippage": slp, "funding": fd, "pnl": net,
                    "reason": reason, "hold_hrs": (bar_ts - open_pos["opened_at"]) / 3600.0,
                    "mae_price": open_pos["mae_px"], "mfe_price": open_pos["mfe_px"],
                    "mae_usd": open_pos["mae_px"] * qty, "mfe_usd": open_pos["mfe_px"] * qty,
                    "mae_r": open_pos["mae_px"] / r_d if r_d > 0 else 0.0,
                    "mfe_r": open_pos["mfe_px"] / r_d if r_d > 0 else 0.0,
                })
                open_pos = None

        sig, a, why = sigs[i]
        if open_pos is not None and sig in ("LONG", "SHORT"):
            blocked_signals_while_open += 1

        if not closed_bar and open_pos is None and blocked_day != uday and equity > 0:
            if sig in ("LONG", "SHORT") and a and a == a and a > 0:
                entry = float(bar["close"])
                h1_sl = h1_in.iloc[max(0, i - 60) : i + 1]
                stop, _, r_dist = strategy.swing_stop_and_tp(h1_sl, sig, entry, a)
                if r_dist > 0:
                    tp = entry + float(tp_r) * r_dist if sig == "LONG" else entry - float(tp_r) * r_dist
                    ch_rate = (fee + slip) / 100.0
                    loss_u = r_dist + (entry + max(0.0, stop)) * ch_rate
                    qty = min((equity * 0.005) / loss_u, equity * 3.0 / entry) if loss_u > 0 else 0.0
                    if qty > 0:
                        etype = "breakout_volume" if ("break" in why) else "ema20_pullback"
                        open_pos = {
                            "opened_at": bar_ts, "side": sig, "entry_type": etype,
                            "entry": entry, "stop": stop, "tp": tp, "r_dist": r_dist, "qty": qty,
                            "mae_px": 0.0, "mfe_px": 0.0,
                            "ef": accounting.calc_fee(entry, qty, fee),
                            "es": accounting.calc_slippage(entry, qty, slip),
                        }

        peak = max(peak, equity)
        max_dd_pct = max(max_dd_pct, (peak - equity) / peak * 100.0 if peak > 0 else 0.0)

    tdf = pd.DataFrame(trades)
    if len(tdf) > 0:
        tdf = ra.classify_trade_regimes(tdf, h1_in, h4_in)
    return tdf, {"max_dd_pct": round(max_dd_pct, 2), "blocked_signals_while_open": blocked_signals_while_open}


def group_stats(df, cols):
    rows = []
    for keys, g in df.groupby(cols):
        if not isinstance(keys, tuple):
            keys = (keys,)
        rec = dict(zip(cols, keys))
        n = len(g)
        w, l = int((g["pnl"] > 0).sum()), int((g["pnl"] < 0).sum())
        be = int((g["reason"] == "breakeven").sum())
        dd, uw = _max_dd_and_recovery(g["pnl"].values)
        rec.update({
            "trades": n, "wins": w, "losses": l, "breakeven_exits": be,
            "win_rate_pct": round(w / n * 100.0, 2) if n else 0.0,
            "gross_pnl": round(float(g["gross_pnl"].sum()), 2),
            "fees": round(float(g["fees"].sum()), 2), "slippage": round(float(g["slippage"].sum()), 2),
            "funding": round(float(g["funding"].sum()), 2),
            "net_pnl": round(float(g["pnl"].sum()), 2),
            "profit_factor": _pf(g["pnl"]),
            "expectancy": round(float(g["pnl"].mean()), 2) if n else 0.0,
            "avg_win": round(float(g[g["pnl"] > 0]["pnl"].mean()), 2) if w else 0.0,
            "avg_loss": round(float(g[g["pnl"] < 0]["pnl"].mean()), 2) if l else 0.0,
            "max_dd_pct": dd, "max_uw_trades": uw,
            "avg_hold_hrs": round(float(g["hold_hrs"].mean()), 2) if n else 0.0,
            "avg_mae_r": round(float(g["mae_r"].mean()), 3) if n else 0.0,
            "avg_mfe_r": round(float(g["mfe_r"].mean()), 3) if n else 0.0,
            "avg_mae_usd": round(float(g["mae_usd"].mean()), 2) if n else 0.0,
            "avg_mfe_usd": round(float(g["mfe_usd"].mean()), 2) if n else 0.0,
        })
        rows.append(rec)
    return pd.DataFrame(rows)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    end_ts = pd.Timestamp(END_DATE, tz="UTC").timestamp() + 86399.0
    start_ts = pd.Timestamp(START_DATE, tz="UTC").timestamp()

    variants = [("V1_1to2_BE18", 2.0, 1.8), ("V2_1to3_BE25", 3.0, 2.5), ("V3_1to3_NoBE", 3.0, None)]
    all_forensics, exit_comp, cost_rows, wf_rows, wk_rows, mo_rows = [], [], [], [], [], []
    anomaly_info = {}

    fig, axes = plt.subplots(2, 2, figsize=(14, 9))
    for p_idx, pair in enumerate(("B-BTC_USDT", "B-ETH_USDT")):
        h1 = pd.read_csv(os.path.join(REPO, "data_cache", f"{pair}_1h.csv"))
        h1["ts_sec"] = h1["time"].astype(float) / 1000.0
        h1["dt"] = pd.to_datetime(h1["ts_sec"], unit="s", utc=True)
        h4 = market_data.resample_1h_to_4h(h1)
        h4["ts_sec"] = h4["time"].astype(float) / 1000.0
        h1_in = h1[h1["ts_sec"] <= end_ts].iloc[:-1].reset_index(drop=True)
        h4_in = h4[h4["ts_sec"] <= end_ts].iloc[:-1].reset_index(drop=True)
        h4_ready = h4_in["ts_sec"].values + 10800.0

        def build_sigs(adx_m=20, vol_m=1.2):
            sg = [("NO_TRADE", None, "")] * len(h1_in)
            for i in range(60, len(h1_in)):
                bts = float(h1_in["ts_sec"].iloc[i])
                if bts < start_ts:
                    continue
                h4_sl = h4_in[h4_ready <= bts]
                if len(h4_sl) >= 210:
                    sg[i] = strategy.evaluate(h4_sl, h1_in.iloc[max(0, i - 60) : i + 1], adx_min=adx_m, vol_mult=vol_m)
            return sg

        sigs_base = build_sigs(20, 1.2)
        pair_dfs = {}
        for v_id, tp_r, be_r in variants:
            tdf, meta = run_s4_futures_detailed(pair, h1_in, h4_in, sigs_base, tp_r=tp_r, be_r=be_r, cost_mult=1.0)
            tdf["variant"] = v_id
            pair_dfs[v_id] = (tdf, meta)
            all_forensics.append(tdf)

            dd, uw = _max_dd_and_recovery(tdf["pnl"].values)
            exit_comp.append({
                "pair": pair, "variant": v_id, "trades": len(tdf),
                "wins": int((tdf["pnl"] > 0).sum()), "losses": int((tdf["pnl"] < 0).sum()),
                "breakeven_exits": int((tdf["reason"] == "breakeven").sum()),
                "win_rate_pct": round((tdf["pnl"] > 0).mean() * 100.0, 2),
                "gross_pnl": round(float(tdf["gross_pnl"].sum()), 2),
                "net_pnl": round(float(tdf["pnl"].sum()), 2),
                "profit_factor": _pf(tdf["pnl"]), "max_dd_pct": dd, "max_uw_trades": uw,
                "avg_hold_hrs": round(float(tdf["hold_hrs"].mean()), 2),
                "blocked_signals_while_open": meta["blocked_signals_while_open"],
            })

            # Plot equity curve
            dt_c = pd.to_datetime(tdf["closed_at"], unit="s", utc=True)
            axes[p_idx, 0].plot(dt_c, INIT_CAP + tdf["pnl"].cumsum(), label=f"{v_id} ({tdf['pnl'].sum():+.0f})", lw=1.4)

            # Weekly & Monthly
            for freq, lst in [("W-SUN", wk_rows), ("M", mo_rows)]:
                periods = pd.period_range(START_DATE, END_DATE, freq=freq)
                tc = tdf.copy()
                tc["period"] = pd.to_datetime(tc["closed_at"], unit="s", utc=True).dt.tz_convert(IST).dt.tz_localize(None).dt.to_period(freq)
                eq_r = INIT_CAP
                for p in periods:
                    g = tc[tc["period"] == p]
                    net = float(g["pnl"].sum()) if len(g) else 0.0
                    lst.append({"pair": pair, "variant": v_id, "period": str(p), "trades": len(g), "net_pnl": round(net, 2), "return_pct": round(net / eq_r * 100.0, 4)})
                    eq_r += net

            # Chronological Train/Val/OOS + 4-Quarter Walk-Forward
            t0, t1 = start_ts, end_ts
            s1, s2 = t0 + 0.50 * (t1 - t0), t0 + 0.75 * (t1 - t0)
            q_edges = np.linspace(t0, t1, 5)
            for lbl, lo, hi in [
                ("TRAIN_50%", t0, s1), ("VAL_25%", s1, s2), ("OOS_25%", s2, t1),
                ("Q1", q_edges[0], q_edges[1]), ("Q2", q_edges[1], q_edges[2]),
                ("Q3", q_edges[2], q_edges[3]), ("Q4", q_edges[3], q_edges[4] + 1),
            ]:
                sub = tdf[(tdf["opened_at"] >= lo) & (tdf["opened_at"] < hi)]
                wf_rows.append({
                    "pair": pair, "variant": v_id, "window": lbl, "trades": len(sub),
                    "win_rate_pct": round((sub["pnl"] > 0).mean() * 100.0, 2) if len(sub) else 0.0,
                    "net_pnl": round(float(sub["pnl"].sum()), 2) if len(sub) else 0.0,
                    "profit_factor": _pf(sub["pnl"]) if len(sub) else 0.0,
                })

        # Plot LONG vs SHORT for V1_1to2_BE18
        v1_df = pair_dfs["V1_1to2_BE18"][0]
        for side, col in [("LONG", "#ef4444"), ("SHORT", "#10b981")]:
            sub = v1_df[v1_df["side"] == side]
            axes[p_idx, 1].plot(pd.to_datetime(sub["closed_at"], unit="s", utc=True), sub["pnl"].cumsum(), label=f"{side} ({sub['pnl'].sum():+.0f})", color=col, lw=1.5)
        axes[p_idx, 0].set_title(f"{pair} Futures — Exit Variants Equity (USDT)")
        axes[p_idx, 0].legend(fontsize=8); axes[p_idx, 0].grid(True, alpha=0.3)
        axes[p_idx, 1].set_title(f"{pair} Futures V1 (1:2) — LONG vs SHORT Cum PnL")
        axes[p_idx, 1].axhline(0, color="gray", ls="--", lw=0.8); axes[p_idx, 1].legend(fontsize=8); axes[p_idx, 1].grid(True, alpha=0.3)

        # Save pair CSVs
        pair_cat = pd.concat([pair_dfs[v][0] for v, _, _ in variants], ignore_index=True)
        fname = "btc_futures_trades.csv" if "BTC" in pair else "eth_futures_trades.csv"
        pair_cat.to_csv(os.path.join(OUT_DIR, fname), index=False)

        # Cost sensitivity on V1_1to2_BE18 & V2_1to3_BE25
        for cm in (0.5, 1.0, 1.5, 2.0):
            tc_df, _ = run_s4_futures_detailed(pair, h1_in, h4_in, sigs_base, tp_r=2.0, be_r=1.8, cost_mult=cm)
            cost_rows.append({
                "pair": pair, "variant": "V1_1to2_BE18", "cost_mult": cm, "cost_status": "ESTIMATED",
                "gross_pnl": round(float(tc_df["gross_pnl"].sum()), 2),
                "fees": round(float(tc_df["fees"].sum()), 2), "slippage": round(float(tc_df["slippage"].sum()), 2),
                "funding": round(float(tc_df["funding"].sum()), 2), "net_pnl": round(float(tc_df["pnl"].sum()), 2),
                "profit_factor": _pf(tc_df["pnl"]),
            })

        if "BTC" in pair:
            v2_df, v2_meta = pair_dfs["V2_1to3_BE25"]
            v3_df, v3_meta = pair_dfs["V3_1to3_NoBE"]
            # Find first divergence trade
            div_idx = next((idx for idx in range(min(len(v2_df), len(v3_df))) if abs(v2_df.iloc[idx]["closed_at"] - v3_df.iloc[idx]["closed_at"]) > 1), None)
            anomaly_info["btc_v2_trades"] = len(v2_df)
            anomaly_info["btc_v3_trades"] = len(v3_df)
            anomaly_info["btc_v2_blocked_signals"] = v2_meta["blocked_signals_while_open"]
            anomaly_info["btc_v3_blocked_signals"] = v3_meta["blocked_signals_while_open"]
            anomaly_info["first_divergence_trade_index"] = div_idx
            if div_idx is not None:
                anomaly_info["v2_div_trade"] = v2_df.iloc[div_idx][["opened_at", "closed_at", "reason", "hold_hrs", "pnl"]].to_dict()
                anomaly_info["v3_div_trade"] = v3_df.iloc[div_idx][["opened_at", "closed_at", "reason", "hold_hrs", "pnl"]].to_dict()

    fig.tight_layout()
    fig.savefig(os.path.join(OUT_DIR, "stage33_equity_and_comparison.png"), dpi=135)
    plt.close(fig)

    forensics_df = pd.concat(all_forensics, ignore_index=True)
    forensics_df.to_csv(os.path.join(OUT_DIR, "stage33_trade_forensics.csv"), index=False)

    ls_df = group_stats(forensics_df, ["pair", "variant", "side"])
    et_df = group_stats(forensics_df, ["pair", "variant", "entry_type"])
    reg_df = group_stats(forensics_df[forensics_df["variant"] == "V1_1to2_BE18"], ["pair", "trend_regime", "side"])
    exit_df = pd.DataFrame(exit_comp)
    cost_df = pd.DataFrame(cost_rows)
    wf_df = pd.DataFrame(wf_rows)

    ls_df.to_csv(os.path.join(OUT_DIR, "stage33_long_short.csv"), index=False)
    et_df.to_csv(os.path.join(OUT_DIR, "stage33_entry_type.csv"), index=False)
    reg_df.to_csv(os.path.join(OUT_DIR, "stage33_regime_analysis.csv"), index=False)
    exit_df.to_csv(os.path.join(OUT_DIR, "stage33_exit_comparison.csv"), index=False)
    cost_df.to_csv(os.path.join(OUT_DIR, "stage33_cost_audit.csv"), index=False)
    wf_df.to_csv(os.path.join(OUT_DIR, "stage33_walkforward.csv"), index=False)
    pd.DataFrame(wk_rows).to_csv(os.path.join(OUT_DIR, "stage33_weekly.csv"), index=False)
    pd.DataFrame(mo_rows).to_csv(os.path.join(OUT_DIR, "stage33_monthly.csv"), index=False)
    exit_df.to_csv(os.path.join(OUT_DIR, "stage33_summary.csv"), index=False)

    with open(os.path.join(OUT_DIR, "stage33_summary.json"), "w", encoding="utf-8") as f:
        json.dump({"initial_capital": INIT_CAP, "anomaly_investigation": anomaly_info, "exit_comparison": exit_comp}, f, indent=2)

    print("Saved Stage 33 deliverables to:", OUT_DIR)
    print("\n=== ANOMALY INVESTIGATION (BTC V2 vs V3) ===")
    print(json.dumps(anomaly_info, indent=2))
    print("\n=== LONG vs SHORT (V1_1to2_BE18 & V2_1to3_BE25) ===")
    print(ls_df[ls_df["variant"].isin(["V1_1to2_BE18", "V2_1to3_BE25"])][["pair", "variant", "side", "trades", "win_rate_pct", "net_pnl", "profit_factor", "max_dd_pct", "avg_mae_r", "avg_mfe_r"]].to_string(index=False))
    print("\n=== ENTRY TYPE (V1_1to2_BE18) ===")
    print(et_df[et_df["variant"] == "V1_1to2_BE18"][["pair", "entry_type", "trades", "win_rate_pct", "net_pnl", "profit_factor", "avg_mae_r", "avg_mfe_r"]].to_string(index=False))
    print("\n=== REGIME x DIRECTION (V1_1to2_BE18) ===")
    print(reg_df[["pair", "trend_regime", "side", "trades", "win_rate_pct", "net_pnl", "profit_factor"]].to_string(index=False))
    print("\n=== COST SENSITIVITY (V1_1to2_BE18) ===")
    print(cost_df.to_string(index=False))


if __name__ == "__main__":
    main()
