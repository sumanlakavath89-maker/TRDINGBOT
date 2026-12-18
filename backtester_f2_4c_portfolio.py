"""Isolated Combined Portfolio Backtester: F2 Breakout-Quality LONG + Stage 4C Exp D1 SHORT."""
import numpy as np
import pandas as pd

import strategy_macd_exp as smacd
import backtester_macd_exp as bmacd
import backtester_macd_stage3 as s3
import backtester_macd_stage4b as s4b
import backtester_adx_long_exp as adx_exp


def run_f2_4c_portfolio(
    ltf_df: pd.DataFrame,
    h4_df: pd.DataFrame,
    enable_long: bool = True,
    enable_short: bool = True,
    daily_loss_pct: float = 3.0,
    initial_capital: float = bmacd.DEFAULT_CAPITAL,
    risk_pct: float = bmacd.DEFAULT_RISK_PCT,
    rr_ratio: float = bmacd.DEFAULT_RR,
    fee_pct: float = bmacd.DEFAULT_FEE_PCT,
    slippage_pct: float = bmacd.DEFAULT_SLIPPAGE_PCT,
    funding_rate_pct: float = bmacd.DEFAULT_FUNDING_PCT,
    max_leverage: float = bmacd.DEFAULT_MAX_LEVERAGE,
) -> dict:
    interval_sec = 900
    ind = s3.compute_causal_atr_threshold(smacd.precompute_indicators(ltf_df), q=0.33)
    dmi = adx_exp.compute_adx_di(ind, 14)
    ind["adx14"] = dmi["adx14"]
    ind["plus_di"] = dmi["plus_di"]
    ind["minus_di"] = dmi["minus_di"]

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
    pending_retest = None
    n = len(ind)
    fee_rate = float(fee_pct) / 100.0
    slip_rate = float(slippage_pct) / 100.0
    fund_rate = float(funding_rate_pct) / 100.0
    charge_rate = fee_rate + slip_rate

    opens = ind["open"].astype(float).values
    highs = ind["high"].astype(float).values
    lows = ind["low"].astype(float).values
    closes = ind["close"].astype(float).values
    vols = ind["volume"].astype(float).values
    vol_smas = ind["vol_sma"].astype(float).values
    atrs = ind["atr14"].astype(float).values
    atr_pcts = ind["atr_pct"].astype(float).values
    atr_threshs = ind["atr_pct_thresh"].astype(float).values
    shs = ind["confirmed_swing_high"].astype(float).values
    sls = ind["confirmed_swing_low"].astype(float).values
    macds = ind["macd"].astype(float).values
    sigs = ind["macd_signal"].astype(float).values
    adxs = ind["adx14"].astype(float).values
    pdis = ind["plus_di"].astype(float).values
    mdis = ind["minus_di"].astype(float).values

    cur_ist_day = s4b._ist_date(float(bar_open_sec[0])) if n else None
    day_start_equity = equity
    day_realized_pnl = 0.0
    day_breached = False
    breach_count = 0
    blocked_long_overlap = 0
    blocked_short_overlap = 0

    def _unrealized_net(p: dict, mark_px: float) -> float:
        d = 1.0 if p["side"] == "LONG" else -1.0
        gross = (mark_px - p["entry_price"]) * p["qty"] * d
        return gross - (p["entry_fee"] + mark_px * p["qty"] * fee_rate) - (p["entry_slip"] + mark_px * p["qty"] * slip_rate) - p["funding"]

    def _close_pos(exit_px: float, exit_ts: float, exit_reason: str):
        nonlocal equity, peak_equity, max_dd, max_dd_pct, pos, pending_daily_exit
        nonlocal day_realized_pnl, day_breached, breach_count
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

        peak_equity = max(peak_equity, equity)
        dd = peak_equity - equity
        dd_pct = (dd / peak_equity * 100.0) if peak_equity > 0 else 0.0
        max_dd = max(max_dd, dd)
        max_dd_pct = max(max_dd_pct, dd_pct)
        hold_hours = max(0.0, (exit_ts - pos["entry_ts"]) / 3600.0)

        trades.append({
            "trade_id": len(trades) + 1,
            "side": pos["side"],
            "strategy": pos["strategy"],
            "entry_ts": pos["entry_ts"],
            "entry_dt": str(pd.to_datetime(pos["entry_ts"], unit="s", utc=True)),
            "exit_ts": exit_ts,
            "exit_dt": str(pd.to_datetime(exit_ts, unit="s", utc=True)),
            "entry_price": round(entry_px, 4),
            "exit_price": round(exit_px, 4),
            "stop_loss": round(pos["sl"], 4),
            "take_profit": round(pos["tp"], 4),
            "qty": qty,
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

        if not day_breached and day_realized_pnl <= -day_start_equity * (float(daily_loss_pct) / 100.0):
            day_breached = True
            breach_count += 1

    for i in range(n - 1):
        bar_day = s4b._ist_date(float(bar_open_sec[i]))
        if bar_day != cur_ist_day:
            cur_ist_day = bar_day
            mtm = _unrealized_net(pos, float(opens[i])) if pos is not None else 0.0
            day_start_equity = equity + mtm
            day_realized_pnl = 0.0
            day_breached = False

        if pos is not None:
            pending_retest = None
            o_px, h_px, l_px, c_px = float(opens[i]), float(highs[i]), float(lows[i]), float(closes[i])
            if pending_daily_exit:
                _close_pos(o_px, float(bar_open_sec[i]), "daily_loss_limit")
            else:
                n_settle = bmacd._count_funding_settlements(float(bar_open_sec[i]), float(bar_close_sec[i]))
                if n_settle > 0:
                    pos["funding"] += (pos["entry_price"] * pos["qty"]) * fund_rate * n_settle

                if pos["side"] == "LONG":
                    if o_px <= pos["sl"]:
                        _close_pos(o_px, float(bar_open_sec[i]), "breakeven" if pos["be_moved"] else "stop_loss")
                    elif l_px <= pos["sl"]:
                        _close_pos(pos["sl"], float(bar_close_sec[i]), "breakeven" if pos["be_moved"] else "stop_loss")
                    elif h_px >= pos["tp"]:
                        _close_pos(pos["tp"], float(bar_close_sec[i]), "take_profit")
                    elif s3._is_cutoff_bar_ist(float(bar_close_sec[i])):
                        _close_pos(c_px, float(bar_close_sec[i]), "session_cutoff")
                    else:
                        if not pos["be_moved"] and h_px >= pos["entry_price"] + 1.8 * pos["r_dist"]:
                            pos["sl"] = pos["entry_price"]
                            pos["be_moved"] = True
                        if not day_breached and (day_realized_pnl + _unrealized_net(pos, c_px) <= -day_start_equity * (float(daily_loss_pct) / 100.0)):
                            day_breached = True
                            breach_count += 1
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
                    elif not day_breached and (day_realized_pnl + _unrealized_net(pos, c_px) <= -day_start_equity * (float(daily_loss_pct) / 100.0)):
                        day_breached = True
                        breach_count += 1
                        pending_daily_exit = True

                # Track if SHORT signal fired while LONG was open
                if pos is not None and enable_short and h4_aligned[i] == "BEARISH":
                    if smacd.evaluate_entry_at_bar(ind, i, h4_dir="BEARISH", use_4h_filter=True) == "SHORT":
                        ap, th = atr_pcts[i], atr_threshs[i]
                        if np.isfinite(ap) and np.isfinite(th) and ap > th and s3._in_entry_window_ist(float(bar_open_sec[i + 1])):
                            blocked_short_overlap += 1

        if pos is None and i >= 35:
            h4_d = h4_aligned[i]
            atr_v = float(atrs[i])
            ap, th = float(atr_pcts[i]), float(atr_threshs[i])
            atr_ok = np.isfinite(atr_v) and atr_v > 0 and np.isfinite(ap) and np.isfinite(th) and ap > th

            # 1) F2 LONG (when 4H is BULLISH)
            if enable_long and h4_d == "BULLISH" and np.isfinite(atr_v) and atr_v > 0:
                sh = float(shs[i])
                if np.isfinite(sh):
                    if pending_retest is not None:
                        lvl = pending_retest["level"]
                        if i > pending_retest["expire_bar"] or float(closes[i]) < lvl - atr_v:
                            pending_retest = None
                        else:
                            if float(lows[i]) <= lvl + 0.25 * atr_v:
                                pending_retest["touched"] = True
                            vsma = float(vol_smas[i])
                            bull_candle = float(closes[i]) > float(opens[i]) and float(closes[i]) > float(closes[i - 1]) and float(closes[i]) > lvl
                            macd_ok = float(macds[i]) > float(sigs[i])
                            adx_ok = float(adxs[i]) > 30.0 and float(pdis[i]) > float(mdis[i])
                            vol_ok = np.isfinite(vsma) and vsma > 0 and float(vols[i]) > smacd.VOL_MULT * vsma

                            if pending_retest["touched"] and bull_candle and macd_ok and adx_ok and vol_ok and atr_ok:
                                entry_ts = float(bar_open_sec[i + 1])
                                if s3._in_entry_window_ist(entry_ts) and not day_breached:
                                    entry_px = float(opens[i + 1])
                                    buf = max(atr_v * smacd.ATR_BUFFER_MULT, entry_px * 0.0005)
                                    sl = float(sls[i]) - buf
                                    if sl >= entry_px:
                                        sl = entry_px - max(atr_v, entry_px * 0.002)
                                    r_dist = entry_px - sl
                                    tp = entry_px + float(rr_ratio) * r_dist
                                    if r_dist > 0 and equity > 0:
                                        risk_amt = equity * (float(risk_pct) / 100.0)
                                        loss_per_unit = r_dist + (entry_px + max(0.0, sl)) * charge_rate
                                        qty = min(risk_amt / loss_per_unit, (equity * float(max_leverage)) / entry_px)
                                        if qty > 0:
                                            pos = {
                                                "side": "LONG",
                                                "strategy": "F2_LONG",
                                                "entry_ts": entry_ts,
                                                "entry_price": entry_px,
                                                "sl": sl,
                                                "r_dist": r_dist,
                                                "tp": tp,
                                                "qty": qty,
                                                "entry_fee": entry_px * qty * fee_rate,
                                                "entry_slip": entry_px * qty * slip_rate,
                                                "funding": 0.0,
                                                "be_moved": False,
                                            }
                                            pending_daily_exit = False
                                            pending_retest = None
                                            continue

                    if pending_retest is None and float(closes[i]) > sh and float(closes[i - 1]) <= sh:
                        if float(mdis[i]) < 12.0:
                            pending_retest = {"level": sh, "expire_bar": i + 12, "touched": False}
            else:
                pending_retest = None

            # 2) Stage 4C SHORT (when 4H is BEARISH)
            if enable_short and h4_d == "BEARISH" and atr_ok:
                if smacd.evaluate_entry_at_bar(ind, i, h4_dir="BEARISH", use_4h_filter=True) == "SHORT":
                    entry_ts = float(bar_open_sec[i + 1])
                    if s3._in_entry_window_ist(entry_ts) and not day_breached:
                        entry_px = float(opens[i + 1])
                        buf = max(atr_v * smacd.ATR_BUFFER_MULT, entry_px * 0.0005)
                        sl = float(shs[i]) + buf
                        if sl <= entry_px:
                            sl = entry_px + max(atr_v, entry_px * 0.002)
                        r_dist = sl - entry_px
                        tp = entry_px - float(rr_ratio) * r_dist
                        if r_dist > 0 and equity > 0:
                            risk_amt = equity * (float(risk_pct) / 100.0)
                            loss_per_unit = r_dist + (entry_px + max(0.0, sl)) * charge_rate
                            qty = min(risk_amt / loss_per_unit, (equity * float(max_leverage)) / entry_px)
                            if qty > 0:
                                pos = {
                                    "side": "SHORT",
                                    "strategy": "Stage4C_SHORT",
                                    "entry_ts": entry_ts,
                                    "entry_price": entry_px,
                                    "sl": sl,
                                    "r_dist": r_dist,
                                    "tp": tp,
                                    "qty": qty,
                                    "entry_fee": entry_px * qty * fee_rate,
                                    "entry_slip": entry_px * qty * slip_rate,
                                    "funding": 0.0,
                                    "be_moved": False,
                                }
                                pending_daily_exit = False

    if pos is not None:
        _close_pos(float(closes[-1]), float(bar_close_sec[-1]), "end_of_data")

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
    summary["daily_breaches"] = int(breach_count)
    summary["blocked_long_overlap"] = int(blocked_long_overlap)
    summary["blocked_short_overlap"] = int(blocked_short_overlap)
    return summary
