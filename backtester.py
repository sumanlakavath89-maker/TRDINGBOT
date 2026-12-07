"""Backtesting engine using the exact same strategy and accounting rules as paper trading.
Never uses synthetic historical data; prevents look-ahead bias strictly.
"""
import pandas as pd
import market_data
import strategy
import accounting


def _to_sec(ts):
    ts = float(ts)
    return ts / 1000.0 if ts > 1e12 else ts


def run_backtest(
    pair,
    market_type,
    start_date,
    end_date,
    initial_capital=10000.0,
    risk_pct=0.5,
    leverage=3.0,
    fee_pct=0.05,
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

    # Exclude currently forming candle if it is the latest overall candle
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

    # Find first index in [start_ts, end_ts] that also has enough lookback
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

    for i in range(60, len(h1_in_range)):
        bar = h1_in_range.iloc[i]
        bar_ts = float(bar["ts_sec"])
        if bar_ts < start_ts:
            continue

        # 1. Manage existing open position on bar i (using only closed prior ATR)
        closed_on_bar = False
        if open_pos is not None:
            atr_closed = strategy.atr(h1_in_range.iloc[:i]).iloc[-1]
            exited = False
            if open_pos["side"] == "LONG":
                if bar["low"] <= open_pos["stop"]:
                    exit_price = min(float(bar["open"]), float(open_pos["stop"]))
                    exited = True
                    reason = "stop"
                else:
                    new_stop = bar["high"] - atr_closed * atr_trail_mult
                    if new_stop > open_pos["stop"]:
                        open_pos["stop"] = new_stop
            else:
                if bar["high"] >= open_pos["stop"]:
                    exit_price = max(float(bar["open"]), float(open_pos["stop"]))
                    exited = True
                    reason = "stop"
                else:
                    new_stop = bar["low"] + atr_closed * atr_trail_mult
                    if new_stop < open_pos["stop"]:
                        open_pos["stop"] = new_stop

            if exited:
                closed_on_bar = True
                d = 1 if open_pos["side"] == "LONG" else -1
                qty = open_pos["qty"]
                entry = open_pos["entry"]
                e_fee = open_pos["entry_fee"]
                x_fee = accounting.calc_fee(exit_price, qty, fee_pct)
                e_slip = open_pos["entry_slip"]
                x_slip = accounting.calc_slippage(exit_price, qty, slippage_pct)
                funding = accounting.calc_funding(
                    entry, qty, open_pos["opened_at"], bar_ts, funding_rate_pct, mtype
                )
                gross = (exit_price - entry) * qty * d
                net_pnl = gross - (e_fee + x_fee) - (e_slip + x_slip) - funding
                equity += net_pnl
                trades.append({
                    "opened_at": open_pos["opened_at"],
                    "closed_at": bar_ts,
                    "market": pair,
                    "market_type": mtype,
                    "side": open_pos["side"],
                    "entry": entry,
                    "exit": exit_price,
                    "qty": qty,
                    "gross_pnl": gross,
                    "fees": e_fee + x_fee,
                    "slippage": e_slip + x_slip,
                    "funding": funding,
                    "pnl": net_pnl,
                    "reason": reason,
                    "signal_note": open_pos["signal_note"],
                })
                open_pos = None

        # 2. Evaluate new entry only if flat and did not just exit on this bar
        if not closed_on_bar and open_pos is None and equity > 0:
            h1_slice = h1_in_range.iloc[: i + 1]
            h4_slice = h4_in_range[h4_in_range["ts_sec"] + 10800.0 <= bar_ts]
            if len(h4_slice) >= 210:
                sig, a, why = strategy.evaluate(h4_slice, h1_slice, adx_min=adx_min, vol_mult=vol_mult)
                if sig == "SHORT" and mtype == "spot":
                    sig = "NO_TRADE"
                if sig in ("LONG", "SHORT") and a and a == a and a > 0:
                    entry = float(bar["close"])
                    stop_dist = float(a) * float(atr_stop_mult)
                    risk_amt = equity * float(risk_pct) / 100.0
                    qty = risk_amt / stop_dist
                    lev = 1.0 if mtype == "spot" else float(leverage)
                    qty = min(qty, equity * lev / entry)
                    if qty > 0:
                        stop = entry - stop_dist if sig == "LONG" else entry + stop_dist
                        open_pos = {
                            "opened_at": bar_ts,
                            "side": sig,
                            "entry": entry,
                            "stop": stop,
                            "qty": qty,
                            "entry_fee": accounting.calc_fee(entry, qty, fee_pct),
                            "entry_slip": accounting.calc_slippage(entry, qty, slippage_pct),
                            "signal_note": why,
                        }

        # Mark-to-market equity for curve
        mtm = equity
        if open_pos is not None:
            d = 1 if open_pos["side"] == "LONG" else -1
            mtm += (float(bar["close"]) - open_pos["entry"]) * open_pos["qty"] * d - open_pos["entry_fee"] - open_pos["entry_slip"]
        if mtm > peak_equity:
            peak_equity = mtm
        dd = peak_equity - mtm
        dd_pct = (dd / peak_equity * 100.0) if peak_equity > 0 else 0.0
        equity_curve.append({"ts": bar_ts, "dt": bar["dt"], "equity": mtm, "drawdown": dd, "drawdown_pct": dd_pct})

    # Close any open position at final bar close for backtest summary
    if open_pos is not None:
        last_bar = h1_in_range.iloc[-1]
        bar_ts = float(last_bar["ts_sec"])
        exit_price = float(last_bar["close"])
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
        equity += net_pnl
        trades.append({
            "opened_at": open_pos["opened_at"],
            "closed_at": bar_ts,
            "market": pair,
            "market_type": mtype,
            "side": open_pos["side"],
            "entry": entry,
            "exit": exit_price,
            "qty": qty,
            "gross_pnl": gross,
            "fees": e_fee + x_fee,
            "slippage": e_slip + x_slip,
            "funding": funding,
            "pnl": net_pnl,
            "reason": "end_of_backtest",
            "signal_note": open_pos["signal_note"],
        })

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
        "net_profit": net_profit,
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
        "h1_count": len(h1_in_range),
        "h4_count": len(h4_in_range),
        "incomplete_candles_excluded": True,
        "equity_curve": pd.DataFrame(equity_curve),
        "trades": pd.DataFrame(trades),
        "data_start": pd.to_datetime(h1_in_range["ts_sec"].iloc[0], unit="s", utc=True),
        "data_end": pd.to_datetime(h1_in_range["ts_sec"].iloc[-1], unit="s", utc=True),
    }


def run_walk_forward(
    pair,
    market_type,
    h1_df,
    h4_df,
    windows,
    **backtest_kwargs,
):
    """Evaluate fixed strategy parameters across chronological windows [(label, start_date, end_date), ...]
    with zero future-data leakage (each window slices history up to its end_date only).
    """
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
