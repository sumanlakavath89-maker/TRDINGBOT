"""Backtesting engine using the exact same strategy and accounting rules as paper trading.
Enforces swing SL, fixed 1:2 TP, +1.8R breakeven, 0.5% risk incl. charges, and 5% daily loss limit.
Never uses synthetic historical data; prevents look-ahead bias and same-bar re-entry strictly.
"""
import pandas as pd
import market_data
import strategy
import accounting
import cost_model


def _to_sec(ts):
    ts = float(ts)
    return ts / 1000.0 if ts > 1e12 else ts


def _close_bt_position(open_pos, exit_price, bar_ts, reason, pair, mtype, fee_pct, slippage_pct, funding_rate_pct):
    d = 1 if open_pos["side"] == "LONG" else -1
    qty = open_pos["qty"]
    entry = open_pos["entry"]
    e_fee = open_pos["entry_fee"]
    x_fee = accounting.calc_fee(exit_price, qty, fee_pct)
    e_slip = open_pos["entry_slip"]
    x_slip = accounting.calc_slippage(exit_price, qty, slippage_pct)
    funding = accounting.calc_funding(entry, qty, open_pos["opened_at"], bar_ts, funding_rate_pct, mtype)
    gross = (exit_price - entry) * qty * d
    net_pnl = gross - (e_fee + x_fee) - (e_slip + x_slip) - funding
    return {
        "opened_at": open_pos["opened_at"],
        "closed_at": bar_ts,
        "market": pair,
        "market_type": mtype,
        "side": open_pos["side"],
        "entry": entry,
        "exit": float(exit_price),
        "qty": qty,
        "gross_pnl": gross,
        "fees": e_fee + x_fee,
        "slippage": e_slip + x_slip,
        "funding": funding,
        "pnl": net_pnl,
        "reason": reason,
        "signal_note": open_pos["signal_note"],
    }


def _mtm_equity(equity, open_pos, bar_close, bar_ts, mtype, fee_pct, slippage_pct, funding_rate_pct):
    if open_pos is None:
        return equity
    d = 1 if open_pos["side"] == "LONG" else -1
    qty = open_pos["qty"]
    entry = open_pos["entry"]
    gross = (float(bar_close) - entry) * qty * d
    est_exit_fee = accounting.calc_fee(bar_close, qty, fee_pct)
    est_exit_slip = accounting.calc_slippage(bar_close, qty, slippage_pct)
    funding = accounting.calc_funding(entry, qty, open_pos["opened_at"], bar_ts, funding_rate_pct, mtype)
    return equity + gross - open_pos["entry_fee"] - open_pos["entry_slip"] - est_exit_fee - est_exit_slip - funding


def run_backtest(
    pair,
    market_type,
    start_date,
    end_date,
    initial_capital=10000.0,
    risk_pct=0.5,
    daily_loss_pct=5.0,
    leverage=3.0,
    fee_pct=None,
    slippage_pct=0.05,
    funding_rate_pct=0.01,
    atr_stop_mult=1.5,
    atr_trail_mult=2.0,
    adx_min=20.0,
    vol_mult=1.2,
    h1_df=None,
    h4_df=None,
):
    """Run a look-ahead-free backtest on genuine CoinDCX historical candles."""
    mtype = str(market_type).lower()
    if mtype == "spot":
        leverage = 1.0
    eff_risk_pct = min(float(risk_pct), 0.5)

    if fee_pct in ("", None):
        acct_fees = cost_model.fetch_account_fee_rates(pair, mtype)
        return {
            "ok": False,
            "cost_data_complete": False,
            "error": (
                f"Backtest cost data incomplete: {acct_fees['reason']} "
                "Provide verified CoinDCX account fee rates or explicit execution-fill fees (no default 0.05% fallback)."
            ),
        }

    try:
        h1_raw = h1_df.copy() if h1_df is not None else market_data.candles(pair, "1h", limit=1000)
        h4_raw = h4_df.copy() if h4_df is not None else market_data.candles(pair, "4h", limit=1000)
    except Exception as e:
        return {"ok": False, "error": f"Failed to fetch genuine CoinDCX historical candles: {e}"}

    if h1_raw.empty or h4_raw.empty:
        return {"ok": False, "error": "CoinDCX returned empty historical candles; backtest cannot run."}

    h1_raw["ts_sec"] = h1_raw["time"].apply(_to_sec)
    h4_raw["ts_sec"] = h4_raw["time"].apply(_to_sec)

    start_ts = pd.Timestamp(start_date, tz="UTC").timestamp()
    end_ts = pd.Timestamp(end_date, tz="UTC").timestamp() + 86399.0

    h1_in_range = h1_raw[h1_raw["ts_sec"] <= end_ts].reset_index(drop=True)
    h4_in_range = h4_raw[h4_raw["ts_sec"] <= end_ts].reset_index(drop=True)

    if len(h1_in_range) == len(h1_raw) and len(h1_in_range) > 1:
        h1_in_range = h1_in_range.iloc[:-1].reset_index(drop=True)
    if len(h4_in_range) == len(h4_raw) and len(h4_in_range) > 1:
        h4_in_range = h4_in_range.iloc[:-1].reset_index(drop=True)

    if len(h1_in_range) < 65 or len(h4_in_range) < 210:
        return {
            "ok": False,
            "error": (
                f"Insufficient genuine CoinDCX historical candles for {pair} "
                f"(got {len(h1_in_range)} 1H and {len(h4_in_range)} 4H; need >= 65 1H and >= 210 4H)."
            ),
        }

    eval_indices = h1_in_range.index[h1_in_range["ts_sec"] >= start_ts].tolist()
    if not eval_indices:
        return {
            "ok": False,
            "error": (
                f"No genuine CoinDCX 1H candles found in range {start_date} to {end_date}. "
                f"Available genuine data spans "
                f"{pd.to_datetime(h1_in_range['ts_sec'].min(), unit='s', utc=True).strftime('%Y-%m-%d')} to "
                f"{pd.to_datetime(h1_in_range['ts_sec'].max(), unit='s', utc=True).strftime('%Y-%m-%d')}."
            ),
        }

    equity = float(initial_capital)
    peak_equity = equity
    trades = []
    equity_curve = []
    open_pos = None

    current_day = None
    day_start_equity = equity
    blocked_day = None
    daily_loss_breaches = 0

    for i in range(60, len(h1_in_range)):
        bar = h1_in_range.iloc[i]
        bar_ts = float(bar["ts_sec"])
        if bar_ts < start_ts:
            continue

        day_key = int(bar_ts // 86400)
        if day_key != current_day:
            current_day = day_key
            day_start_equity = _mtm_equity(
                equity, open_pos, bar["open"], bar_ts, mtype, fee_pct, slippage_pct, funding_rate_pct
            )

        # 1. Manage existing open position: SL (with gap-through) -> 1:2 TP -> +1.8R breakeven
        closed_on_bar = False
        if open_pos is not None:
            exited = False
            exit_price = None
            reason = None

            if open_pos["side"] == "LONG":
                if bar["low"] <= open_pos["stop"]:
                    exit_price = min(float(bar["open"]), float(open_pos["stop"]))
                    reason = "breakeven" if abs(open_pos["stop"] - open_pos["entry"]) < 1e-9 else "stop"
                    exited = True
                elif bar["high"] >= open_pos["tp"]:
                    exit_price = float(open_pos["tp"])
                    reason = "take_profit"
                    exited = True
                elif bar["high"] >= open_pos["entry"] + 1.8 * open_pos["r_dist"] and open_pos["stop"] < open_pos["entry"]:
                    open_pos["stop"] = open_pos["entry"]
            else:
                if bar["high"] >= open_pos["stop"]:
                    exit_price = max(float(bar["open"]), float(open_pos["stop"]))
                    reason = "breakeven" if abs(open_pos["stop"] - open_pos["entry"]) < 1e-9 else "stop"
                    exited = True
                elif bar["low"] <= open_pos["tp"]:
                    exit_price = float(open_pos["tp"])
                    reason = "take_profit"
                    exited = True
                elif bar["low"] <= open_pos["entry"] - 1.8 * open_pos["r_dist"] and open_pos["stop"] > open_pos["entry"]:
                    open_pos["stop"] = open_pos["entry"]

            if exited:
                closed_on_bar = True
                rec = _close_bt_position(
                    open_pos, exit_price, bar_ts, reason, pair, mtype, fee_pct, slippage_pct, funding_rate_pct
                )
                equity += rec["pnl"]
                trades.append(rec)
                open_pos = None

        # 2. Enforce 5% daily loss limit (realized + unrealized + costs) & emergency flatten
        mtm = _mtm_equity(equity, open_pos, bar["close"], bar_ts, mtype, fee_pct, slippage_pct, funding_rate_pct)
        if blocked_day != day_key and day_start_equity > 0:
            if (mtm - day_start_equity) <= -day_start_equity * (float(daily_loss_pct) / 100.0):
                daily_loss_breaches += 1
                blocked_day = day_key
                if open_pos is not None:
                    closed_on_bar = True
                    rec = _close_bt_position(
                        open_pos, float(bar["close"]), bar_ts, "daily_loss_limit",
                        pair, mtype, fee_pct, slippage_pct, funding_rate_pct,
                    )
                    equity += rec["pnl"]
                    trades.append(rec)
                    open_pos = None
                    mtm = equity

        # 3. Evaluate new entry only if flat, not exited on this bar, and daily limit not hit
        if not closed_on_bar and open_pos is None and blocked_day != day_key and equity > 0:
            h1_slice = h1_in_range.iloc[: i + 1]
            h4_slice = h4_in_range[h4_in_range["ts_sec"] + 10800.0 <= bar_ts]
            if len(h4_slice) >= 210:
                sig, a, why = strategy.evaluate(h4_slice, h1_slice, adx_min=adx_min, vol_mult=vol_mult)
                if sig == "SHORT" and mtype == "spot":
                    sig = "NO_TRADE"
                if sig in ("LONG", "SHORT") and a and a == a and a > 0:
                    entry = float(bar["close"])
                    stop, tp, r_dist = strategy.swing_stop_and_tp(h1_slice, sig, entry, a)
                    charge_rate = (float(fee_pct) + float(slippage_pct)) / 100.0
                    loss_per_unit = r_dist + (entry + max(0.0, stop)) * charge_rate
                    risk_amt = equity * eff_risk_pct / 100.0
                    qty = risk_amt / loss_per_unit if loss_per_unit > 0 else 0.0
                    lev = 1.0 if mtype == "spot" else float(leverage)
                    qty = min(qty, equity * lev / entry)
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

        mtm = _mtm_equity(equity, open_pos, bar["close"], bar_ts, mtype, fee_pct, slippage_pct, funding_rate_pct)
        if mtm > peak_equity:
            peak_equity = mtm
        dd = peak_equity - mtm
        dd_pct = (dd / peak_equity * 100.0) if peak_equity > 0 else 0.0
        equity_curve.append({"ts": bar_ts, "dt": bar["dt"], "equity": mtm, "drawdown": dd, "drawdown_pct": dd_pct})

    # Close any open position at final bar close
    if open_pos is not None:
        last_bar = h1_in_range.iloc[-1]
        bar_ts = float(last_bar["ts_sec"])
        rec = _close_bt_position(
            open_pos, float(last_bar["close"]), bar_ts, "end_of_backtest",
            pair, mtype, fee_pct, slippage_pct, funding_rate_pct,
        )
        equity += rec["pnl"]
        trades.append(rec)

    net_profit = equity - float(initial_capital)
    total_return_pct = (net_profit / float(initial_capital) * 100.0) if initial_capital > 0 else 0.0
    total_trades = len(trades)
    wins = [t for t in trades if t["pnl"] > 0]
    losses = [t for t in trades if t["pnl"] <= 0]
    win_rate = (len(wins) / total_trades * 100.0) if total_trades > 0 else None
    gross_profit = sum(t["pnl"] for t in wins)
    gross_loss = abs(sum(t["pnl"] for t in losses))
    profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else (float("inf") if gross_profit > 0 else None)
    expectancy = (net_profit / total_trades) if total_trades > 0 else None
    avg_win = (gross_profit / len(wins)) if wins else None
    avg_loss = (sum(t["pnl"] for t in losses) / len(losses)) if losses else None
    avg_rr = (avg_win / abs(avg_loss)) if (avg_win is not None and avg_loss is not None and avg_loss != 0) else None
    max_dd = max((pt["drawdown"] for pt in equity_curve), default=0.0)
    max_dd_pct = max((pt["drawdown_pct"] for pt in equity_curve), default=0.0)

    return {
        "ok": True,
        "pair": pair,
        "market_type": mtype,
        "initial_capital": float(initial_capital),
        "final_equity": equity,
        "gross_pnl": sum(t["gross_pnl"] for t in trades),
        "net_profit": net_profit,
        "total_fees": sum(t["fees"] for t in trades),
        "total_slippage": sum(t["slippage"] for t in trades),
        "total_funding": sum(t["funding"] for t in trades),
        "total_return_pct": total_return_pct,
        "max_drawdown": max_dd,
        "max_drawdown_pct": max_dd_pct,
        "win_rate": win_rate,
        "profit_factor": profit_factor,
        "expectancy": expectancy,
        "avg_win": avg_win,
        "avg_loss": avg_loss,
        "avg_rr": avg_rr,
        "total_trades": total_trades,
        "sl_exits": sum(1 for t in trades if t["reason"] == "stop"),
        "tp_exits": sum(1 for t in trades if t["reason"] == "take_profit"),
        "breakeven_exits": sum(1 for t in trades if t["reason"] == "breakeven"),
        "daily_loss_exits": sum(1 for t in trades if t["reason"] == "daily_loss_limit"),
        "daily_loss_breaches": daily_loss_breaches,
        "h1_count": len(h1_in_range),
        "h4_count": len(h4_in_range),
        "incomplete_candles_excluded": True,
        "equity_curve": pd.DataFrame(equity_curve),
        "trades": pd.DataFrame(trades),
        "data_start": pd.to_datetime(h1_in_range["ts_sec"].iloc[0], unit="s", utc=True),
        "data_end": pd.to_datetime(h1_in_range["ts_sec"].iloc[-1], unit="s", utc=True),
    }


def run_walk_forward(pair, market_type, h1_df, h4_df, windows, **backtest_kwargs):
    """Evaluate strategy across chronological windows [(label, start_date, end_date), ...]."""
    results = []
    for label, start_d, end_d in windows:
        res = run_backtest(
            pair=pair,
            market_type=market_type,
            start_date=start_d,
            end_date=end_d,
            h1_df=h1_df,
            h4_df=h4_df,
            **backtest_kwargs,
        )
        results.append({"window": label, "start_date": start_d, "end_date": end_d, **res})
    return results
