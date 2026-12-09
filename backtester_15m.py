"""Stage 18 — 15-Minute Session-Restricted Backtester (IST 06:30 -> 23:30).

Preserves existing backtester.py untouched.
Enforces:
- Asian session open 05:30 IST -> trading starts 06:30 IST (1 complete hour elapsed).
- Mandatory close of all open positions at 23:30 IST (no overnight positions).
- 0.5% risk per trade incl. charges, swing SL, 1:2 TP, +1.8R breakeven, 5% daily loss limit (00:00 UTC).
- SL -> TP -> +1.8R BE -> 23:30 IST close, gap-through SL fills at worse bar.open, no same-bar re-entry.
"""
from zoneinfo import ZoneInfo
import pandas as pd
import strategy
import strategy_15m_breakout as s15
import accounting

IST = ZoneInfo("Asia/Kolkata")


def _close_pos(open_pos, exit_price, bar_ts, reason, pair, mtype, fee_pct, slip_pct, fund_pct):
    d = 1 if open_pos["side"] == "LONG" else -1
    qty = open_pos["qty"]
    entry = open_pos["entry"]
    e_fee = open_pos["entry_fee"]
    x_fee = accounting.calc_fee(exit_price, qty, fee_pct)
    e_slip = open_pos["entry_slip"]
    x_slip = accounting.calc_slippage(exit_price, qty, slip_pct)
    funding = accounting.calc_funding(entry, qty, open_pos["opened_at"], bar_ts, fund_pct, mtype)
    gross = (float(exit_price) - entry) * qty * d
    net = gross - (e_fee + x_fee) - (e_slip + x_slip) - funding
    return {
        "opened_at": open_pos["opened_at"],
        "closed_at": bar_ts,
        "market": pair,
        "market_type": mtype,
        "side": open_pos["side"],
        "entry": entry,
        "exit": float(exit_price),
        "qty": qty,
        "notional": entry * qty,
        "gross_pnl": gross,
        "fees": e_fee + x_fee,
        "slippage": e_slip + x_slip,
        "funding": funding,
        "pnl": net,
        "reason": reason,
        "signal_note": open_pos["signal_note"],
    }


def _mtm(equity, open_pos, bar_close, bar_ts, mtype, fee_pct, slip_pct, fund_pct):
    if open_pos is None:
        return equity
    d = 1 if open_pos["side"] == "LONG" else -1
    qty = open_pos["qty"]
    entry = open_pos["entry"]
    gross = (float(bar_close) - entry) * qty * d
    x_fee = accounting.calc_fee(bar_close, qty, fee_pct)
    x_slip = accounting.calc_slippage(bar_close, qty, slip_pct)
    fund = accounting.calc_funding(entry, qty, open_pos["opened_at"], bar_ts, fund_pct, mtype)
    return equity + gross - open_pos["entry_fee"] - open_pos["entry_slip"] - x_fee - x_slip - fund


def run_15m_backtest(
    pair,
    market_type,
    m15_df,
    start_date,
    end_date,
    initial_capital=5000.0,
    risk_pct=0.5,
    daily_loss_pct=5.0,
    leverage=3.0,
    fee_pct=0.05,
    slippage_pct=0.05,
    funding_rate_pct=0.01,
    vol_mult=1.5,
):
    mtype = str(market_type).lower()
    if mtype == "spot":
        leverage = 1.0
    eff_risk_pct = min(float(risk_pct), 0.5)

    df_raw = m15_df.copy()
    df_raw["ts_sec"] = df_raw["time"].astype(float) / 1000.0
    start_ts = pd.Timestamp(start_date, tz="UTC").timestamp()
    end_ts = pd.Timestamp(end_date, tz="UTC").timestamp() + 86399.0

    # Exclude currently forming final candle
    df_in = df_raw[df_raw["ts_sec"] <= end_ts].reset_index(drop=True)
    if len(df_in) == len(df_raw) and len(df_in) > 1:
        df_in = df_in.iloc[:-1].reset_index(drop=True)

    df_feat, swing_lows, swing_highs = s15.prepare_15m_features(df_in)
    # Precompute IST close time (bar_open + 900s)
    close_ist = pd.to_datetime(df_feat["ts_sec"] + 900.0, unit="s", utc=True).dt.tz_convert(IST)
    ist_minutes = close_ist.dt.hour * 60 + close_ist.dt.minute

    equity = float(initial_capital)
    peak_equity = equity
    trades = []
    eq_curve = []
    open_pos = None

    cur_utc_day = None
    day_start_eq = equity
    blocked_utc_day = None
    daily_loss_breaches = 0
    daily_forced_closes = 0
    session_rejected = 0

    for i in range(30, len(df_feat)):
        bar = df_feat.iloc[i]
        bar_ts = float(bar["ts_sec"])
        if bar_ts < start_ts:
            continue

        bar_ist_min = int(ist_minutes.iloc[i])
        in_session = (6 * 60 + 30) <= bar_ist_min < (23 * 60 + 30)
        at_or_past_cutoff = bar_ist_min >= (23 * 60 + 30) or bar_ist_min < (5 * 60 + 30)

        utc_day = int(bar_ts // 86400)
        if utc_day != cur_utc_day:
            cur_utc_day = utc_day
            day_start_eq = _mtm(equity, open_pos, bar["open"], bar_ts, mtype, fee_pct, slippage_pct, funding_rate_pct)

        # 1. Manage existing position: SL -> TP -> +1.8R BE
        closed_on_bar = False
        if open_pos is not None:
            exited = False
            exit_px = None
            reason = None
            if open_pos["side"] == "LONG":
                if bar["low"] <= open_pos["stop"]:
                    exit_px = min(float(bar["open"]), float(open_pos["stop"]))
                    reason = "breakeven" if abs(open_pos["stop"] - open_pos["entry"]) < 1e-9 else "stop"
                    exited = True
                elif bar["high"] >= open_pos["tp"]:
                    exit_px = float(open_pos["tp"])
                    reason = "take_profit"
                    exited = True
                elif bar["high"] >= open_pos["entry"] + 1.8 * open_pos["r_dist"] and open_pos["stop"] < open_pos["entry"]:
                    open_pos["stop"] = open_pos["entry"]
            else:
                if bar["high"] >= open_pos["stop"]:
                    exit_px = max(float(bar["open"]), float(open_pos["stop"]))
                    reason = "breakeven" if abs(open_pos["stop"] - open_pos["entry"]) < 1e-9 else "stop"
                    exited = True
                elif bar["low"] <= open_pos["tp"]:
                    exit_px = float(open_pos["tp"])
                    reason = "take_profit"
                    exited = True
                elif bar["low"] <= open_pos["entry"] - 1.8 * open_pos["r_dist"] and open_pos["stop"] > open_pos["entry"]:
                    open_pos["stop"] = open_pos["entry"]

            # Mandatory 23:30 IST close if still open
            if not exited and at_or_past_cutoff:
                exit_px = float(bar["close"])
                reason = "daily_cutoff_2330_ist"
                exited = True
                daily_forced_closes += 1

            if exited:
                closed_on_bar = True
                rec = _close_pos(open_pos, exit_px, bar_ts, reason, pair, mtype, fee_pct, slippage_pct, funding_rate_pct)
                equity += rec["pnl"]
                trades.append(rec)
                open_pos = None

        # 2. 5% Daily Loss Limit (00:00 UTC)
        mtm = _mtm(equity, open_pos, bar["close"], bar_ts, mtype, fee_pct, slippage_pct, funding_rate_pct)
        if blocked_utc_day != utc_day and day_start_eq > 0:
            if (mtm - day_start_eq) <= -day_start_eq * (float(daily_loss_pct) / 100.0):
                daily_loss_breaches += 1
                blocked_utc_day = utc_day
                if open_pos is not None:
                    closed_on_bar = True
                    rec = _close_pos(open_pos, float(bar["close"]), bar_ts, "daily_loss_limit", pair, mtype, fee_pct, slippage_pct, funding_rate_pct)
                    equity += rec["pnl"]
                    trades.append(rec)
                    open_pos = None
                    mtm = equity

        # 3. Entry Evaluation (only in IST [06:30, 23:30), flat, not closed_on_bar, not daily-blocked)
        if not closed_on_bar and open_pos is None and blocked_utc_day != utc_day and equity > 0:
            sig, a, why, _ = s15.evaluate_bar(df_feat, swing_lows, swing_highs, i, vol_mult=vol_mult)
            if sig == "SHORT" and mtype == "spot":
                sig = "NO_TRADE"
            if sig in ("LONG", "SHORT") and a and a > 0:
                if not in_session:
                    session_rejected += 1
                else:
                    entry = float(bar["close"])
                    h15_slice = df_feat.iloc[max(0, i - 25) : i + 1]
                    stop, tp, r_dist = strategy.swing_stop_and_tp(h15_slice, sig, entry, a)
                    ch_rate = (float(fee_pct) + float(slippage_pct)) / 100.0
                    loss_u = r_dist + (entry + max(0.0, stop)) * ch_rate
                    qty = min((equity * eff_risk_pct / 100.0) / loss_u, equity * float(leverage) / entry) if loss_u > 0 else 0.0
                    if qty > 0:
                        open_pos = {
                            "opened_at": bar_ts,
                            "side": sig,
                            "entry": entry,
                            "stop": stop,
                            "tp": tp,
                            "r_dist": r_dist,
                            "qty": qty,
                            "entry_fee": accounting.calc_fee(entry, qty, fee_pct),
                            "entry_slip": accounting.calc_slippage(entry, qty, slippage_pct),
                            "signal_note": why,
                        }

        mtm = _mtm(equity, open_pos, bar["close"], bar_ts, mtype, fee_pct, slippage_pct, funding_rate_pct)
        if mtm > peak_equity:
            peak_equity = mtm
        dd = peak_equity - mtm
        dd_pct = (dd / peak_equity * 100.0) if peak_equity > 0 else 0.0
        eq_curve.append({"ts": bar_ts, "dt": bar["dt"], "equity": mtm, "drawdown": dd, "drawdown_pct": dd_pct})

    if open_pos is not None:
        lb = df_feat.iloc[-1]
        rec = _close_pos(open_pos, float(lb["close"]), float(lb["ts_sec"]), "end_of_backtest", pair, mtype, fee_pct, slippage_pct, funding_rate_pct)
        equity += rec["pnl"]
        trades.append(rec)

    tdf = pd.DataFrame(trades)
    total_trades = len(tdf)
    net_profit = equity - float(initial_capital)
    wins = tdf[tdf["pnl"] > 0] if not tdf.empty else tdf
    losses = tdf[tdf["pnl"] <= 0] if not tdf.empty else tdf
    gp = float(wins["pnl"].sum()) if not wins.empty else 0.0
    gl = abs(float(losses["pnl"].sum())) if not losses.empty else 0.0
    pf = (gp / gl) if gl > 0 else (float("inf") if gp > 0 else None)

    return {
        "ok": True,
        "pair": pair,
        "market_type": mtype,
        "initial_capital": float(initial_capital),
        "final_equity": equity,
        "net_profit": net_profit,
        "total_return_pct": (net_profit / float(initial_capital) * 100.0) if initial_capital > 0 else 0.0,
        "total_trades": total_trades,
        "win_rate": (len(wins) / total_trades * 100.0) if total_trades > 0 else None,
        "profit_factor": pf,
        "expectancy": (net_profit / total_trades) if total_trades > 0 else None,
        "max_drawdown": max((pt["drawdown"] for pt in eq_curve), default=0.0),
        "max_drawdown_pct": max((pt["drawdown_pct"] for pt in eq_curve), default=0.0),
        "daily_loss_breaches": daily_loss_breaches,
        "daily_forced_closes": daily_forced_closes,
        "session_rejected_signals": session_rejected,
        "trades": tdf,
        "equity_curve": pd.DataFrame(eq_curve),
    }
