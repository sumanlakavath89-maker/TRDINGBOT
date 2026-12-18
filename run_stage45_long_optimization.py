"""Stage 45 — Improve LONG Entry Strategy (SHORT Model Completely Locked, Read-Only)."""
import json
import os
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(REPO, "backtest_results", "stage45_long_entry_optimization")
sys.path.insert(0, REPO)

import accounting
import market_data
import strategy
import run_s4_4_regime_adaptive as s44
import run_stage41_exhausted_trend as s41
import run_stage43_optimization as s43

INIT_CAP = 20000.0
START_DATE = "2025-05-06"
END_DATE = "2026-12-08"


def build_stage45_features(h1: pd.DataFrame, h4: pd.DataFrame) -> tuple[list, dict]:
    """Causal 1H & 4H features including wick, higher-low, and alternative timing triggers."""
    sigs, meta = s43.build_rich_features(h1, h4)
    e20 = strategy.ema(h1["close"], 20).to_numpy()
    e50 = strategy.ema(h1["close"], 50).to_numpy()
    a14 = strategy.atr(h1, 14).to_numpy()
    adx14 = strategy.adx(h1, 14).to_numpy()

    e50_4 = strategy.ema(h4["close"], 50).to_numpy()
    e200_4 = strategy.ema(h4["close"], 200).to_numpy()
    c4 = h4["close"].to_numpy()
    h4_ts = h4["ts_sec"].to_numpy()

    h1_o = h1["open"].to_numpy()
    h1_h = h1["high"].to_numpy()
    h1_l = h1["low"].to_numpy()
    h1_c = h1["close"].to_numpy()
    h1_v = h1["volume"].to_numpy()
    h1_ts = h1["ts_sec"].to_numpy()

    timing_sigs = {}
    j4 = -1
    for i in range(60, len(h1)):
        bts = float(h1_ts[i])
        while j4 + 1 < len(h4_ts) and h4_ts[j4 + 1] + 10800.0 <= bts:
            j4 += 1
        if j4 + 1 < 210:
            continue
        p4 = float(c4[j4])
        reg = s44.h4_regime(p4, float(e50_4[j4]), float(e200_4[j4]))
        ax, a = float(adx14[i]), float(a14[i])
        if reg != "Bullish" or not (ax > 20.0) or not (e20[i] > e50[i]) or a <= 0:
            continue

        rng = max(1e-9, float(h1_h[i] - h1_l[i]))
        lwick_ratio = float((min(h1_o[i], h1_c[i]) - h1_l[i]) / rng)
        higher_low = float(h1_l[i - 3 : i + 1].min()) > float(h1_l[i - 14 : i - 3].min())
        ext_atr = float((h1_c[i] - e20[i]) / a)
        adx_mom = (ax < 25.0) or (ax - float(adx14[i - 3]) > 0.0)

        if i in meta and meta[i]["entry_type"] == "ema20_pullback":
            meta[i]["lower_wick_ratio"] = lwick_ratio
            meta[i]["higher_low"] = higher_low

        # Timing variants (causal at bar i close, subject to Stage 42 ADX Mom + Ext <= 1.5 ATR)
        if adx_mom and ext_atr <= 1.5:
            touch_reclaim = float(h1_l[i]) <= float(e20[i]) and float(h1_c[i]) > float(e20[i])
            pb_4b = float(h1_l[i - 3 : i + 1].min()) <= float(e20[i - 3 : i + 1].max()) and float(h1_c[i]) > float(e20[i])
            brk_prev_h = pb_4b and float(h1_c[i]) > float(h1_h[i - 1])
            timing_sigs[i] = {
                "T1_Touch": touch_reclaim,
                "T2_Rejection": touch_reclaim and lwick_ratio >= 0.30,
                "T3_ConfirmClose": pb_4b and float(h1_c[i]) > float(h1_c[i - 1]),
                "T4_BreakPullbackHigh": brk_prev_h,
                "atr": a,
            }
    return sigs, meta, timing_sigs


def run_timing_long(h1: pd.DataFrame, timing_sigs: dict, tkey: str, start_date: str = START_DATE, end_date: str = END_DATE) -> dict:
    """Run standalone LONG for timing variant tkey under exact Stage 42 1:3 No-BE rules."""
    fee, slip, fund = s44.FEE_PCT, s44.SLIP_PCT, s44.FUND_PCT
    start_ts = pd.Timestamp(start_date, tz="UTC").timestamp()
    end_ts = pd.Timestamp(end_date, tz="UTC").timestamp() + 86399.0

    h1_ts = h1["ts_sec"].to_numpy()
    h1_o, h1_h, h1_l, h1_c = h1["open"].to_numpy(), h1["high"].to_numpy(), h1["low"].to_numpy(), h1["close"].to_numpy()
    eq, pk, max_dd = INIT_CAP, INIT_CAP, 0.0
    open_pos, trades, eq_curve = None, [], []
    cur_day, day_start_eq, blocked_day = None, INIT_CAP, None

    for i in range(60, len(h1)):
        bts = float(h1_ts[i])
        if bts < start_ts or bts > end_ts:
            continue
        uday = int(bts // 86400)
        if uday != cur_day:
            cur_day = uday
            day_start_eq = eq if open_pos is None else (eq + (float(h1_o[i]) - open_pos["entry"]) * open_pos["qty"] - open_pos["ef"] - open_pos["es"] - accounting.calc_fee(h1_o[i], open_pos["qty"], fee) - accounting.calc_slippage(h1_o[i], open_pos["qty"], slip) - accounting.calc_funding(open_pos["entry"], open_pos["qty"], open_pos["opened_at"], bts, fund, "futures"))

        closed_bar = False
        if open_pos is not None:
            exited, exit_px, reason = False, None, None
            open_pos["mfe_px"] = max(open_pos["mfe_px"], max(0.0, float(h1_h[i]) - open_pos["entry"]))
            open_pos["mae_px"] = max(open_pos["mae_px"], max(0.0, open_pos["entry"] - float(h1_l[i])))
            if float(h1_l[i]) <= open_pos["stop"]:
                exit_px, reason, exited = min(float(h1_o[i]), open_pos["stop"]), "stop", True
            elif float(h1_h[i]) >= open_pos["tp"]:
                exit_px, reason, exited = open_pos["tp"], "take_profit", True
            if exited:
                closed_bar = True
                qty, entry = open_pos["qty"], open_pos["entry"]
                xf, xs = accounting.calc_fee(exit_px, qty, fee), accounting.calc_slippage(exit_px, qty, slip)
                fd = accounting.calc_funding(entry, qty, open_pos["opened_at"], bts, fund, "futures")
                gross = (float(exit_px) - entry) * qty
                net = gross - (open_pos["ef"] + xf) - (open_pos["es"] + xs) - fd
                eq += net
                r_d = open_pos["r_dist"]
                trades.append({"side": "LONG", "gross_pnl": gross, "fees": open_pos["ef"] + xf, "slippage": open_pos["es"] + xs, "funding": fd, "net_pnl": net, "realized_r": net / open_pos["risk_usdt"], "reason": reason, "mae_r": open_pos["mae_px"] / r_d, "mfe_r": open_pos["mfe_px"] / r_d, "loss_category": "winner" if net > 0 else "loss"})
                open_pos = None

        mtm = eq if open_pos is None else (eq + (float(h1_c[i]) - open_pos["entry"]) * open_pos["qty"] - open_pos["ef"] - open_pos["es"] - accounting.calc_fee(h1_c[i], open_pos["qty"], fee) - accounting.calc_slippage(h1_c[i], open_pos["qty"], slip) - accounting.calc_funding(open_pos["entry"], open_pos["qty"], open_pos["opened_at"], bts, fund, "futures"))
        if blocked_day != uday and day_start_eq > 0 and (mtm - day_start_eq) <= -day_start_eq * 0.05:
            blocked_day = uday
            if open_pos is not None:
                closed_bar = True
                open_pos = None
                mtm = eq

        if not closed_bar and open_pos is None and blocked_day != uday and eq > 0 and i in timing_sigs and timing_sigs[i][tkey]:
            entry = float(h1_c[i])
            stop, _, r_dist = strategy.swing_stop_and_tp(h1.iloc[max(0, i - 60) : i + 1], "LONG", entry, timing_sigs[i]["atr"], rr=3.0)
            if r_dist > 0:
                tp = entry + 3.0 * r_dist
                ch_rate = (fee + slip) / 100.0
                qty = min((eq * 0.005) / (r_dist + (entry + max(0.0, stop)) * ch_rate), eq * 3.0 / entry)
                if qty > 0:
                    open_pos = {"opened_at": bts, "entry": entry, "stop": stop, "tp": tp, "r_dist": r_dist, "qty": qty, "risk_usdt": eq * 0.005, "mae_px": 0.0, "mfe_px": 0.0, "ef": accounting.calc_fee(entry, qty, fee), "es": accounting.calc_slippage(entry, qty, slip)}

        pk = max(pk, mtm)
        max_dd = max(max_dd, (pk - mtm) / pk * 100.0 if pk > 0 else 0.0)
        eq_curve.append({"ts": bts, "equity": mtm, "dd_pct": (pk - mtm) / pk * 100.0 if pk > 0 else 0.0})
    return {"tdf": pd.DataFrame(trades), "eq_df": pd.DataFrame(eq_curve), "max_dd_pct": round(max_dd, 2)}


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    h1 = s44.load_btc_1h()
    h4 = market_data.resample_1h_to_4h(h1)
    h4["ts_sec"] = h4["time"].astype(float) / 1000.0
    sigs, meta, timing_sigs = build_stage45_features(h1, h4)

    def base_s42(m):
        return s41.long_filter_b(m) and s41.long_filter_c(m, 1.5)

    models = [
        ("Base_S42_LONG", base_s42),
        ("A_Strong_Candle_Body050", lambda m: base_s42(m) and m["bullish_candle"] and m["body_ratio"] >= 0.50),
        ("B_Fresh_Trend_4HSep_le_4pct", lambda m: base_s42(m) and m["h4_ema50_200_sep_pct"] <= 4.0),
        ("C_Bullish_Rejection_Wick030", lambda m: base_s42(m) and m["bullish_candle"] and m.get("lower_wick_ratio", 0.0) >= 0.30),
        ("D_Confirmed_Higher_Low", lambda m: base_s42(m) and m.get("higher_low", False)),
        ("E_ADX_Mom_plus_EMA20_Slope", lambda m: base_s42(m) and m["ema20_slope_3b_pct"] > 0.0),
        ("F_Vol_Confirmed_ge_1_1x", lambda m: base_s42(m) and m["vol_ratio"] >= 1.10),
        ("G_4H_Slope_gt_025_PB_le_1ATR", lambda m: base_s42(m) and m["h4_ema50_slope_5b_pct"] > 0.25 and m["pullback_depth_atr"] <= 1.0),
    ]

    wf_windows = [
        ("WF1 (2025-05-06..2025-09-30)", "2025-05-06", "2025-09-30"),
        ("WF2 (2025-10-01..2026-02-28)", "2025-10-01", "2026-02-28"),
        ("WF3 (2026-03-01..2026-07-31)", "2026-03-01", "2026-07-31"),
        ("WF4 (2026-08-01..2026-12-08)", "2026-08-01", "2026-12-08"),
    ]

    # Run Standalone LONG and Combined (with locked SHORT)
    comp_rows, wf_rows, runs_long, runs_comb = [], [], {}, {}
    sh_bench = s41.run_sim(h1, sigs, meta, s41.long_filter_a, "SHORT_Only_Bench", rr=3.0, be_r=None, sides=("SHORT",))
    sh_ts = set(sh_bench["tdf"]["opened_at_utc"])

    for mname, lfn in models:
        rl = s41.run_sim(h1, sigs, meta, lfn, f"{mname}_LONG", rr=3.0, be_r=None, sides=("LONG",))
        rc = s41.run_sim(h1, sigs, meta, lfn, f"{mname}_COMB", rr=3.0, be_r=None, sides=("LONG", "SHORT"))
        runs_long[mname], runs_comb[mname] = rl, rc

        sl = s41.summarize_exp(mname, rl)
        sc = s41.summarize_exp(mname, rc)
        lt = rl["tdf"]
        ct = rc["tdf"]
        ct_short_ts = set(ct[ct["side"] == "SHORT"]["opened_at_utc"])

        # Continuous IS/OOS on standalone LONG
        lty = lt.copy()
        lty["year"] = pd.to_datetime(lty["opened_at_utc"]).dt.year
        is_net = round(float(lty[lty["year"] == 2025]["net_pnl"].sum()), 2)
        oos_net = round(float(lty[lty["year"] == 2026]["net_pnl"].sum()), 2)

        pos_wf = 0
        for wlbl, sd, ed in wf_windows:
            rw = s41.run_sim(h1, sigs, meta, lfn, mname, rr=3.0, be_r=None, start_date=sd, end_date=ed, sides=("LONG",))
            wsum = s41.summarize_exp(mname, rw)
            if wsum["long_net_pnl"] > 0:
                pos_wf += 1
            wf_rows.append({"window": wlbl, **wsum})

        comp_rows.append({
            "model": mname,
            "standalone_long_trades": sl["long_trades"],
            "standalone_long_wr": sl["long_wr_pct"],
            "standalone_long_gross": round(float(lt["gross_pnl"].sum()), 2) if len(lt) else 0.0,
            "standalone_long_net": sl["long_net_pnl"],
            "standalone_long_pf": sl["long_pf"],
            "standalone_long_avg_r": sl["long_avg_r"],
            "standalone_long_dd": sl["max_dd_pct"],
            "standalone_long_mae_r": round(float(lt["mae_r"].mean()), 3) if len(lt) else 0.0,
            "standalone_long_mfe_r": round(float(lt["mfe_r"].mean()), 3) if len(lt) else 0.0,
            "standalone_IS_2025": is_net,
            "standalone_OOS_2026": oos_net,
            "standalone_wf_pos_folds": pos_wf,
            "comb_trades": sc["overall_trades"],
            "comb_net": sc["overall_net_pnl"],
            "comb_pf": sc["overall_pf"],
            "comb_dd": sc["max_dd_pct"],
            "comb_short_net": sc["short_net_pnl"],
            "short_blocked_cnt": len(sh_ts - ct_short_ts),
        })

    # Check if any model A..G achieved positive standalone LONG net & PF > 1.05
    validated = [r["model"] for r in comp_rows[1:] if r["standalone_long_net"] > 0 and r["standalone_long_pf"] > 1.05]
    fn_map = dict(models)
    if len(validated) >= 2:
        h_fn = lambda m: all(fn_map[k](m) for k in validated)
        fn_map["H_Combined_Validated"] = h_fn
        rl_h = s41.run_sim(h1, sigs, meta, h_fn, "H_Combined_Validated_LONG", rr=3.0, be_r=None, sides=("LONG",))
        rc_h = s41.run_sim(h1, sigs, meta, h_fn, "H_Combined_Validated_COMB", rr=3.0, be_r=None, sides=("LONG", "SHORT"))
        runs_long["H_Combined_Validated"], runs_comb["H_Combined_Validated"] = rl_h, rc_h
        sl_h, sc_h = s41.summarize_exp("H_Combined_Validated", rl_h), s41.summarize_exp("H_Combined_Validated", rc_h)
        lt_h, ct_h = rl_h["tdf"], rc_h["tdf"]
        lty_h = lt_h.copy()
        lty_h["year"] = pd.to_datetime(lty_h["opened_at_utc"]).dt.year
        pos_wf_h = 0
        for wlbl, sd, ed in wf_windows:
            rw = s41.run_sim(h1, sigs, meta, h_fn, "H_Combined_Validated", rr=3.0, be_r=None, start_date=sd, end_date=ed, sides=("LONG",))
            wsum = s41.summarize_exp("H_Combined_Validated", rw)
            if wsum["long_net_pnl"] > 0:
                pos_wf_h += 1
            wf_rows.append({"window": wlbl, **wsum})
        comp_rows.append({
            "model": "H_Combined_Validated", "standalone_long_trades": sl_h["long_trades"], "standalone_long_wr": sl_h["long_wr_pct"],
            "standalone_long_gross": round(float(lt_h["gross_pnl"].sum()), 2), "standalone_long_net": sl_h["long_net_pnl"],
            "standalone_long_pf": sl_h["long_pf"], "standalone_long_avg_r": sl_h["long_avg_r"], "standalone_long_dd": sl_h["max_dd_pct"],
            "standalone_long_mae_r": round(float(lt_h["mae_r"].mean()), 3), "standalone_long_mfe_r": round(float(lt_h["mfe_r"].mean()), 3),
            "standalone_IS_2025": round(float(lty_h[lty_h["year"] == 2025]["net_pnl"].sum()), 2),
            "standalone_OOS_2026": round(float(lty_h[lty_h["year"] == 2026]["net_pnl"].sum()), 2),
            "standalone_wf_pos_folds": pos_wf_h,
            "comb_trades": sc_h["overall_trades"], "comb_net": sc_h["overall_net_pnl"], "comb_pf": sc_h["overall_pf"], "comb_dd": sc_h["max_dd_pct"],
            "comb_short_net": sc_h["short_net_pnl"], "short_blocked_cnt": len(sh_ts - set(ct_h[ct_h["side"] == "SHORT"]["opened_at_utc"])),
        })

    # Entry timing tests
    timing_rows = []
    for tkey in ["T1_Touch", "T2_Rejection", "T3_ConfirmClose", "T4_BreakPullbackHigh"]:
        rt = run_timing_long(h1, timing_sigs, tkey)
        st = s41.summarize_exp(tkey, rt)
        timing_rows.append({"timing_mode": tkey, "trades": st["long_trades"], "wr_pct": st["long_wr_pct"], "net_pnl": st["long_net_pnl"], "pf": st["long_pf"], "avg_r": st["long_avg_r"], "max_dd_pct": st["max_dd_pct"]})

    # Cost sensitivity on Base, best standalone LONG model, and SHORT-only
    best_m = max(comp_rows, key=lambda r: r["standalone_long_net"])["model"]
    cs_rows = []
    fee_old, slip_old, fund_old = s44.FEE_PCT, s44.SLIP_PCT, s44.FUND_PCT
    for lbl, lfn, sides in [("SHORT_Only_Bench", s41.long_filter_a, ("SHORT",)), (best_m, fn_map[best_m], ("LONG",)), (f"{best_m}_COMB", fn_map[best_m], ("LONG", "SHORT"))]:
        for mult in [1.0, 1.5, 2.0]:
            s44.FEE_PCT, s44.SLIP_PCT, s44.FUND_PCT = fee_old * mult, slip_old * mult, fund_old * mult
            rc = s41.run_sim(h1, sigs, meta, lfn, lbl, rr=3.0, be_r=None, sides=sides)
            cs_rows.append({"model": lbl, "cost_mult": mult, "cost_status": "ESTIMATED", **s41.summarize_exp(lbl, rc)})
    s44.FEE_PCT, s44.SLIP_PCT, s44.FUND_PCT = fee_old, slip_old, fund_old

    comp_df = pd.DataFrame(comp_rows)
    comp_df.to_csv(os.path.join(OUT_DIR, "stage45_model_comparison.csv"), index=False)
    pd.DataFrame(timing_rows).to_csv(os.path.join(OUT_DIR, "stage45_timing_comparison.csv"), index=False)
    pd.DataFrame(wf_rows).to_csv(os.path.join(OUT_DIR, "stage45_walkforward.csv"), index=False)
    pd.DataFrame(cs_rows).to_csv(os.path.join(OUT_DIR, "stage45_cost_sensitivity.csv"), index=False)

    # Monthly & Weekly for best standalone LONG model + SHORT-only
    runs_long[best_m]["tdf"].groupby("month", as_index=False).agg(trades=("net_pnl", "count"), wins=("net_pnl", lambda s: int((s > 0).sum())), net_pnl=("net_pnl", "sum")).to_csv(os.path.join(OUT_DIR, "stage45_monthly.csv"), index=False)
    runs_long[best_m]["tdf"].groupby("week", as_index=False).agg(trades=("net_pnl", "count"), net_pnl=("net_pnl", "sum")).to_csv(os.path.join(OUT_DIR, "stage45_weekly.csv"), index=False)

    # Equity & DD chart
    fig, axes = plt.subplots(2, 1, figsize=(11, 7.2), sharex=True)
    for lbl, obj, col in [
        ("SHORT-Only Benchmark (A)", sh_bench, "#16a34a"),
        (f"{best_m} (Standalone LONG)", runs_long[best_m], "#2563eb"),
        (f"{best_m} (Combined)", runs_comb[best_m], "#0f172a"),
        ("Base S42 LONG (Standalone)", runs_long["Base_S42_LONG"], "#dc2626"),
    ]:
        eqd = obj["eq_df"]
        dt = pd.to_datetime(eqd["ts"], unit="s", utc=True)
        axes[0].plot(dt, eqd["equity"], label=f"{lbl} (DD {obj['max_dd_pct']}%)", color=col, linewidth=1.5)
        axes[1].plot(dt, -eqd["dd_pct"], label=lbl, color=col, linewidth=1.1)
    axes[0].axhline(INIT_CAP, color="#64748b", linestyle="--", linewidth=0.9)
    axes[0].set_title("Stage 45: LONG Entry Models vs. Locked SHORT-Only Benchmark")
    axes[0].set_ylabel("Equity (USDT)")
    axes[0].legend(fontsize=8.5)
    axes[0].grid(alpha=0.3)
    axes[1].set_ylabel("Drawdown (%)")
    axes[1].grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "stage45_equity_and_drawdown.png"), dpi=140)
    plt.close()

    with open(os.path.join(OUT_DIR, "stage45_summary.json"), "w") as f:
        json.dump({"validated_for_H": validated, "best_standalone_long": best_m, "comparison": comp_rows, "timing": timing_rows, "cost_sensitivity": cs_rows}, f, indent=2)

    print("=== STAGE 45 MODEL COMPARISON ===")
    print(comp_df[["model", "standalone_long_trades", "standalone_long_wr", "standalone_long_net", "standalone_long_pf", "standalone_long_dd", "standalone_IS_2025", "standalone_OOS_2026", "standalone_wf_pos_folds", "comb_net", "comb_pf", "comb_dd", "short_blocked_cnt"]].to_string(index=False))
    print("\n=== ENTRY TIMING COMPARISON ===")
    print(pd.DataFrame(timing_rows).to_string(index=False))
    print("\n=== VALIDATED FOR H (net>0 & PF>1.05) ===", validated)
    print("=== COST SENSITIVITY ===")
    print(pd.DataFrame(cs_rows)[["model", "cost_mult", "overall_net_pnl", "overall_pf", "max_dd_pct"]].to_string(index=False))


if __name__ == "__main__":
    main()
