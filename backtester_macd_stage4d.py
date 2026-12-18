"""Stage 4D Experimental MACD Backtester — LONG + SHORT with 3% IST Daily Loss Limit.
Completely isolated from Stage 4C, Stage 4B, Stage 4, Stage 3, S4, Model B, Original S4.4, bot.db, and dashboard.py.
"""
import numpy as np
import pandas as pd

import strategy_macd_exp as smacd
import backtester_macd_exp as bmacd
import backtester_macd_stage3 as s3
import backtester_macd_stage4b as s4b


def run_stage4d_backtest(
    ltf_df: pd.DataFrame,
    h4_df: pd.DataFrame,
    allow_long: bool = True,
    allow_short: bool = True,
    daily_loss_pct: float | None = 3.0,
    initial_capital: float = bmacd.DEFAULT_CAPITAL,
    risk_pct: float = bmacd.DEFAULT_RISK_PCT,
    rr_ratio: float = bmacd.DEFAULT_RR,
    fee_pct: float = bmacd.DEFAULT_FEE_PCT,
    slippage_pct: float = bmacd.DEFAULT_SLIPPAGE_PCT,
    funding_rate_pct: float = bmacd.DEFAULT_FUNDING_PCT,
    max_leverage: float = bmacd.DEFAULT_MAX_LEVERAGE,
) -> dict:
    """Run Exp D1 LONG + SHORT with 3% IST-calendar-day loss limit."""
    interval_sec = 900
    ind = s3.compute_causal_atr_threshold(smacd.precompute_indicators(ltf_df), q=0.33)
    bar_open_sec = bmacd._to_sec(ind["time"])
    bar_close_sec = bar_open_sec + float(interval_sec)
    h4_aligned = bmacd.align_4h_direction_to_ltf(ind, h4_df, interval_sec)

    equity = float(initial_capital)
    peak_equity = equity
    max_dd = 0.0
    max_dd_pct = 0.0
    equity_curve = [{"ts": float(bar_open_sec[0]), "equity": equity, "drawdown": 0.0, "drawdown_pct": 0.0}] if len(ind) else []

    trades = []
    pos = None
    pending_daily_exit = False
    n = len(ind)
    fee_rate = float(fee_pct) / 100.0
    slip_rate = float(slippage_pct) / 100.0
    fund_rate = float(funding_rate_pct) / 100.0
    charge_rate = fee_rate + slip_rate

    opens = ind["open"].astype(float).values
    highs = ind["high"].astype(float).values
    lows = ind["low"].astype(float).values
    closes = ind["close"].astype(float).values
    atrs = ind["atr14"].astype(float).values
    atr_pcts = ind["atr_pct"].astype(float).values
    atr_threshs = ind["atr_pct_thresh"].astype(float).values
    shs = ind["confirmed_swing_high"].astype(float).values
    sls = ind["confirmed_swing_low"].astype(float).values

    cur_ist_day = s4b._ist_date(float(bar_open_sec[0])) if n else None
    day_start_equity = equity
    day_realized_pnl = 0.0
    day_breached = False
    breach_days = set()
    breach_count = 0
    blocked_signals = 0
    closed_by_daily_limit = 0
    daily_pnl_records = {}

    def _unrealized_net(p: dict, mark_px: float) -> float:
        d = 1.0 if p["side"] == "LONG" else -1.0
        gross = (mark_px - p["entry_price"]) * p["qty"] * d
        x_fee = mark_px * p["qty"] * fee_rate
        x_slip = mark_px * p["qty"] * slip_rate
        return gross - (p["entry_fee"] + x_fee) - (p["entry_slip"] + x_slip) - p["funding"]

    def _close_pos(exit_px: float, exit_ts: float, exit_reason: str):
        nonlocal equity, peak_equity, max_dd, max_dd_pct, pos, pending_daily_exit
        nonlocal day_realized_pnl, day_breached, breach_count, closed_by_daily_limit
        d = 1.0 if pos["side"] == "LONG" else -1.0
        qty = pos["qty"]
        entry_px = pos["entry_price"]
        gross = (exit_px - entry_px) * qty * d
        x_fee = exit_px * qty * fee_rate
        x_slip = exit_px * qty * slip_rate
        total_fees = pos["entry_fee"] + x_fee
        total_slip = pos["entry_slip"] + x_slip
        funding = pos["funding"]
        net = gross - total_fees - total_slip - funding
        equity += net
        day_realized_pnl += net
        if exit_reason == "daily_loss_limit":
            closed_by_daily_limit += 1

        peak_equity = max(peak_equity, equity)
        dd = peak_equity - equity
        dd_pct = (dd / peak_equity * 100.0) if peak_equity > 0 else 0.0
        max_dd = max(max_dd, dd)
        max_dd_pct = max(max_dd_pct, dd_pct)
        hold_hours = max(0.0, (exit_ts - pos["entry_ts"]) / 3600.0)

        trades.append({
            "trade_id": len(trades) + 1,
            "side": pos["side"],
            "h4_direction": pos["h4_dir"],
            "entry_ts": pos["entry_ts"],
            "entry_dt": str(pd.to_datetime(pos["entry_ts"], unit="s", utc=True)),
            "exit_ts": exit_ts,
            "exit_dt": str(pd.to_datetime(exit_ts, unit="s", utc=True)),
            "entry_price": round(entry_px, 4),
            "exit_price": round(exit_px, 4),
            "stop_loss": round(pos["sl"], 4),
            "take_profit": round(pos["tp"], 4),
            "qty": qty,
            "notional_usdt": round(entry_px * qty, 2),
            "gross_pnl": round(gross, 4),
            "fees": round(total_fees, 4),
            "slippage": round(total_slip, 4),
            "funding": round(funding, 4),
            "net_pnl": round(net, 4),
            "exit_reason": exit_reason,
            "holding_hours": round(hold_hours, 4),
            "equity_after": round(equity, 2),
        })
        equity_curve.append({"ts": float(exit_ts), "equity": equity, "drawdown": dd, "drawdown_pct": dd_pct})
        pos = None
        pending_daily_exit = False

        if daily_loss_pct is not None and not day_breached:
            thresh = day_start_equity * (float(daily_loss_pct) / 100.0)
            if day_realized_pnl <= -thresh:
                day_breached = True
                breach_count += 1
                breach_days.add(cur_ist_day)

    for i in range(n - 1):
        bar_day = s4b._ist_date(float(bar_open_sec[i]))
        if bar_day != cur_ist_day:
            daily_pnl_records[str(cur_ist_day)] = day_realized_pnl
            cur_ist_day = bar_day
            mtm = _unrealized_net(pos, float(opens[i])) if pos is not None else 0.0
            day_start_equity = equity + mtm
            day_realized_pnl = 0.0
            day_breached = False

        if pos is not None:
            if pending_daily_exit:
                _close_pos(float(opens[i]), float(bar_open_sec[i]), "daily_loss_limit")
            else:
                n_settle = bmacd._count_funding_settlements(float(bar_open_sec[i]), float(bar_close_sec[i]))
                if n_settle > 0:
                    pos["funding"] += (pos["entry_price"] * pos["qty"]) * fund_rate * n_settle

                o_px, h_px, l_px, c_px = float(opens[i]), float(highs[i]), float(lows[i]), float(closes[i])
                if pos["side"] == "LONG":
                    if o_px <= pos["sl"]:
                        _close_pos(o_px, float(bar_open_sec[i]), "stop_loss")
                    elif l_px <= pos["sl"]:
                        _close_pos(pos["sl"], float(bar_close_sec[i]), "stop_loss")
                    elif h_px >= pos["tp"]:
                        _close_pos(pos["tp"], float(bar_close_sec[i]), "take_profit")
                    elif s3._is_cutoff_bar_ist(float(bar_close_sec[i])):
                        _close_pos(c_px, float(bar_close_sec[i]), "session_cutoff")
                    elif daily_loss_pct is not None and not day_breached:
                        thresh = day_start_equity * (float(daily_loss_pct) / 100.0)
                        if day_realized_pnl + _unrealized_net(pos, c_px) <= -thresh:
                            day_breached = True
                            breach_count += 1
                            breach_days.add(cur_ist_day)
                            pending_daily_exit = True
                else:
                    if o_px >= pos["sl"]:
                        _close_pos(o_px, float(bar_open_sec[i]), "stop_loss")
                    elif h_px >= pos["sl"]:
                        _close_pos(pos["sl"], float(bar_close_sec[i]), "stop_loss")
                    elif l_px <= pos["tp"]:
                        _close_pos(pos["tp"], float(bar_close_sec[i]), "take_profit")
                    elif s3._is_cutoff_bar_ist(float(bar_close_sec[i])):
                        _close_pos(c_px, float(bar_close_sec[i]), "session_cutoff")
                    elif daily_loss_pct is not None and not day_breached:
                        thresh = day_start_equity * (float(daily_loss_pct) / 100.0)
                        if day_realized_pnl + _unrealized_net(pos, c_px) <= -thresh:
                            day_breached = True
                            breach_count += 1
                            breach_days.add(cur_ist_day)
                            pending_daily_exit = True

        if pos is None:
            sig = smacd.evaluate_entry_at_bar(ind, i, h4_dir=h4_aligned[i], use_4h_filter=True)
            if sig == "LONG" and not allow_long:
                sig = "NO_TRADE"
            if sig == "SHORT" and not allow_short:
                sig = "NO_TRADE"
            if sig in ("LONG", "SHORT"):
                entry_ts = float(bar_open_sec[i + 1])
                if not s3._in_entry_window_ist(entry_ts):
                    continue
                ap, th = atr_pcts[i], atr_threshs[i]
                if not (np.isfinite(ap) and np.isfinite(th) and ap > th):
                    continue
                if daily_loss_pct is not None and day_breached:
                    blocked_signals += 1
                    continue

                entry_px = float(opens[i + 1])
                atr_v = float(atrs[i])
                buf = max(atr_v * smacd.ATR_BUFFER_MULT, entry_px * 0.0005)
                if sig == "LONG":
                    sl = float(sls[i]) - buf
                    if sl >= entry_px:
                        sl = entry_px - max(atr_v, entry_px * 0.002)
                    r_dist = entry_px - sl
                    tp = entry_px + float(rr_ratio) * r_dist
                else:
                    sl = float(shs[i]) + buf
                    if sl <= entry_px:
                        sl = entry_px + max(atr_v, entry_px * 0.002)
                    r_dist = sl - entry_px
                    tp = entry_px - float(rr_ratio) * r_dist

                if r_dist > 0 and equity > 0:
                    risk_amt = equity * (float(risk_pct) / 100.0)
                    loss_per_unit = r_dist + (entry_px + max(0.0, sl)) * charge_rate
                    qty = risk_amt / loss_per_unit if loss_per_unit > 0 else 0.0
                    qty = min(qty, (equity * float(max_leverage)) / entry_px)
                    if qty > 0:
                        pos = {
                            "side": sig,
                            "h4_dir": h4_aligned[i],
                            "entry_ts": entry_ts,
                            "entry_price": entry_px,
                            "sl": sl,
                            "tp": tp,
                            "qty": qty,
                            "entry_fee": entry_px * qty * fee_rate,
                            "entry_slip": entry_px * qty * slip_rate,
                            "funding": 0.0,
                        }
                        pending_daily_exit = False

    if pos is not None:
        _close_pos(float(closes[-1]), float(bar_close_sec[-1]), "end_of_data")
    if cur_ist_day is not None:
        daily_pnl_records[str(cur_ist_day)] = day_realized_pnl

    summary = bmacd.summarize_backtest(
        trades=trades,
        equity_curve=equity_curve,
        initial_capital=initial_capital,
        final_equity=equity,
        max_drawdown=max_dd,
        max_drawdown_pct=max_dd_pct,
        timeframe="15m",
        use_4h_filter=True,
    )
    exits = summary["trades_df"]["exit_reason"].value_counts().to_dict() if not summary["trades_df"].empty else {}
    summary["exit_breakdown"]["session_cutoff"] = int(exits.get("session_cutoff", 0))
    summary["exit_breakdown"]["daily_loss_limit"] = int(exits.get("daily_loss_limit", 0))
    summary["daily_loss_limit_pct"] = daily_loss_pct
    summary["daily_breaches"] = int(breach_count)
    summary["days_blocked"] = int(len(breach_days))
    summary["blocked_signals"] = int(blocked_signals)
    summary["closed_by_daily_limit"] = int(closed_by_daily_limit)
    summary["max_daily_loss_usdt"] = round(float(min(daily_pnl_records.values())) if daily_pnl_records else 0.0, 2)
    return summary
