"""Experimental MACD Backtester — Isolated from S4 / backtester.py / bot.db."""
import math
import numpy as np
import pandas as pd

import strategy_macd_exp as smacd

DEFAULT_CAPITAL = 20000.0
DEFAULT_RISK_PCT = 0.5
DEFAULT_RR = 2.0
DEFAULT_FEE_PCT = 0.059        # ESTIMATED: 0.05% taker + 18% GST
DEFAULT_SLIPPAGE_PCT = 0.05    # ESTIMATED: 0.05% per side
DEFAULT_FUNDING_PCT = 0.01     # ESTIMATED: 0.01% per 8h UTC settlement
DEFAULT_MAX_LEVERAGE = 3.0


def _to_sec(ts_series: pd.Series) -> np.ndarray:
    vals = ts_series.astype(float).values
    return np.where(vals > 1e12, vals / 1000.0, vals)


def align_4h_direction_to_ltf(ltf_df: pd.DataFrame, h4_df: pd.DataFrame, interval_sec: int) -> list[str]:
    """Strictly causal alignment: at LTF bar i (closing at open_sec[i] + interval_sec),
    use only the latest 4H bar whose close time (h4_open_sec + 14400) <= ltf_close_sec[i].
    """
    if h4_df is None or h4_df.empty:
        return ["SIDEWAYS"] * len(ltf_df)

    h4_dirs = smacd.classify_4h_direction(h4_df).values
    h4_close_sec = _to_sec(h4_df["time"]) + 14400.0
    ltf_close_sec = _to_sec(ltf_df["time"]) + float(interval_sec)

    aligned = []
    h4_idx = -1
    n4 = len(h4_close_sec)
    for t_close in ltf_close_sec:
        while h4_idx + 1 < n4 and h4_close_sec[h4_idx + 1] <= t_close:
            h4_idx += 1
        aligned.append(str(h4_dirs[h4_idx]) if h4_idx >= 0 else "SIDEWAYS")
    return aligned


def _count_funding_settlements(open_sec: float, close_sec: float) -> int:
    """Count 8-hour UTC funding settlements (00:00, 08:00, 16:00 UTC) in (open_sec, close_sec]."""
    if close_sec <= open_sec:
        return 0
    first_slot = math.floor(open_sec / 28800.0) + 1
    last_slot = math.floor(close_sec / 28800.0)
    return max(0, int(last_slot - first_slot + 1))


def run_macd_backtest(
    ltf_df: pd.DataFrame,
    h4_df: pd.DataFrame | None,
    timeframe: str,
    use_4h_filter: bool,
    initial_capital: float = DEFAULT_CAPITAL,
    risk_pct: float = DEFAULT_RISK_PCT,
    rr_ratio: float = DEFAULT_RR,
    fee_pct: float = DEFAULT_FEE_PCT,
    slippage_pct: float = DEFAULT_SLIPPAGE_PCT,
    funding_rate_pct: float = DEFAULT_FUNDING_PCT,
    max_leverage: float = DEFAULT_MAX_LEVERAGE,
    vol_mult: float = smacd.VOL_MULT,
) -> dict:
    """Run look-ahead-free MACD (12, 26, 9) backtest with swing SL, 1:2 TP, and opposite MACD exit."""
    interval_sec = 300 if timeframe == "5m" else 900
    ind = smacd.precompute_indicators(ltf_df)
    bar_open_sec = _to_sec(ind["time"])
    bar_close_sec = bar_open_sec + float(interval_sec)
    h4_aligned = align_4h_direction_to_ltf(ind, h4_df, interval_sec) if use_4h_filter else ["NONE"] * len(ind)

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

    opens = ind["open"].astype(float).values
    highs = ind["high"].astype(float).values
    lows = ind["low"].astype(float).values
    closes = ind["close"].astype(float).values
    atrs = ind["atr14"].astype(float).values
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
            "timeframe": timeframe,
            "use_4h_filter": use_4h_filter,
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
        # 1. Manage open position on bar i
        if pos is not None:
            # Execute pending opposite MACD exit at open of bar i
            if pending_opposite_exit:
                _close_pos(float(opens[i]), float(bar_open_sec[i]), "opposite_macd")
            else:
                # Accrue 8h UTC funding settlements occurring in (bar_open_sec[i], bar_close_sec[i]]
                n_settle = _count_funding_settlements(float(bar_open_sec[i]), float(bar_close_sec[i]))
                if n_settle > 0:
                    pos["funding"] += (pos["entry_price"] * pos["qty"]) * fund_rate * n_settle

                o_px, h_px, l_px = float(opens[i]), float(highs[i]), float(lows[i])
                if pos["side"] == "LONG":
                    if o_px <= pos["sl"]:
                        _close_pos(o_px, float(bar_open_sec[i]), "stop_loss")
                    elif l_px <= pos["sl"]:
                        _close_pos(pos["sl"], float(bar_close_sec[i]), "stop_loss")
                    elif h_px >= pos["tp"]:
                        _close_pos(pos["tp"], float(bar_close_sec[i]), "take_profit")
                    elif bear_cross[i]:
                        pending_opposite_exit = True
                else:
                    if o_px >= pos["sl"]:
                        _close_pos(o_px, float(bar_open_sec[i]), "stop_loss")
                    elif h_px >= pos["sl"]:
                        _close_pos(pos["sl"], float(bar_close_sec[i]), "stop_loss")
                    elif l_px <= pos["tp"]:
                        _close_pos(pos["tp"], float(bar_close_sec[i]), "take_profit")
                    elif bull_cross[i]:
                        pending_opposite_exit = True

        # 2. Evaluate new entry at close of bar i -> executes at open of bar i + 1
        if pos is None:
            sig = smacd.evaluate_entry_at_bar(
                ind, i, h4_dir=h4_aligned[i], use_4h_filter=use_4h_filter, vol_mult=vol_mult
            )
            if sig in ("LONG", "SHORT"):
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
                            "entry_ts": float(bar_open_sec[i + 1]),
                            "entry_price": entry_px,
                            "sl": sl,
                            "tp": tp,
                            "qty": qty,
                            "entry_fee": entry_px * qty * fee_rate,
                            "entry_slip": entry_px * qty * slip_rate,
                            "funding": 0.0,
                        }
                        pending_opposite_exit = False

    # Close any remaining open position at final available bar close
    if pos is not None:
        _close_pos(float(closes[-1]), float(bar_close_sec[-1]), "end_of_data")

    return summarize_backtest(
        trades=trades,
        equity_curve=equity_curve,
        initial_capital=initial_capital,
        final_equity=equity,
        max_drawdown=max_dd,
        max_drawdown_pct=max_dd_pct,
        timeframe=timeframe,
        use_4h_filter=use_4h_filter,
    )


def summarize_backtest(
    trades: list[dict],
    equity_curve: list[dict],
    initial_capital: float,
    final_equity: float,
    max_drawdown: float,
    max_drawdown_pct: float,
    timeframe: str,
    use_4h_filter: bool,
) -> dict:
    tdf = pd.DataFrame(trades)
    if tdf.empty:
        return {
            "timeframe": timeframe,
            "use_4h_filter": use_4h_filter,
            "total_trades": 0,
            "long_trades": 0,
            "short_trades": 0,
            "win_rate_pct": 0.0,
            "long_win_rate_pct": 0.0,
            "short_win_rate_pct": 0.0,
            "gross_profit": 0.0,
            "gross_loss": 0.0,
            "gross_pnl": 0.0,
            "net_pnl": 0.0,
            "profit_factor": 0.0,
            "max_drawdown": 0.0,
            "max_drawdown_pct": 0.0,
            "avg_holding_hours": 0.0,
            "avg_win": 0.0,
            "avg_loss": 0.0,
            "total_fees": 0.0,
            "total_slippage": 0.0,
            "total_funding": 0.0,
            "exit_breakdown": {"stop_loss": 0, "take_profit": 0, "opposite_macd": 0, "end_of_data": 0},
            "monthly": [],
            "trades_df": tdf,
            "equity_curve": pd.DataFrame(equity_curve),
        }

    wins = tdf[tdf["net_pnl"] > 0]
    losses = tdf[tdf["net_pnl"] <= 0]
    longs = tdf[tdf["side"] == "LONG"]
    shorts = tdf[tdf["side"] == "SHORT"]

    gross_profit = float(tdf.loc[tdf["gross_pnl"] > 0, "gross_pnl"].sum())
    gross_loss = float(tdf.loc[tdf["gross_pnl"] <= 0, "gross_pnl"].sum())
    net_pos = float(wins["net_pnl"].sum())
    net_neg = abs(float(losses["net_pnl"].sum()))
    pf = (net_pos / net_neg) if net_neg > 0 else (float("inf") if net_pos > 0 else 0.0)

    tdf["month"] = pd.to_datetime(tdf["exit_ts"], unit="s", utc=True).dt.strftime("%Y-%m")
    monthly = (
        tdf.groupby("month", as_index=False)
        .agg(
            trades=("trade_id", "count"),
            wins=("net_pnl", lambda s: int((s > 0).sum())),
            gross_pnl=("gross_pnl", "sum"),
            net_pnl=("net_pnl", "sum"),
            fees=("fees", "sum"),
            slippage=("slippage", "sum"),
            funding=("funding", "sum"),
        )
        .to_dict("records")
    )

    exits = tdf["exit_reason"].value_counts().to_dict()
    return {
        "timeframe": timeframe,
        "use_4h_filter": use_4h_filter,
        "total_trades": int(len(tdf)),
        "long_trades": int(len(longs)),
        "short_trades": int(len(shorts)),
        "win_rate_pct": round(float(len(wins) / len(tdf) * 100.0), 2),
        "long_win_rate_pct": round(float((longs["net_pnl"] > 0).mean() * 100.0), 2) if len(longs) else 0.0,
        "short_win_rate_pct": round(float((shorts["net_pnl"] > 0).mean() * 100.0), 2) if len(shorts) else 0.0,
        "long_net_pnl": round(float(longs["net_pnl"].sum()), 2) if len(longs) else 0.0,
        "short_net_pnl": round(float(shorts["net_pnl"].sum()), 2) if len(shorts) else 0.0,
        "gross_profit": round(gross_profit, 2),
        "gross_loss": round(gross_loss, 2),
        "gross_pnl": round(float(tdf["gross_pnl"].sum()), 2),
        "net_pnl": round(float(tdf["net_pnl"].sum()), 2),
        "final_equity": round(float(final_equity), 2),
        "profit_factor": round(pf, 3) if math.isfinite(pf) else 999.0,
        "max_drawdown": round(float(max_drawdown), 2),
        "max_drawdown_pct": round(float(max_drawdown_pct), 2),
        "avg_holding_hours": round(float(tdf["holding_hours"].mean()), 2),
        "avg_win": round(float(wins["net_pnl"].mean()), 2) if len(wins) else 0.0,
        "avg_loss": round(float(losses["net_pnl"].mean()), 2) if len(losses) else 0.0,
        "total_fees": round(float(tdf["fees"].sum()), 2),
        "total_slippage": round(float(tdf["slippage"].sum()), 2),
        "total_funding": round(float(tdf["funding"].sum()), 2),
        "exit_breakdown": {
            "stop_loss": int(exits.get("stop_loss", 0)),
            "take_profit": int(exits.get("take_profit", 0)),
            "opposite_macd": int(exits.get("opposite_macd", 0)),
            "end_of_data": int(exits.get("end_of_data", 0)),
        },
        "monthly": monthly,
        "trades_df": tdf,
        "equity_curve": pd.DataFrame(equity_curve),
    }
