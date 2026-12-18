"""Experimental S4 (1H Trend Alignment + Structural Stop-Loss) Backtester.

Preserves original strategy.py and backtester.py untouched.
Supports configurable TP R-multiple (default 3.0R) and BE R-multiple (default 2.5R)
with 20,000 USDT initial capital, 0.5% risk incl. charges, and 5% UTC daily loss limit.
"""
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
import accounting
import market_data
import strategy

IST = ZoneInfo("Asia/Kolkata")


def _mtm(equity, open_pos, bar_close, bar_ts, mtype, fee_pct, slip_pct, fund_pct):
    if open_pos is None:
        return equity
    d = 1 if open_pos["side"] == "LONG" else -1
    qty, entry = open_pos["qty"], open_pos["entry"]
    gross = (float(bar_close) - entry) * qty * d
    xf = accounting.calc_fee(bar_close, qty, fee_pct)
    xs = accounting.calc_slippage(bar_close, qty, slip_pct)
    fd = accounting.calc_funding(entry, qty, open_pos["opened_at"], bar_ts, fund_pct, mtype)
    return equity + gross - open_pos["ef"] - open_pos["es"] - xf - xs - fd


def run_s4_experimental(
    pair,
    market_type,
    h1_df,
    h4_df,
    start_date="2026-01-11",
    end_date="2026-12-08",
    initial_capital=20000.0,
    risk_pct=0.5,
    daily_loss_pct=5.0,
    leverage=3.0,
    fee_pct=0.059,
    slippage_pct=0.05,
    funding_rate_pct=0.01,
    tp_r=3.0,
    be_r=2.5,
    precomputed_sigs=None,
):
    mtype = str(market_type).lower()
    if mtype == "spot":
        leverage = 1.0
    eff_risk_pct = min(float(risk_pct), 0.5)
    start_ts = pd.Timestamp(start_date, tz="UTC").timestamp()
    end_ts = pd.Timestamp(end_date, tz="UTC").timestamp() + 86399.0

    h1_in = h1_df.copy()
    h1_in["ts_sec"] = h1_in["time"].astype(float) / 1000.0
    h1_in = h1_in[h1_in["ts_sec"] <= end_ts].reset_index(drop=True)
    if len(h1_in) > 1:
        h1_in = h1_in.iloc[:-1].reset_index(drop=True)

    h4_in = h4_df.copy()
    h4_in["ts_sec"] = h4_in["time"].astype(float) / 1000.0
    h4_in = h4_in[h4_in["ts_sec"] <= end_ts].reset_index(drop=True)
    if len(h4_in) > 1:
        h4_in = h4_in.iloc[:-1].reset_index(drop=True)

    h4_ready = h4_in["ts_sec"].values + 10800.0

    equity = float(initial_capital)
    peak = equity
    max_dd_pct = 0.0
    trades = []
    open_pos = None
    cur_utc_day = None
    day_start_eq = equity
    blocked_utc_day = None
    daily_loss_breaches = 0

    for i in range(60, len(h1_in)):
        bar = h1_in.iloc[i]
        bar_ts = float(bar["ts_sec"])
        if bar_ts < start_ts:
            continue

        utc_day = int(bar_ts // 86400)
        if utc_day != cur_utc_day:
            cur_utc_day = utc_day
            day_start_eq = _mtm(equity, open_pos, bar["open"], bar_ts, mtype, fee_pct, slippage_pct, funding_rate_pct)

        closed_bar = False
        if open_pos is not None:
            exited, exit_px, reason = False, None, None
            d = 1 if open_pos["side"] == "LONG" else -1
            fav = (float(bar["high"]) - open_pos["entry"]) if d == 1 else (open_pos["entry"] - float(bar["low"]))
            adv = (open_pos["entry"] - float(bar["low"])) if d == 1 else (float(bar["high"]) - open_pos["entry"])
            open_pos["mfe_r"] = max(open_pos["mfe_r"], fav / open_pos["r_dist"])
            open_pos["mae_r"] = max(open_pos["mae_r"], adv / open_pos["r_dist"])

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
                xf = accounting.calc_fee(exit_px, qty, fee_pct)
                xs = accounting.calc_slippage(exit_px, qty, slippage_pct)
                fd = accounting.calc_funding(entry, qty, open_pos["opened_at"], bar_ts, funding_rate_pct, mtype)
                gross = (float(exit_px) - entry) * qty * d
                fees, slip = open_pos["ef"] + xf, open_pos["es"] + xs
                net = gross - fees - slip - fd
                equity += net
                trades.append({
                    "pair": pair, "market_type": mtype, "side": open_pos["side"],
                    "opened_at": open_pos["opened_at"], "closed_at": bar_ts,
                    "entry": entry, "exit": float(exit_px), "qty": qty, "notional": entry * qty,
                    "gross_pnl": gross, "fees": fees, "slippage": slip, "funding": fd, "pnl": net,
                    "reason": reason, "hold_hrs": (bar_ts - open_pos["opened_at"]) / 3600.0,
                    "mae_r": open_pos["mae_r"], "mfe_r": open_pos["mfe_r"],
                })
                open_pos = None

        mtm = _mtm(equity, open_pos, bar["close"], bar_ts, mtype, fee_pct, slippage_pct, funding_rate_pct)
        if blocked_utc_day != utc_day and day_start_eq > 0:
            if (mtm - day_start_eq) <= -day_start_eq * (float(daily_loss_pct) / 100.0):
                daily_loss_breaches += 1
                blocked_utc_day = utc_day
                if open_pos is not None:
                    closed_bar = True
                    qty, entry = open_pos["qty"], open_pos["entry"]
                    exit_px = float(bar["close"])
                    d = 1 if open_pos["side"] == "LONG" else -1
                    xf = accounting.calc_fee(exit_px, qty, fee_pct)
                    xs = accounting.calc_slippage(exit_px, qty, slippage_pct)
                    fd = accounting.calc_funding(entry, qty, open_pos["opened_at"], bar_ts, funding_rate_pct, mtype)
                    gross = (exit_px - entry) * qty * d
                    fees, slip = open_pos["ef"] + xf, open_pos["es"] + xs
                    net = gross - fees - slip - fd
                    equity += net
                    trades.append({
                        "pair": pair, "market_type": mtype, "side": open_pos["side"],
                        "opened_at": open_pos["opened_at"], "closed_at": bar_ts,
                        "entry": entry, "exit": exit_px, "qty": qty, "notional": entry * qty,
                        "gross_pnl": gross, "fees": fees, "slippage": slip, "funding": fd, "pnl": net,
                        "reason": "daily_loss_limit", "hold_hrs": (bar_ts - open_pos["opened_at"]) / 3600.0,
                        "mae_r": open_pos["mae_r"], "mfe_r": open_pos["mfe_r"],
                    })
                    open_pos = None
                    mtm = equity

        if not closed_bar and open_pos is None and blocked_utc_day != utc_day and equity > 0:
            if precomputed_sigs is not None:
                sig, a = precomputed_sigs[i]
            else:
                h4_slice = h4_in[h4_ready <= bar_ts]
                if len(h4_slice) >= 210:
                    h1_slice = h1_in.iloc[max(0, i - 60) : i + 1]
                    sig, a, _ = strategy.evaluate(h4_slice, h1_slice)
                else:
                    sig, a = "NO_TRADE", None
            if sig == "SHORT" and mtype == "spot":
                sig = "NO_TRADE"
            if sig in ("LONG", "SHORT") and a and a == a and a > 0:
                entry = float(bar["close"])
                h1_slice = h1_in.iloc[max(0, i - 60) : i + 1]
                stop, _, r_dist = strategy.swing_stop_and_tp(h1_slice, sig, entry, a)
                if r_dist > 0:
                    tp = entry + float(tp_r) * r_dist if sig == "LONG" else entry - float(tp_r) * r_dist
                    ch_rate = (fee_pct + slippage_pct) / 100.0
                    loss_u = r_dist + (entry + max(0.0, stop)) * ch_rate
                    qty = min((equity * eff_risk_pct / 100.0) / loss_u, equity * float(leverage) / entry) if loss_u > 0 else 0.0
                    if qty > 0:
                        open_pos = {
                            "opened_at": bar_ts, "side": sig, "entry": entry, "stop": stop, "tp": tp,
                            "r_dist": r_dist, "qty": qty, "mae_r": 0.0, "mfe_r": 0.0,
                            "ef": accounting.calc_fee(entry, qty, fee_pct),
                            "es": accounting.calc_slippage(entry, qty, slippage_pct),
                        }

        peak = max(peak, mtm)
        max_dd_pct = max(max_dd_pct, (peak - mtm) / peak * 100.0 if peak > 0 else 0.0)

    return pd.DataFrame(trades), {"max_dd_pct": round(max_dd_pct, 2), "daily_loss_breaches": daily_loss_breaches}
