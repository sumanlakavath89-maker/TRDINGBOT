"""S4.4 — 4H Regime-Adaptive Entry Model Backtest (BTC Futures, 1:3 RR, No Breakeven, Read-Only)."""
import json
import os
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.abspath(__file__))
SCRATCH = r"C:\Users\suman\.gemini\antigravity\brain\42c39624-1c39-4d5e-8526-136daf3ca924\scratch"
OUT_DIR = os.path.join(REPO, "backtest_results", "s4_4_regime_adaptive")
sys.path.insert(0, REPO)

import accounting
import market_data
import strategy

INIT_CAP = 20000.0
FEE_PCT = 0.059   # ESTIMATED (0.05% + 18% GST)
SLIP_PCT = 0.05   # ESTIMATED
FUND_PCT = 0.01   # ESTIMATED
START_DATE = "2025-05-06"
END_DATE = "2026-12-08"


def load_btc_1h() -> pd.DataFrame:
    df25 = pd.read_csv(os.path.join(SCRATCH, "B-BTC_USDT_1h_2025_unseen.csv"))
    df26 = pd.read_csv(os.path.join(REPO, "data_cache", "B-BTC_USDT_1h.csv"))
    comb = pd.concat(
        [
            df25[["time", "open", "high", "low", "close", "volume"]],
            df26[["time", "open", "high", "low", "close", "volume"]],
        ],
        ignore_index=True,
    )
    comb = comb.drop_duplicates(subset=["time"]).sort_values("time").reset_index(drop=True)
    comb["ts_sec"] = comb["time"].astype(float) / 1000.0
    comb["dt"] = pd.to_datetime(comb["ts_sec"], unit="s", utc=True)
    return comb


def h4_regime(p4: float, e50: float, e200: float) -> str:
    if p4 > e50 and p4 > e200 and e50 > e200:
        return "Bullish"
    if p4 < e50 and p4 < e200 and e50 < e200:
        return "Bearish"
    return "Sideways"


def precompute(h1: pd.DataFrame, h4: pd.DataFrame) -> tuple[list, dict]:
    """Exact S4.2/S4.3 causal signal & 4H EMA50/EMA200 regime precomputation."""
    e50_4 = strategy.ema(h4["close"], 50).to_numpy()
    e200_4 = strategy.ema(h4["close"], 200).to_numpy()
    c4 = h4["close"].to_numpy()
    h4_ts = h4["ts_sec"].to_numpy()

    e20 = strategy.ema(h1["close"], 20).to_numpy()
    e50 = strategy.ema(h1["close"], 50).to_numpy()
    a14 = strategy.atr(h1, 14).to_numpy()
    adx14 = strategy.adx(h1, 14).to_numpy()

    h1_close = h1["close"].to_numpy()
    h1_high = h1["high"].to_numpy()
    h1_low = h1["low"].to_numpy()
    h1_vol = h1["volume"].to_numpy()
    h1_ts = h1["ts_sec"].to_numpy()

    sigs = [("NO_TRADE", None, "")] * len(h1)
    meta = {}
    j4 = -1
    for i in range(60, len(h1)):
        bts = float(h1_ts[i])
        while j4 + 1 < len(h4_ts) and h4_ts[j4 + 1] + 10800.0 <= bts:
            j4 += 1
        if j4 + 1 < 210:
            continue
        p4 = float(c4[j4])
        if p4 > e50_4[j4] and p4 > e200_4[j4]:
            trend = "UP"
        elif p4 < e50_4[j4] and p4 < e200_4[j4]:
            trend = "DOWN"
        else:
            continue

        ax = float(adx14[i])
        a = float(a14[i])
        if not (ax > 20.0):
            continue

        vol_mean = float(h1_vol[i - 20 : i].mean())
        vol_ok = float(h1_vol[i]) > 1.2 * vol_mean
        hh = float(h1_high[i - 20 : i].max())
        ll = float(h1_low[i - 20 : i].min())
        lc = float(h1_close[i])
        pc = float(h1_close[i - 1])

        sig, reason = "NO_TRADE", ""
        if trend == "UP" and e20[i] > e50[i]:
            pullback = float(h1_low[i - 3 : i + 1].min()) <= float(e20[i - 3 : i + 1].max()) and lc > e20[i] and lc > pc
            breakout = lc > hh and vol_ok
            if pullback or breakout:
                sig = "LONG"
                reason = "breakout_volume" if breakout else "ema20_pullback"
        elif trend == "DOWN" and e20[i] < e50[i]:
            pullback = float(h1_high[i - 3 : i + 1].max()) >= float(e20[i - 3 : i + 1].min()) and lc < e20[i] and lc < pc
            breakdown = lc < ll and vol_ok
            if pullback or breakdown:
                sig = "SHORT"
                reason = "breakout_volume" if breakdown else "ema20_pullback"

        if sig in ("LONG", "SHORT"):
            sigs[i] = (sig, a, reason)
            meta[i] = {
                "entry_type": reason,
                "regime": h4_regime(p4, float(e50_4[j4]), float(e200_4[j4])),
                "adx14": round(ax, 2),
            }
    return sigs, meta


def rule_eligible(config_key: str, sig: str, m: dict) -> tuple[bool, str]:
    if config_key == "A_Original_S4":
        return True, "eligible"
    if config_key == "B_Bullish_LONG_Pullback":
        if sig != "LONG":
            return False, "rejected_direction_not_long"
        if m["regime"] != "Bullish":
            return False, f"rejected_regime_{m['regime']}"
        if m["entry_type"] != "ema20_pullback":
            return False, "rejected_entry_type_breakout"
        return True, "eligible"
    if config_key == "C_Bearish_SHORT_Breakout":
        if sig != "SHORT":
            return False, "rejected_direction_not_short"
        if m["regime"] != "Bearish":
            return False, f"rejected_regime_{m['regime']}"
        if m["entry_type"] != "breakout_volume":
            return False, "rejected_entry_type_pullback"
        return True, "eligible"
    if config_key == "D_Adaptive_Combined":
        if m["regime"] == "Sideways":
            return False, "rejected_sideways_regime"
        if m["regime"] == "Bullish":
            if sig == "LONG" and m["entry_type"] == "ema20_pullback":
                return True, "eligible"
            return False, f"rejected_bullish_{sig}_{m['entry_type']}"
        if m["regime"] == "Bearish":
            if sig == "SHORT" and m["entry_type"] == "breakout_volume":
                return True, "eligible"
            return False, f"rejected_bearish_{sig}_{m['entry_type']}"
    return False, "unknown_config"


def run_config(h1: pd.DataFrame, sigs: list, meta: dict, config_key: str, cost_mult: float = 1.0, start_date: str = START_DATE, end_date: str = END_DATE, log_signals: bool = False) -> dict:
    fee, slip, fund = FEE_PCT * cost_mult, SLIP_PCT * cost_mult, FUND_PCT * cost_mult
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
    daily_breaches = 0

    for i in range(60, len(h1)):
        bts = float(h1_ts[i])
        if bts < start_ts or bts > end_ts:
            continue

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
                    "config": config_key,
                    "trade_id": f"{config_key[0]}-{len(trades)+1:02d}",
                    "side": open_pos["side"],
                    "opened_at_utc": dt_open.strftime("%Y-%m-%d %H:%M"),
                    "closed_at_utc": pd.to_datetime(bts, unit="s", utc=True).strftime("%Y-%m-%d %H:%M"),
                    "month": dt_open.strftime("%Y-%m"),
                    "quarter": f"{dt_open.year}Q{(dt_open.month-1)//3+1}",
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
            daily_breaches += 1
            blocked_day = uday
            if open_pos is not None:
                closed_bar = True
                open_pos = None
                mtm = eq

        sig, a, _ = sigs[i]
        if sig in ("LONG", "SHORT") and a and a == a and a > 0:
            m = meta[i]
            ok_rule, rule_status = rule_eligible(config_key, sig, m)
            exec_status = rule_status
            if ok_rule:
                if closed_bar or open_pos is not None:
                    exec_status = "blocked_open_position_or_same_bar"
                elif blocked_day == uday:
                    exec_status = "blocked_daily_loss_limit"
                elif eq <= 0:
                    exec_status = "blocked_zero_equity"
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
                            exec_status = "executed"
            if log_signals:
                sig_logs.append({
                    "config": config_key,
                    "ts_utc": pd.to_datetime(bts, unit="s", utc=True).strftime("%Y-%m-%d %H:%M"),
                    "raw_signal": sig,
                    "entry_type": m["entry_type"],
                    "regime": m["regime"],
                    "adx14": m["adx14"],
                    "status": exec_status,
                })

        pk = max(pk, mtm)
        max_dd = max(max_dd, (pk - mtm) / pk * 100.0 if pk > 0 else 0.0)
        eq_curve.append({"ts": bts, "equity": mtm, "dd_pct": (pk - mtm) / pk * 100.0 if pk > 0 else 0.0})

    return {
        "tdf": pd.DataFrame(trades),
        "eq_df": pd.DataFrame(eq_curve),
        "sig_df": pd.DataFrame(sig_logs),
        "max_dd_pct": round(max_dd, 2),
        "daily_breaches": daily_breaches,
    }


def summarize(name: str, res: dict) -> dict:
    df = res["tdf"]
    if len(df) == 0:
        return {"config": name, "trades": 0, "longs": 0, "shorts": 0, "wins": 0, "losses": 0, "win_rate_pct": 0.0, "gross_pnl": 0.0, "fees": 0.0, "slippage": 0.0, "funding": 0.0, "net_pnl": 0.0, "pf": 0.0, "expectancy": 0.0, "avg_r": 0.0, "avg_hold_hrs": 0.0, "max_dd_pct": res["max_dd_pct"], "avg_mae_r": 0.0, "avg_mfe_r": 0.0}
    w = df[df["net_pnl"] > 0]
    l = df[df["net_pnl"] <= 0]
    ws, ls = float(w["net_pnl"].sum()), abs(float(l["net_pnl"].sum()))
    return {
        "config": name,
        "trades": len(df),
        "longs": int((df["side"] == "LONG").sum()),
        "shorts": int((df["side"] == "SHORT").sum()),
        "wins": len(w),
        "losses": len(l),
        "win_rate_pct": round(len(w) / len(df) * 100.0, 2),
        "gross_pnl": round(float(df["gross_pnl"].sum()), 2),
        "fees": round(float(df["fees"].sum()), 2),
        "slippage": round(float(df["slippage"].sum()), 2),
        "funding": round(float(df["funding"].sum()), 2),
        "net_pnl": round(float(df["net_pnl"].sum()), 2),
        "pf": round(ws / ls, 3) if ls > 0 else (99.0 if ws > 0 else 0.0),
        "expectancy": round(float(df["net_pnl"].mean()), 2),
        "avg_r": round(float(df["realized_r"].mean()), 3),
        "avg_hold_hrs": round(float(df["hold_hrs"].mean()), 1),
        "max_dd_pct": res["max_dd_pct"],
        "avg_mae_r": round(float(df["mae_r"].mean()), 3),
        "avg_mfe_r": round(float(df["mfe_r"].mean()), 3),
    }


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    h1 = load_btc_1h()
    h4 = market_data.resample_1h_to_4h(h1)
    h4["ts_sec"] = h4["time"].astype(float) / 1000.0
    sigs, meta = precompute(h1, h4)

    configs = ["A_Original_S4", "B_Bullish_LONG_Pullback", "C_Bearish_SHORT_Breakout", "D_Adaptive_Combined"]
    runs, sum_rows, all_tr, all_sigs = {}, [], [], []
    for ck in configs:
        r = run_config(h1, sigs, meta, ck, 1.0, log_signals=True)
        runs[ck] = r
        sum_rows.append(summarize(ck, r))
        if len(r["tdf"]):
            all_tr.append(r["tdf"])
        if len(r["sig_df"]):
            all_sigs.append(r["sig_df"])

    tdf_all = pd.concat(all_tr, ignore_index=True)
    tdf_all.to_csv(os.path.join(OUT_DIR, "s4_4_trade_forensics.csv"), index=False)
    sig_all = pd.concat(all_sigs, ignore_index=True)
    sig_all.to_csv(os.path.join(OUT_DIR, "s4_4_signal_log.csv"), index=False)

    mo_df = tdf_all.groupby(["config", "month"], as_index=False).agg(trades=("trade_id", "count"), wins=("net_pnl", lambda s: int((s > 0).sum())), gross_pnl=("gross_pnl", "sum"), funding=("funding", "sum"), net_pnl=("net_pnl", "sum"))
    mo_df.to_csv(os.path.join(OUT_DIR, "s4_4_monthly.csv"), index=False)

    q_df = tdf_all.groupby(["config", "quarter"], as_index=False).agg(trades=("trade_id", "count"), wins=("net_pnl", lambda s: int((s > 0).sum())), net_pnl=("net_pnl", "sum"))
    reg_df = tdf_all.groupby(["config", "regime", "side"], as_index=False).agg(trades=("trade_id", "count"), wins=("net_pnl", lambda s: int((s > 0).sum())), net_pnl=("net_pnl", "sum"))
    reg_df.to_csv(os.path.join(OUT_DIR, "s4_4_regime_comparison.csv"), index=False)

    # Nested chronological walk-forward (4 folds)
    wf_windows = [
        ("WF1 (2025-05-06..2025-09-30)", "2025-05-06", "2025-09-30"),
        ("WF2 (2025-10-01..2026-02-28)", "2025-10-01", "2026-02-28"),
        ("WF3 (2026-03-01..2026-07-31)", "2026-03-01", "2026-07-31"),
        ("WF4 (2026-08-01..2026-12-08)", "2026-08-01", "2026-12-08"),
    ]
    wf_rows = []
    for wlbl, sd, ed in wf_windows:
        for ck in configs:
            rw = run_config(h1, sigs, meta, ck, 1.0, sd, ed)
            wf_rows.append({"window": wlbl, **summarize(ck, rw)})
    wf_df = pd.DataFrame(wf_rows)
    wf_df.to_csv(os.path.join(OUT_DIR, "s4_4_walkforward.csv"), index=False)

    # Cost sensitivity (1.0x, 1.5x, 2.0x)
    cs_rows = []
    for ck in configs:
        for mult in [1.0, 1.5, 2.0]:
            rc = run_config(h1, sigs, meta, ck, mult)
            cs_rows.append({"cost_mult": mult, "cost_status": "ESTIMATED", **summarize(ck, rc)})
    cs_df = pd.DataFrame(cs_rows)
    cs_df.to_csv(os.path.join(OUT_DIR, "s4_4_cost_sensitivity.csv"), index=False)

    # Chart
    fig, axes = plt.subplots(2, 1, figsize=(11, 7.2), sharex=True)
    for ck, col in [
        ("A_Original_S4", "#0f172a"),
        ("B_Bullish_LONG_Pullback", "#2563eb"),
        ("C_Bearish_SHORT_Breakout", "#16a34a"),
        ("D_Adaptive_Combined", "#9333ea"),
    ]:
        eqd = runs[ck]["eq_df"]
        dt = pd.to_datetime(eqd["ts"], unit="s", utc=True)
        srow = [x for x in sum_rows if x["config"] == ck][0]
        axes[0].plot(dt, eqd["equity"], label=f"{ck} ({srow['net_pnl']:+.2f}, DD {srow['max_dd_pct']}%)", color=col, linewidth=1.6)
        axes[1].plot(dt, -eqd["dd_pct"], label=ck, color=col, linewidth=1.2)
    axes[0].axhline(INIT_CAP, color="#64748b", linestyle="--", linewidth=0.9)
    axes[0].set_title("S4.4 4H Regime-Adaptive Entry Model vs. Original S4 (BTC Futures, 1:3 No-BE)")
    axes[0].set_ylabel("Equity (USDT)")
    axes[0].legend(fontsize=8.5)
    axes[0].grid(alpha=0.3)
    axes[1].set_ylabel("Drawdown (%)")
    axes[1].grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "s4_4_equity_and_drawdown.png"), dpi=140)
    plt.close()

    with open(os.path.join(OUT_DIR, "s4_4_summary.json"), "w") as f:
        json.dump({"summary": sum_rows, "quarterly": q_df.to_dict(orient="records"), "walkforward": wf_rows, "cost_sensitivity": cs_rows}, f, indent=2)

    print("=== S4.4 SUMMARY ===")
    print(pd.DataFrame(sum_rows).to_string(index=False))
    print("\n=== SIGNAL LOG COUNTS ===")
    print(sig_all.groupby(["config", "status"]).size())
    print("\n=== WALK-FORWARD ===")
    print(wf_df[["window", "config", "trades", "wins", "win_rate_pct", "net_pnl", "pf", "max_dd_pct"]].to_string(index=False))
    print("\n=== COST SENSITIVITY ===")
    print(cs_df[["config", "cost_mult", "trades", "net_pnl", "pf", "max_dd_pct"]].to_string(index=False))
    print("\n=== QUARTERLY ===")
    print(q_df.to_string(index=False))


if __name__ == "__main__":
    main()
