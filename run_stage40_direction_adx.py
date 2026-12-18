"""Stage 40 — Direction-Specific ADX Filter Backtest (LONG 20-27, SHORT 25-35, Read-Only)."""
import json
import os
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(REPO, "backtest_results", "stage40_direction_specific_adx")
sys.path.insert(0, REPO)

import accounting
import market_data
import strategy
import run_s4_4_regime_adaptive as s44

INIT_CAP = s44.INIT_CAP
START_DATE = s44.START_DATE
END_DATE = s44.END_DATE


def run_s40(
    h1: pd.DataFrame,
    sigs: list,
    meta: dict,
    sides: tuple[str, ...],
    long_adx: tuple[float, float | None] = (20.0, 27.0),
    short_adx: tuple[float, float | None] = (25.0, 35.0),
    label: str = "Stage40_Combined",
    cost_mult: float = 1.0,
    start_date: str = START_DATE,
    end_date: str = END_DATE,
    log_signals: bool = False,
) -> dict:
    fee = s44.FEE_PCT * cost_mult
    slip = s44.SLIP_PCT * cost_mult
    fund = s44.FUND_PCT * cost_mult
    start_ts = pd.Timestamp(start_date, tz="UTC").timestamp()
    end_ts = pd.Timestamp(end_date, tz="UTC").timestamp() + 86399.0

    h1_ts = h1["ts_sec"].to_numpy()
    h1_open = h1["open"].to_numpy()
    h1_high = h1["high"].to_numpy()
    h1_low = h1["low"].to_numpy()
    h1_close = h1["close"].to_numpy()

    eq, pk, max_dd = INIT_CAP, INIT_CAP, 0.0
    open_pos, trades, eq_curve, sig_logs = None, [], [], []
    cur_day, day_start_eq, blocked_day = None, INIT_CAP, None
    last_bts, last_close = None, None

    for i in range(60, len(h1)):
        bts = float(h1_ts[i])
        if bts < start_ts or bts > end_ts:
            continue
        last_bts, last_close = bts, float(h1_close[i])

        uday = int(bts // 86400)
        if uday != cur_day:
            cur_day = uday
            if open_pos is None:
                day_start_eq = eq
            else:
                d = 1 if open_pos["side"] == "LONG" else -1
                q, ent = open_pos["qty"], open_pos["entry"]
                mtm_o = eq + (float(h1_open[i]) - ent) * q * d - open_pos["ef"] - open_pos["es"]
                mtm_o -= accounting.calc_fee(h1_open[i], q, fee) + accounting.calc_slippage(h1_open[i], q, slip)
                mtm_o -= accounting.calc_funding(ent, q, open_pos["opened_at"], bts, fund, "futures")
                day_start_eq = mtm_o

        closed_bar = False
        if open_pos is not None:
            exited, exit_px, reason = False, None, None
            d = 1 if open_pos["side"] == "LONG" else -1
            fav_px = max(0.0, float(h1_high[i]) - open_pos["entry"]) if d == 1 else max(0.0, open_pos["entry"] - float(h1_low[i]))
            adv_px = max(0.0, open_pos["entry"] - float(h1_low[i])) if d == 1 else max(0.0, float(h1_high[i]) - open_pos["entry"])
            open_pos["mfe_px"] = max(open_pos["mfe_px"], fav_px)
            open_pos["mae_px"] = max(open_pos["mae_px"], adv_px)

            if open_pos["side"] == "LONG":
                if float(h1_low[i]) <= open_pos["stop"]:
                    exit_px, reason, exited = min(float(h1_open[i]), open_pos["stop"]), "stop", True
                elif float(h1_high[i]) >= open_pos["tp"]:
                    exit_px, reason, exited = open_pos["tp"], "take_profit", True
            else:
                if float(h1_high[i]) >= open_pos["stop"]:
                    exit_px, reason, exited = max(float(h1_open[i]), open_pos["stop"]), "stop", True
                elif float(h1_low[i]) <= open_pos["tp"]:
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
                risk_usdt = open_pos["risk_usdt"]
                dt_open = pd.to_datetime(open_pos["opened_at"], unit="s", utc=True)
                trades.append({
                    "config": label,
                    "trade_id": f"{label}-{len(trades)+1:02d}",
                    "side": open_pos["side"],
                    "opened_at_utc": dt_open.strftime("%Y-%m-%d %H:%M"),
                    "closed_at_utc": pd.to_datetime(bts, unit="s", utc=True).strftime("%Y-%m-%d %H:%M"),
                    "month": dt_open.strftime("%Y-%m"),
                    "entry": round(entry, 2),
                    "exit": round(float(exit_px), 2),
                    "sl": round(open_pos["stop"], 2),
                    "tp": round(open_pos["tp"], 2),
                    "qty": qty,
                    "notional": round(entry * qty, 2),
                    "gross_pnl": round(gross, 2),
                    "fees": round(fees, 2),
                    "slippage": round(slp, 2),
                    "funding": round(fd, 2),
                    "net_pnl": round(net, 2),
                    "realized_r": round(net / risk_usdt, 3) if risk_usdt > 0 else 0.0,
                    "reason": reason,
                    "hold_hrs": round((bts - open_pos["opened_at"]) / 3600.0, 1),
                    "mae_r": round(open_pos["mae_px"] / r_d, 3) if r_d > 0 else 0.0,
                    "mfe_r": round(open_pos["mfe_px"] / r_d, 3) if r_d > 0 else 0.0,
                    **open_pos["meta"],
                })
                open_pos = None

        mtm = eq
        if open_pos is not None:
            d = 1 if open_pos["side"] == "LONG" else -1
            q, ent = open_pos["qty"], open_pos["entry"]
            mtm = eq + (float(h1_close[i]) - ent) * q * d - open_pos["ef"] - open_pos["es"]
            mtm -= accounting.calc_fee(h1_close[i], q, fee) + accounting.calc_slippage(h1_close[i], q, slip)
            mtm -= accounting.calc_funding(ent, q, open_pos["opened_at"], bts, fund, "futures")

        if blocked_day != uday and day_start_eq > 0 and (mtm - day_start_eq) <= -day_start_eq * 0.05:
            blocked_day = uday
            if open_pos is not None:
                closed_bar = True
                open_pos = None
                mtm = eq

        sig, a, _ = sigs[i]
        if sig in ("LONG", "SHORT") and a and a == a and a > 0:
            m = meta[i]
            ok_rule, status = s44.rule_eligible("D_Adaptive_Combined", sig, m)
            if ok_rule and sig not in sides:
                ok_rule, status = False, f"rejected_direction_{sig}"
            if ok_rule:
                ax = float(m["adx14"])
                lo, hi = long_adx if sig == "LONG" else short_adx
                if ax < lo or (hi is not None and ax > hi):
                    ok_rule, status = False, f"rejected_{sig}_adx_out_of_range"

            if ok_rule:
                if closed_bar or open_pos is not None:
                    status = "blocked_open_position_or_same_bar"
                elif blocked_day == uday:
                    status = "blocked_daily_loss_limit"
                elif eq <= 0:
                    status = "blocked_zero_equity"
                else:
                    entry = float(h1_close[i])
                    stop, _, r_dist = strategy.swing_stop_and_tp(h1.iloc[max(0, i - 60) : i + 1], sig, entry, a)
                    if r_dist > 0:
                        tp = entry + 3.0 * r_dist if sig == "LONG" else entry - 3.0 * r_dist
                        ch_rate = (fee + slip) / 100.0
                        loss_u = r_dist + (entry + max(0.0, stop)) * ch_rate
                        qty = min((eq * 0.005) / loss_u, eq * 3.0 / entry) if loss_u > 0 else 0.0
                        if qty > 0:
                            open_pos = {
                                "opened_at": bts, "side": sig, "entry": entry, "stop": stop, "tp": tp,
                                "r_dist": r_dist, "qty": qty, "risk_usdt": eq * 0.005, "mae_px": 0.0, "mfe_px": 0.0,
                                "ef": accounting.calc_fee(entry, qty, fee),
                                "es": accounting.calc_slippage(entry, qty, slip),
                                "meta": m,
                            }
                            status = "executed"
            if log_signals:
                sig_logs.append({
                    "config": label,
                    "ts_utc": pd.to_datetime(bts, unit="s", utc=True).strftime("%Y-%m-%d %H:%M"),
                    "raw_signal": sig,
                    "entry_type": m["entry_type"],
                    "regime": m["regime"],
                    "adx14": m["adx14"],
                    "status": status,
                })

        pk = max(pk, mtm)
        max_dd = max(max_dd, (pk - mtm) / pk * 100.0 if pk > 0 else 0.0)
        eq_curve.append({"ts": bts, "equity": mtm, "dd_pct": (pk - mtm) / pk * 100.0 if pk > 0 else 0.0})

    open_end = None
    if open_pos is not None and last_bts is not None:
        d = 1 if open_pos["side"] == "LONG" else -1
        q, ent = open_pos["qty"], open_pos["entry"]
        ugross = (last_close - ent) * q * d
        ef_all = open_pos["ef"] + accounting.calc_fee(last_close, q, fee)
        es_all = open_pos["es"] + accounting.calc_slippage(last_close, q, slip)
        fd_all = accounting.calc_funding(ent, q, open_pos["opened_at"], last_bts, fund, "futures")
        unet = ugross - ef_all - es_all - fd_all
        open_end = {
            "config": label,
            "side": open_pos["side"],
            "opened_at_utc": pd.to_datetime(open_pos["opened_at"], unit="s", utc=True).strftime("%Y-%m-%d %H:%M"),
            "mark_ts_utc": pd.to_datetime(last_bts, unit="s", utc=True).strftime("%Y-%m-%d %H:%M"),
            "entry": round(ent, 2),
            "mark_close": round(last_close, 2),
            "qty": round(q, 6),
            "unrealized_gross": round(ugross, 2),
            "est_fees_slip_funding": round(ef_all + es_all + fd_all, 2),
            "unrealized_net_pnl": round(unet, 2),
        }

    return {"tdf": pd.DataFrame(trades), "eq_df": pd.DataFrame(eq_curve), "sig_df": pd.DataFrame(sig_logs), "max_dd_pct": round(max_dd, 2), "open_end": open_end}


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    h1 = s44.load_btc_1h()
    h4 = market_data.resample_1h_to_4h(h1)
    h4["ts_sec"] = h4["time"].astype(float) / 1000.0
    sigs, meta = s44.precompute(h1, h4)

    runs = {
        "S4_4_Orig_Combined": run_s40(h1, sigs, meta, ("LONG", "SHORT"), (20.0, None), (20.0, None), "S4_4_Orig_Combined", 1.0, log_signals=True),
        "S39_ADX_20_30_Combined": run_s40(h1, sigs, meta, ("LONG", "SHORT"), (20.0, 30.0), (20.0, 30.0), "S39_ADX_20_30_Combined", 1.0, log_signals=False),
        "S40_Combined": run_s40(h1, sigs, meta, ("LONG", "SHORT"), (20.0, 27.0), (25.0, 35.0), "S40_Combined", 1.0, log_signals=True),
        "S40_Standalone_LONG": run_s40(h1, sigs, meta, ("LONG",), (20.0, 27.0), (25.0, 35.0), "S40_Standalone_LONG", 1.0, log_signals=False),
        "S40_Standalone_SHORT": run_s40(h1, sigs, meta, ("SHORT",), (20.0, 27.0), (25.0, 35.0), "S40_Standalone_SHORT", 1.0, log_signals=False),
    }

    sum_rows = [s44.summarize(k, v) for k, v in runs.items()]
    for k in ["S40_Combined"]:
        tdf = runs[k]["tdf"]
        for side in ["LONG", "SHORT"]:
            sub = tdf[tdf["side"] == side]
            w = sub[sub["net_pnl"] > 0]
            l = sub[sub["net_pnl"] <= 0]
            ws, ls = float(w["net_pnl"].sum()), abs(float(l["net_pnl"].sum()))
            sum_rows.append({
                "config": f"{k}_{side}_slice",
                "trades": len(sub), "longs": len(sub) if side == "LONG" else 0, "shorts": len(sub) if side == "SHORT" else 0,
                "wins": len(w), "losses": len(l), "win_rate_pct": round(len(w) / len(sub) * 100.0, 2) if len(sub) else 0.0,
                "gross_pnl": round(float(sub["gross_pnl"].sum()), 2), "fees": round(float(sub["fees"].sum()), 2),
                "slippage": round(float(sub["slippage"].sum()), 2), "funding": round(float(sub["funding"].sum()), 2),
                "net_pnl": round(float(sub["net_pnl"].sum()), 2), "pf": round(ws / ls, 3) if ls > 0 else (99.0 if ws > 0 else 0.0),
                "expectancy": round(float(sub["net_pnl"].mean()), 2) if len(sub) else 0.0,
                "avg_r": round(float(sub["realized_r"].mean()), 3) if len(sub) else 0.0,
                "avg_hold_hrs": round(float(sub["hold_hrs"].mean()), 1) if len(sub) else 0.0, "max_dd_pct": None,
                "avg_mae_r": round(float(sub["mae_r"].mean()), 3) if len(sub) else 0.0, "avg_mfe_r": round(float(sub["mfe_r"].mean()), 3) if len(sub) else 0.0,
            })

    sum_df = pd.DataFrame(sum_rows)
    sum_df.to_csv(os.path.join(OUT_DIR, "stage40_comparison.csv"), index=False)

    tdf_all = pd.concat([v["tdf"] for v in runs.values() if len(v["tdf"])], ignore_index=True)
    tdf_all.to_csv(os.path.join(OUT_DIR, "stage40_trades.csv"), index=False)

    sig_all = pd.concat([runs["S4_4_Orig_Combined"]["sig_df"], runs["S40_Combined"]["sig_df"]], ignore_index=True)
    sig_all.to_csv(os.path.join(OUT_DIR, "stage40_signal_log.csv"), index=False)

    mo_df = tdf_all[tdf_all["config"].isin(["S4_4_Orig_Combined", "S40_Combined"])].groupby(["config", "month"], as_index=False).agg(
        trades=("trade_id", "count"), wins=("net_pnl", lambda s: int((s > 0).sum())), gross_pnl=("gross_pnl", "sum"), funding=("funding", "sum"), net_pnl=("net_pnl", "sum")
    )
    mo_df.to_csv(os.path.join(OUT_DIR, "stage40_monthly.csv"), index=False)

    wf_windows = [
        ("WF1 (2025-05-06..2025-09-30)", "2025-05-06", "2025-09-30"),
        ("WF2 (2025-10-01..2026-02-28)", "2025-10-01", "2026-02-28"),
        ("WF3 (2026-03-01..2026-07-31)", "2026-03-01", "2026-07-31"),
        ("WF4 (2026-08-01..2026-12-08)", "2026-08-01", "2026-12-08"),
    ]
    wf_rows = []
    for wlbl, sd, ed in wf_windows:
        for ck, la, sa in [("S4_4_Orig_Combined", (20.0, None), (20.0, None)), ("S40_Combined", (20.0, 27.0), (25.0, 35.0))]:
            rw = run_s40(h1, sigs, meta, ("LONG", "SHORT"), la, sa, ck, 1.0, sd, ed)
            wf_rows.append({"window": wlbl, **s44.summarize(ck, rw)})
    wf_df = pd.DataFrame(wf_rows)
    wf_df.to_csv(os.path.join(OUT_DIR, "stage40_walkforward.csv"), index=False)

    cs_rows = []
    for ck, la, sa in [("S4_4_Orig_Combined", (20.0, None), (20.0, None)), ("S40_Combined", (20.0, 27.0), (25.0, 35.0))]:
        for mult in [1.0, 1.5, 2.0]:
            rc = run_s40(h1, sigs, meta, ("LONG", "SHORT"), la, sa, ck, mult)
            cs_rows.append({"cost_mult": mult, "cost_status": "ESTIMATED", **s44.summarize(ck, rc)})
    cs_df = pd.DataFrame(cs_rows)
    cs_df.to_csv(os.path.join(OUT_DIR, "stage40_cost_sensitivity.csv"), index=False)

    # Chart
    fig, axes = plt.subplots(2, 1, figsize=(11, 7.2), sharex=True)
    for ck, col in [("S4_4_Orig_Combined", "#0f172a"), ("S39_ADX_20_30_Combined", "#ef4444"), ("S40_Combined", "#16a34a"), ("S40_Standalone_LONG", "#2563eb"), ("S40_Standalone_SHORT", "#f59e0b")]:
        eqd = runs[ck]["eq_df"]
        dt = pd.to_datetime(eqd["ts"], unit="s", utc=True)
        srow = [x for x in sum_rows if x["config"] == ck][0]
        axes[0].plot(dt, eqd["equity"], label=f"{ck} ({srow['net_pnl']:+.2f}, DD {srow['max_dd_pct']}%)", color=col, linewidth=1.5)
        axes[1].plot(dt, -eqd["dd_pct"], label=ck, color=col, linewidth=1.1)
    axes[0].axhline(INIT_CAP, color="#64748b", linestyle="--", linewidth=0.9)
    axes[0].set_title("Stage 40: Direction-Specific ADX (LONG 20-27, SHORT 25-35) vs. S4.4 & Stage 39")
    axes[0].set_ylabel("Equity (USDT)")
    axes[0].legend(fontsize=8.5)
    axes[0].grid(alpha=0.3)
    axes[1].set_ylabel("Drawdown (%)")
    axes[1].grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "stage40_equity_and_drawdown.png"), dpi=140)
    plt.close()

    open_ends = [v["open_end"] for v in runs.values() if v["open_end"] is not None]
    with open(os.path.join(OUT_DIR, "stage40_summary.json"), "w") as f:
        json.dump({"comparison": sum_rows, "walkforward": wf_rows, "cost_sensitivity": cs_rows, "open_positions_at_end": open_ends}, f, indent=2)

    print("=== STAGE 40 COMPARISON ===")
    print(sum_df[["config", "trades", "longs", "shorts", "wins", "win_rate_pct", "gross_pnl", "fees", "slippage", "funding", "net_pnl", "pf", "expectancy", "max_dd_pct"]].to_string(index=False))
    print("\n=== OPEN POSITIONS AT END ===")
    print(open_ends)
    print("\n=== SIGNAL LOG ===")
    print(sig_all.groupby(["config", "status"]).size())
    print("\n=== WALK-FORWARD ===")
    print(wf_df[["window", "config", "trades", "wins", "win_rate_pct", "net_pnl", "pf", "max_dd_pct"]].to_string(index=False))
    print("\n=== COST SENSITIVITY ===")
    print(cs_df[["config", "cost_mult", "trades", "net_pnl", "pf", "max_dd_pct"]].to_string(index=False))


if __name__ == "__main__":
    main()
