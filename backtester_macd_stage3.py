"""Stage 3 Experimental MACD Backtester — IST Schedule + Causal ATR Volatility Filter.
Completely isolated from Test 4, S4, Model B, Original S4.4, and bot.db.
"""
import math
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd

import strategy_macd_exp as smacd
import backtester_macd_exp as bmacd

IST = ZoneInfo("Asia/Kolkata")
ROLLING_30D_15M_BARS = 30 * 96  # 2,880 15-minute bars = 30 days


def compute_causal_atr_threshold(ind_df: pd.DataFrame, window_bars: int = ROLLING_30D_15M_BARS, q: float = 0.33) -> pd.DataFrame:
    """Attach ATR% and causal rolling 33rd percentile using ONLY preceding observations."""
    out = ind_df.copy()
    out["atr_pct"] = (out["atr14"].astype(float) / out["close"].astype(float)) * 100.0
    out["atr_pct_thresh"] = out["atr_pct"].shift(1).rolling(int(window_bars), min_periods=96).quantile(float(q))
    return out


def _ist_hm(ts_sec: float) -> tuple[int, int]:
    dt = pd.to_datetime(ts_sec, unit="s", utc=True).tz_convert(IST)
    return int(dt.hour), int(dt.minute)


def _in_entry_window_ist(ts_sec: float) -> bool:
    h, m = _ist_hm(ts_sec)
    mins = h * 60 + m
    return (6 * 60 + 30) <= mins < (23 * 60 + 30)


def _is_cutoff_bar_ist(bar_close_sec: float) -> bool:
    """True when a 15M bar closes at or after 23:30 IST (i.e. 23:15-23:30 IST bar) or before 06:30 IST."""
    h, m = _ist_hm(bar_close_sec)
    mins = h * 60 + m
    return mins >= (23 * 60 + 30) or mins <= (6 * 60 + 30)


def run_stage3_backtest(
    ltf_df: pd.DataFrame,
    h4_df: pd.DataFrame,
    allow_long: bool = True,
    allow_short: bool = True,
    use_schedule: bool = True,
    use_vol_filter: bool = True,
    use_opposite_macd_exit: bool = True,
    atr_quantile: float = 0.33,
    initial_capital: float = bmacd.DEFAULT_CAPITAL,
    risk_pct: float = bmacd.DEFAULT_RISK_PCT,
    rr_ratio: float = bmacd.DEFAULT_RR,
    fee_pct: float = bmacd.DEFAULT_FEE_PCT,
    slippage_pct: float = bmacd.DEFAULT_SLIPPAGE_PCT,
    funding_rate_pct: float = bmacd.DEFAULT_FUNDING_PCT,
    max_leverage: float = bmacd.DEFAULT_MAX_LEVERAGE,
) -> dict:
    """Run Stage 3 15M MACD + 4H filter experiment with optional IST schedule, causal ATR filter, and exit toggle."""
    interval_sec = 900
    ind = compute_causal_atr_threshold(smacd.precompute_indicators(ltf_df), q=atr_quantile)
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
    pending_opposite_exit = False
    n = len(ind)
    fee_rate = float(fee_pct) / 100.0
    slip_rate = float(slippage_pct) / 100.0
    fund_rate = float(funding_rate_pct) / 100.0
    charge_rate = fee_rate + slip_rate

    vol_filtered_count = 0
    session_filtered_count = 0
    raw_eligible_signals = 0

    opens = ind["open"].astype(float).values
    highs = ind["high"].astype(float).values
    lows = ind["low"].astype(float).values
    closes = ind["close"].astype(float).values
    atrs = ind["atr14"].astype(float).values
    atr_pcts = ind["atr_pct"].astype(float).values
    atr_threshs = ind["atr_pct_thresh"].astype(float).values
    shs = ind["confirmed_swing_high"].astype(float).values
    sls = ind["confirmed_swing_low"].astype(float).values
    bull_cross = ind["bull_cross"].astype(bool).values
    bear_cross = ind["bear_cross"].astype(bool).values

    def _close_pos(exit_px: float, exit_ts: float, exit_reason: str):
        nonlocal equity, peak_equity, max_dd, max_dd_pct, pos, pending_opposite_exit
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
        pending_opposite_exit = False

    for i in range(n - 1):
        if pos is not None:
            if pending_opposite_exit and use_opposite_macd_exit:
                _close_pos(float(opens[i]), float(bar_open_sec[i]), "opposite_macd")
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
                    elif use_schedule and _is_cutoff_bar_ist(float(bar_close_sec[i])):
                        _close_pos(c_px, float(bar_close_sec[i]), "session_cutoff")
                    elif use_opposite_macd_exit and bear_cross[i]:
                        pending_opposite_exit = True
                else:
                    if o_px >= pos["sl"]:
                        _close_pos(o_px, float(bar_open_sec[i]), "stop_loss")
                    elif h_px >= pos["sl"]:
                        _close_pos(pos["sl"], float(bar_close_sec[i]), "stop_loss")
                    elif l_px <= pos["tp"]:
                        _close_pos(pos["tp"], float(bar_close_sec[i]), "take_profit")
                    elif use_schedule and _is_cutoff_bar_ist(float(bar_close_sec[i])):
                        _close_pos(c_px, float(bar_close_sec[i]), "session_cutoff")
                    elif use_opposite_macd_exit and bull_cross[i]:
                        pending_opposite_exit = True

        if pos is None:
            sig = smacd.evaluate_entry_at_bar(ind, i, h4_dir=h4_aligned[i], use_4h_filter=True)
            if sig == "LONG" and not allow_long:
                sig = "NO_TRADE"
            if sig == "SHORT" and not allow_short:
                sig = "NO_TRADE"
            if sig in ("LONG", "SHORT"):
                raw_eligible_signals += 1
                entry_ts = float(bar_open_sec[i + 1])
                if use_schedule and not _in_entry_window_ist(entry_ts):
                    session_filtered_count += 1
                    continue
                if use_vol_filter:
                    ap = atr_pcts[i]
                    th = atr_threshs[i]
                    if not (np.isfinite(ap) and np.isfinite(th) and ap > th):
                        vol_filtered_count += 1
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
                        pending_opposite_exit = False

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
    exits = summary["trades_df"]["exit_reason"].value_counts().to_dict() if not summary["trades_df"].empty else {}
    summary["exit_breakdown"]["session_cutoff"] = int(exits.get("session_cutoff", 0))
    summary["raw_eligible_signals"] = raw_eligible_signals
    summary["session_filtered_count"] = session_filtered_count
    summary["vol_filtered_count"] = vol_filtered_count
    return summary
