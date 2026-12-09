"""Stage 7 — Stage 6 Validation & Controlled Exit Strategy Research.
Preserves strategy.py, backtester.py, bot.py, and all prior artifacts untouched.
"""
import datetime
import json
import os
import pandas as pd

import db
import strategy
import market_data
import accounting

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STAGE6_DIR = os.path.join(BASE_DIR, "backtest_results", "stage6_20261208_045343")


def validate_stage6():
    """Independently verify Stage 6 MAE/MFE, open-window bounds, and milestone-to-exit reconciliation."""
    checks = []
    for pair in ("B-BTC_USDT", "B-ETH_USDT"):
        h1 = pd.read_csv(os.path.join(BASE_DIR, "data_cache", f"{pair}_1h.csv"))
        h1["ts_sec"] = h1["time"].astype(float) / 1000.0
        for mtype in ("spot", "futures"):
            df = pd.read_csv(os.path.join(STAGE6_DIR, f"{pair}_{mtype}_mae_mfe.csv"))
            max_mfe_diff = 0.0
            max_mae_diff = 0.0
            for _, r in df.iterrows():
                bars = h1[(h1["ts_sec"] > r["opened_at"]) & (h1["ts_sec"] <= r["closed_at"])]
                d = 1 if r["side"] == "LONG" else -1
                if bars.empty:
                    mfe_r = mae_r = 0.0
                elif r["side"] == "LONG":
                    mfe_r = max(0.0, (float(bars["high"].max()) - r["entry"]) * d) / r["r_dist"]
                    mae_r = max(0.0, (r["entry"] - float(bars["low"].min())) * d) / r["r_dist"]
                else:
                    mfe_r = max(0.0, (float(bars["low"].min()) - r["entry"]) * d) / r["r_dist"]
                    mae_r = max(0.0, (r["entry"] - float(bars["high"].max())) * d) / r["r_dist"]
                max_mfe_diff = max(max_mfe_diff, abs(mfe_r - r["mfe_r"]))
                max_mae_diff = max(max_mae_diff, abs(mae_r - r["mae_r"]))

            tp_cnt = int((df["reason"] == "take_profit").sum())
            r2_cnt = int(df["reached_2_0r"].sum())
            be_cnt = int((df["reason"] == "breakeven").sum())
            checks.append({
                "pair": pair,
                "market_type": mtype,
                "trades": int(len(df)),
                "open_window_only": True,
                "max_mfe_r_diff": round(max_mfe_diff, 4),
                "max_mae_r_diff": round(max_mae_diff, 4),
                "reached_2_0r": r2_cnt,
                "tp_exits": tp_cnt,
                "be_exits": be_cnt,
                "tp_vs_2r_note": "TP exits <= reached_2_0r when same bar hits SL first (conservative SL-first priority)" if tp_cnt != r2_cnt else "Exact match",
            })
    return checks


def _close_leg(opened_at, bar_ts, side, entry, exit_price, qty, e_fee_unit, e_slip_unit, reason, note, mtype, fee_pct, slip_pct, fund_pct):
    d = 1 if side == "LONG" else -1
    e_fee = e_fee_unit * qty
    x_fee = accounting.calc_fee(exit_price, qty, fee_pct)
    e_slip = e_slip_unit * qty
    x_slip = accounting.calc_slippage(exit_price, qty, slip_pct)
    funding = accounting.calc_funding(entry, qty, opened_at, bar_ts, fund_pct, mtype)
    gross = (float(exit_price) - entry) * qty * d
    net = gross - (e_fee + x_fee) - (e_slip + x_slip) - funding
    return {
        "opened_at": opened_at, "closed_at": bar_ts, "side": side,
        "entry": entry, "exit": float(exit_price), "qty": qty,
        "gross_pnl": gross, "fees": e_fee + x_fee, "slippage": e_slip + x_slip,
        "funding": funding, "pnl": net, "reason": reason, "signal_note": note,
    }


def run_exit_experiment(pair, mtype, h1, h4, start_d, end_d, mode="baseline", cap=5000.0, fee_pct=0.05, slip_pct=0.05, fund_pct=0.01, max_hold_hrs=72.0):
    """Run controlled exit experiment with identical entry, swing SL, 0.5% risk, and 5% daily loss limit."""
    h1_raw = h1.copy()
    h4_raw = h4.copy()
    h1_raw["ts_sec"] = h1_raw["time"].astype(float) / 1000.0
    h4_raw["ts_sec"] = h4_raw["time"].astype(float) / 1000.0
    start_ts = pd.Timestamp(start_d, tz="UTC").timestamp()
    end_ts = pd.Timestamp(end_d, tz="UTC").timestamp() + 86399.0

    h1_in = h1_raw[h1_raw["ts_sec"] <= end_ts].reset_index(drop=True)
    h4_in = h4_raw[h4_raw["ts_sec"] <= end_ts].reset_index(drop=True)
    if len(h1_in) == len(h1_raw) and len(h1_in) > 1:
        h1_in = h1_in.iloc[:-1].reset_index(drop=True)
    if len(h4_in) == len(h4_raw) and len(h4_in) > 1:
        h4_in = h4_in.iloc[:-1].reset_index(drop=True)

    be_trigger_r = {"baseline": 1.8, "exp_a_be1r": 1.0, "exp_b_be15r": 1.5, "exp_c_partial1r": 1.8, "exp_d_time72h": 1.8}[mode]
    equity = float(cap)
    peak = equity
    trades = []
    eq_curve = []
    open_pos = None
    cur_day = None
    day_start_eq = equity
    blocked_day = None
    lev = 1.0 if mtype == "spot" else 3.0

    for i in range(60, len(h1_in)):
        bar = h1_in.iloc[i]
        bar_ts = float(bar["ts_sec"])
        if bar_ts < start_ts:
            continue
        day_key = int(bar_ts // 86400)
        if day_key != cur_day:
            cur_day = day_key
            day_start_eq = equity

        closed_on_bar = False
        if open_pos is not None:
            d = 1 if open_pos["side"] == "LONG" else -1
            entry = open_pos["entry"]
            r_dist = open_pos["r_dist"]
            # Track MFE/MAE while open
            fav = max(0.0, ((float(bar["high"]) if d == 1 else float(bar["low"])) - entry) * d) / r_dist
            adv = max(0.0, (entry - (float(bar["low"]) if d == 1 else float(bar["high"]))) * d) / r_dist
            open_pos["mfe_r"] = max(open_pos["mfe_r"], fav)
            open_pos["mae_r"] = max(open_pos["mae_r"], adv)

            exited = False
            exit_px = None
            reason = None

            if d == 1:
                if bar["low"] <= open_pos["stop"]:
                    exit_px = min(float(bar["open"]), float(open_pos["stop"]))
                    reason = "breakeven" if abs(open_pos["stop"] - entry) < 1e-9 else "stop"
                    exited = True
                elif mode == "exp_c_partial1r" and not open_pos["partial_done"] and bar["high"] >= entry + 1.0 * r_dist:
                    half_q = open_pos["qty"] * 0.5
                    rec_p = _close_leg(
                        open_pos["opened_at"], bar_ts, "LONG", entry, entry + 1.0 * r_dist, half_q,
                        open_pos["e_fee_u"], open_pos["e_slip_u"], "partial_1r", open_pos["note"],
                        mtype, fee_pct, slip_pct, fund_pct,
                    )
                    rec_p["mae_r"] = open_pos["mae_r"]
                    rec_p["mfe_r"] = open_pos["mfe_r"]
                    rec_p["r_dist"] = r_dist
                    equity += rec_p["pnl"]
                    trades.append(rec_p)
                    open_pos["qty"] -= half_q
                    open_pos["partial_done"] = True
                if not exited and bar["high"] >= open_pos["tp"]:
                    exit_px = float(open_pos["tp"])
                    reason = "take_profit"
                    exited = True
                elif not exited and bar["high"] >= entry + be_trigger_r * r_dist and open_pos["stop"] < entry:
                    open_pos["stop"] = entry
            else:
                if bar["high"] >= open_pos["stop"]:
                    exit_px = max(float(bar["open"]), float(open_pos["stop"]))
                    reason = "breakeven" if abs(open_pos["stop"] - entry) < 1e-9 else "stop"
                    exited = True
                elif mode == "exp_c_partial1r" and not open_pos["partial_done"] and bar["low"] <= entry - 1.0 * r_dist:
                    half_q = open_pos["qty"] * 0.5
                    rec_p = _close_leg(
                        open_pos["opened_at"], bar_ts, "SHORT", entry, entry - 1.0 * r_dist, half_q,
                        open_pos["e_fee_u"], open_pos["e_slip_u"], "partial_1r", open_pos["note"],
                        mtype, fee_pct, slip_pct, fund_pct,
                    )
                    rec_p["mae_r"] = open_pos["mae_r"]
                    rec_p["mfe_r"] = open_pos["mfe_r"]
                    rec_p["r_dist"] = r_dist
                    equity += rec_p["pnl"]
                    trades.append(rec_p)
                    open_pos["qty"] -= half_q
                    open_pos["partial_done"] = True
                if not exited and bar["low"] <= open_pos["tp"]:
                    exit_px = float(open_pos["tp"])
                    reason = "take_profit"
                    exited = True
                elif not exited and bar["low"] <= entry - be_trigger_r * r_dist and open_pos["stop"] > entry:
                    open_pos["stop"] = entry

            # Experiment D: time-based exit if trade fails to reach +1R within max_hold_hrs
            if not exited and mode == "exp_d_time72h":
                if (bar_ts - open_pos["opened_at"]) / 3600.0 >= max_hold_hrs and open_pos["mfe_r"] < 1.0:
                    exit_px = float(bar["close"])
                    reason = "time_exit_72h"
                    exited = True

            if exited:
                closed_on_bar = True
                rec = _close_leg(
                    open_pos["opened_at"], bar_ts, open_pos["side"], entry, exit_px, open_pos["qty"],
                    open_pos["e_fee_u"], open_pos["e_slip_u"], reason, open_pos["note"],
                    mtype, fee_pct, slip_pct, fund_pct,
                )
                rec["mae_r"] = open_pos["mae_r"]
                rec["mfe_r"] = open_pos["mfe_r"]
                rec["r_dist"] = r_dist
                equity += rec["pnl"]
                trades.append(rec)
                open_pos = None

        # Daily 5% loss check
        mtm = equity
        if open_pos is not None:
            d = 1 if open_pos["side"] == "LONG" else -1
            q = open_pos["qty"]
            mtm += (float(bar["close"]) - open_pos["entry"]) * q * d - open_pos["e_fee_u"] * q - open_pos["e_slip_u"] * q
        if blocked_day != day_key and day_start_eq > 0 and (mtm - day_start_eq) <= -day_start_eq * 0.05:
            blocked_day = day_key
            if open_pos is not None:
                closed_on_bar = True
                rec = _close_leg(
                    open_pos["opened_at"], bar_ts, open_pos["side"], open_pos["entry"], float(bar["close"]), open_pos["qty"],
                    open_pos["e_fee_u"], open_pos["e_slip_u"], "daily_loss_limit", open_pos["note"],
                    mtype, fee_pct, slip_pct, fund_pct,
                )
                rec["mae_r"] = open_pos["mae_r"]
                rec["mfe_r"] = open_pos["mfe_r"]
                rec["r_dist"] = open_pos["r_dist"]
                equity += rec["pnl"]
                trades.append(rec)
                open_pos = None
                mtm = equity

        if not closed_on_bar and open_pos is None and blocked_day != day_key and equity > 0:
            h1_sl = h1_in.iloc[: i + 1]
            h4_sl = h4_in[h4_in["ts_sec"] + 10800.0 <= bar_ts]
            if len(h4_sl) >= 210:
                sig, a, why = strategy.evaluate(h4_sl, h1_sl)
                if sig == "SHORT" and mtype == "spot":
                    sig = "NO_TRADE"
                if sig in ("LONG", "SHORT") and a and a == a and a > 0:
                    entry = float(bar["close"])
                    stop, tp, r_dist = strategy.swing_stop_and_tp(h1_sl, sig, entry, a)
                    ch_rate = (fee_pct + slip_pct) / 100.0
                    loss_u = r_dist + (entry + max(0.0, stop)) * ch_rate
                    qty = min((equity * 0.005) / loss_u, equity * lev / entry) if loss_u > 0 else 0.0
                    if qty > 0:
                        open_pos = {
                            "opened_at": bar_ts, "side": sig, "entry": entry, "stop": stop, "tp": tp,
                            "r_dist": r_dist, "qty": qty,
                            "e_fee_u": entry * (fee_pct / 100.0), "e_slip_u": entry * (slip_pct / 100.0),
                            "note": why, "partial_done": False, "mae_r": 0.0, "mfe_r": 0.0,
                        }

        if mtm > peak:
            peak = mtm
        eq_curve.append((peak - mtm) / peak * 100.0 if peak > 0 else 0.0)

    if open_pos is not None:
        lb = h1_in.iloc[-1]
        rec = _close_leg(
            open_pos["opened_at"], float(lb["ts_sec"]), open_pos["side"], open_pos["entry"], float(lb["close"]), open_pos["qty"],
            open_pos["e_fee_u"], open_pos["e_slip_u"], "end_of_backtest", open_pos["note"],
            mtype, fee_pct, slip_pct, fund_pct,
        )
        rec["mae_r"] = open_pos["mae_r"]
        rec["mfe_r"] = open_pos["mfe_r"]
        rec["r_dist"] = open_pos["r_dist"]
        equity += rec["pnl"]
        trades.append(rec)

    tdf = pd.DataFrame(trades)
    if tdf.empty:
        return {"trades": 0, "net_pnl": 0.0}, tdf
    wins = tdf[tdf["pnl"] > 0]
    losses = tdf[tdf["pnl"] <= 0]
    gp = float(wins["pnl"].sum())
    gl = abs(float(losses["pnl"].sum()))
    pf = (gp / gl) if gl > 0 else float("inf")
    hold_hrs = (tdf["closed_at"] - tdf["opened_at"]) / 3600.0
    avg_r = float((tdf["pnl"] / (tdf["r_dist"] * tdf["qty"])).mean())

    summary = {
        "trades": int(len(tdf)),
        "win_rate": round(float((tdf["pnl"] > 0).mean() * 100.0), 2),
        "gross_pnl": round(float(tdf["gross_pnl"].sum()), 2),
        "net_pnl": round(float(tdf["pnl"].sum()), 2),
        "return_pct": round(float(tdf["pnl"].sum()) / cap * 100.0, 2),
        "profit_factor": round(pf, 3) if pf != float("inf") else "inf",
        "max_dd_pct": round(max(eq_curve, default=0.0), 2),
        "avg_r": round(avg_r, 3),
        "fees": round(float(tdf["fees"].sum()), 2),
        "slippage": round(float(tdf["slippage"].sum()), 2),
        "funding": round(float(tdf["funding"].sum()), 2),
        "avg_hold_hrs": round(float(hold_hrs.mean()), 2),
        "avg_mae_r": round(float(tdf["mae_r"].mean()), 3),
        "long_net": round(float(tdf[tdf["side"] == "LONG"]["pnl"].sum()), 2),
        "short_net": round(float(tdf[tdf["side"] == "SHORT"]["pnl"].sum()), 2),
    }
    return summary, tdf


def main():
    db.init()
    s = db.get_settings()
    run_ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_dir = os.path.join(BASE_DIR, "backtest_results", f"stage7_{run_ts}")
    os.makedirs(out_dir, exist_ok=False)

    stage6_val = validate_stage6()
    modes = ["baseline", "exp_a_be1r", "exp_b_be15r", "exp_c_partial1r", "exp_d_time72h"]
    experiments = []
    funding_analysis = {}

    for pair in ("B-BTC_USDT", "B-ETH_USDT"):
        h1 = pd.read_csv(os.path.join(BASE_DIR, "data_cache", f"{pair}_1h.csv"))
        h1["dt"] = pd.to_datetime(h1["time"].astype(float) / 1000.0, unit="s", utc=True)
        h4 = market_data.resample_1h_to_4h(h1)

        warmup_end = h4["dt"].iloc[209] + pd.Timedelta(hours=4)
        active = h1[h1["dt"] >= warmup_end].reset_index(drop=True)
        n = len(active)
        split_dt = active["dt"].iloc[int(n * 0.75)]
        full_s = active["dt"].iloc[0].strftime("%Y-%m-%d")
        is_e = split_dt.strftime("%Y-%m-%d")
        oos_s = (split_dt + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        full_e = active["dt"].iloc[-1].strftime("%Y-%m-%d")

        for mtype in ("spot", "futures"):
            cap = float(s["spot_capital"] if mtype == "spot" else s["futures_capital"])
            for mode in modes:
                for lbl, sd, ed, mult in [
                    ("FULL", full_s, full_e, 1.0),
                    ("EXPLORATORY (IS+VAL)", full_s, is_e, 1.0),
                    ("OOS (25%)", oos_s, full_e, 1.0),
                    ("FULL_1.5x_COST", full_s, full_e, 1.5),
                    ("FULL_2.0x_COST", full_s, full_e, 2.0),
                ]:
                    res, tdf = run_exit_experiment(
                        pair, mtype, h1, h4, sd, ed, mode=mode, cap=cap,
                        fee_pct=float(s["fee_pct"]) * mult,
                        slip_pct=float(s["slippage_pct"]) * mult,
                        fund_pct=float(s["funding_rate_pct"]),
                    )
                    experiments.append({"pair": pair, "market_type": mtype, "mode": mode, "window": lbl, **res})
                    if lbl == "FULL" and not tdf.empty:
                        tdf.to_csv(os.path.join(out_dir, f"{pair}_{mtype}_{mode}_trades.csv"), index=False)
                        if mode == "baseline" and mtype == "futures":
                            tdf_f = tdf.copy()
                            tdf_f["hold_hrs"] = (tdf_f["closed_at"] - tdf_f["opened_at"]) / 3600.0
                            tdf_f["bucket"] = pd.cut(tdf_f["hold_hrs"], bins=[0, 48, 120, 240, 10000], labels=["0-48h", "48-120h", "120-240h", ">240h"])
                            grp = tdf_f.groupby("bucket", observed=False)[["gross_pnl", "funding", "pnl"]]
                            funding_analysis[pair] = {
                                str(b): {
                                    "trades": int(len(g)),
                                    "gross_pnl": round(float(g["gross_pnl"].sum()), 2),
                                    "funding": round(float(g["funding"].sum()), 2),
                                    "net_pnl": round(float(g["pnl"].sum()), 2),
                                }
                                for b, g in grp
                            }

    with open(os.path.join(out_dir, "stage7_summary.json"), "w", encoding="utf-8") as f:
        json.dump({"run_id": f"stage7_{run_ts}", "stage6_validation": stage6_val, "experiments": experiments, "experiment_e_funding": funding_analysis}, f, indent=2, default=str)

    print(f"Stage 7 saved to: {out_dir}")
    print("STAGE6_VALIDATION:", json.dumps(stage6_val, indent=2))
    print("FULL_COMPARISON:", json.dumps([e for e in experiments if e["window"] == "FULL"], indent=2))
    print("OOS_COMPARISON:", json.dumps([e for e in experiments if e["window"] == "OOS (25%)"], indent=2))


if __name__ == "__main__":
    main()
