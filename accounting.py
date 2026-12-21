"""Paper execution, Spot & Futures account ledgers, P&L, and performance analytics."""
import time
import math
import pandas as pd
import db
import cost_model


def _require_fee_pct(s):
    val = s.get("fee_pct")
    if val in ("", None):
        raise cost_model.FeeDataUnavailableError(
            "Exact CoinDCX fee_pct is unavailable; configure verified account fee rates or provide execution-fill fees."
        )
    return float(val)


def _safe_float(val, default=0.0):
    try:
        if val is None or (isinstance(val, float) and math.isnan(val)):
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


def calc_fee(price, qty, fee_pct):
    return float(price) * float(qty) * float(fee_pct) / 100.0


def calc_slippage(price, qty, slippage_pct):
    return float(price) * float(qty) * float(slippage_pct) / 100.0


def calc_funding(entry, qty, opened_at, now_ts, funding_rate_pct, market_type):
    if str(market_type).lower() != "futures":
        return 0.0
    if not opened_at or not now_ts or now_ts <= opened_at:
        return 0.0
    periods = (float(now_ts) - float(opened_at)) / 28800.0
    notional = float(entry) * float(qty)
    return notional * (float(funding_rate_pct) / 100.0) * periods


def estimate_liquidation_price(entry, side, leverage, market_type, maint_margin_rate=0.005):
    if str(market_type).lower() != "futures":
        return None
    lev = max(1.0, _safe_float(leverage, 1.0))
    entry = _safe_float(entry, 0.0)
    if entry <= 0:
        return None
    if side == "LONG":
        liq = entry * (1.0 - (1.0 / lev) + maint_margin_rate)
        return max(0.0, liq)
    elif side == "SHORT":
        return entry * (1.0 + (1.0 / lev) - maint_margin_rate)
    return None


def open_paper_trade(s, pair, market_type, side, entry, stop, qty, signal_note, take_profit=None, conn=None):
    """Execute a paper-only entry and persist full accounting fields."""
    mtype = str(market_type).lower()
    if mtype == "spot" and side == "SHORT":
        raise ValueError("Spot account is long-only; SHORT orders are not permitted.")
    lev = 1.0 if mtype == "spot" else max(1.0, _safe_float(s.get("max_leverage", 1.0), 1.0))
    notional = float(entry) * float(qty)
    margin_used = notional / lev if mtype == "futures" else notional
    e_fee = calc_fee(entry, qty, _require_fee_pct(s))
    e_slip = calc_slippage(entry, qty, s.get("slippage_pct", 0.0))
    now_ts = time.time()

    params = (
        now_ts, pair, mtype, side, float(entry), float(stop), float(stop),
        float(take_profit) if take_profit is not None else None,
        float(qty), e_fee, e_fee, e_slip, lev, margin_used, signal_note, signal_note,
    )
    sql = """INSERT INTO trades(
                opened_at, market, market_type, side, entry, stop, initial_stop, take_profit,
                qty, fees, entry_fee, exit_fee, slippage, funding, leverage,
                margin_used, status, reason, signal_note
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,0.0,?,0.0,?,?,'OPEN',?,?)"""
    if conn is not None:
        cur = conn.execute(sql, params)
        trade_id = cur.lastrowid
    else:
        with db.conn() as c:
            cur = c.execute(sql, params)
            trade_id = cur.lastrowid
    db.log_event(
        "INFO",
        "execution",
        f"Opened PAPER {mtype.upper()} {side} #{trade_id} {pair} qty={qty:.6f} @ {entry:.4f} stop={stop:.4f}",
    )
    return trade_id


def close_paper_trade(s, trade, exit_price, reason):
    """Close a paper position using unified accounting (fees, slippage, funding)."""
    now_ts = time.time()
    d = 1 if trade["side"] == "LONG" else -1
    qty = float(trade["qty"])
    entry = float(trade["entry"])
    exit_p = float(exit_price)
    mtype = str(trade.get("market_type", "futures")).lower()

    e_fee = _safe_float(trade.get("entry_fee"))
    if e_fee == 0.0 and _safe_float(trade.get("fees")) > 0:
        e_fee = _safe_float(trade.get("fees"))
    x_fee = calc_fee(exit_p, qty, _require_fee_pct(s))
    total_fees = e_fee + x_fee

    e_slip = _safe_float(trade.get("slippage"))
    x_slip = calc_slippage(exit_p, qty, s.get("slippage_pct", 0.0))
    total_slippage = e_slip + x_slip

    funding = calc_funding(
        entry, qty, trade.get("opened_at"), now_ts, s.get("funding_rate_pct", 0.01), mtype
    )
    gross_pnl = (exit_p - entry) * qty * d
    net_pnl = gross_pnl - total_fees - total_slippage - funding
    signal_note = trade.get("signal_note") or trade.get("reason") or ""

    with db.conn() as c:
        cur = c.execute(
            """UPDATE trades
               SET closed_at=?, exit=?, pnl=?, fees=?, entry_fee=?, exit_fee=?,
                   slippage=?, funding=?, status='CLOSED', reason=?, signal_note=?
               WHERE id=? AND status='OPEN'""",
            (
                now_ts, exit_p, net_pnl, total_fees, e_fee, x_fee,
                total_slippage, funding, reason, signal_note, trade["id"],
            ),
        )
        if cur.rowcount == 0:
            db.log_event(
                "WARNING",
                "execution",
                f"Ignored duplicate close for PAPER #{trade['id']} {trade['market']} ({reason}).",
            )
            return None
    db.log_event(
        "INFO",
        "execution",
        f"Closed PAPER {mtype.upper()} #{trade['id']} {trade['market']} ({reason}) @ {exit_p:.4f} | Net P&L: {net_pnl:+.2f}",
    )
    return net_pnl


def enrich_open_position(trade, cur_price, s, now_ts=None):
    """Compute live unrealized P&L, fees, funding, risk, and liquidation for one open trade."""
    now_ts = now_ts or time.time()
    entry = float(trade["entry"])
    qty = float(trade["qty"])
    stop = float(trade["stop"])
    init_stop = _safe_float(trade.get("initial_stop"), stop)
    mtype = str(trade.get("market_type", "futures")).lower()
    lev = 1.0 if mtype == "spot" else max(1.0, _safe_float(trade.get("leverage"), s.get("max_leverage", 1.0)))
    margin = _safe_float(trade.get("margin_used"), (entry * qty) / lev)
    e_fee = _safe_float(trade.get("entry_fee"), _safe_float(trade.get("fees")))
    e_slip = _safe_float(trade.get("slippage"))
    funding = calc_funding(entry, qty, trade.get("opened_at"), now_ts, s.get("funding_rate_pct", 0.01), mtype)
    liq_price = estimate_liquidation_price(entry, trade["side"], lev, mtype)
    current_risk = abs(entry - stop) * qty
    d = 1 if trade["side"] == "LONG" else -1

    if cur_price is None:
        return {
            **trade,
            "initial_stop": init_stop,
            "current_price": None,
            "position_value": None,
            "unrealized_gross": None,
            "est_exit_fee": None,
            "est_exit_slip": None,
            "unrealized_net": None,
            "margin_used": margin,
            "leverage": lev,
            "funding_accrued": funding,
            "current_risk": current_risk,
            "liquidation_price": liq_price,
        }

    pos_val = float(cur_price) * qty
    gross_unrl = (float(cur_price) - entry) * qty * d
    raw_fee = s.get("fee_pct")
    if raw_fee in ("", None):
        return {
            **trade,
            "initial_stop": init_stop,
            "current_price": float(cur_price),
            "position_value": pos_val,
            "unrealized_gross": gross_unrl,
            "est_exit_fee": None,
            "est_exit_slip": None,
            "unrealized_net": None,
            "margin_used": margin,
            "leverage": lev,
            "funding_accrued": funding,
            "current_risk": current_risk,
            "liquidation_price": liq_price,
        }
    est_exit_fee = calc_fee(cur_price, qty, float(raw_fee))
    est_exit_slip = calc_slippage(cur_price, qty, s.get("slippage_pct", 0.0))
    net_unrl = gross_unrl - e_fee - e_slip - est_exit_fee - est_exit_slip - funding

    return {
        **trade,
        "initial_stop": init_stop,
        "current_price": float(cur_price),
        "position_value": pos_val,
        "unrealized_gross": gross_unrl,
        "est_exit_fee": est_exit_fee,
        "est_exit_slip": est_exit_slip,
        "unrealized_net": net_unrl,
        "margin_used": margin,
        "leverage": lev,
        "funding_accrued": funding,
        "current_risk": current_risk,
        "liquidation_price": liq_price,
    }


def compute_spot_account(s, trades, current_prices, now_ts=None):
    spot_trades = [t for t in trades if str(t.get("market_type", "")).lower() == "spot"]
    closed = [t for t in spot_trades if t["status"] == "CLOSED"]
    opened = [t for t in spot_trades if t["status"] == "OPEN"]

    starting_cap = _safe_float(s.get("spot_capital"), 5000.0)
    realized_pnl = sum(_safe_float(t.get("pnl")) for t in closed)
    closed_fees = sum(_safe_float(t.get("fees")) for t in closed)
    open_entry_fees = sum(_safe_float(t.get("entry_fee"), _safe_float(t.get("fees"))) for t in opened)
    open_entry_slip = sum(_safe_float(t.get("slippage")) for t in opened)

    invested = sum(float(t["entry"]) * float(t["qty"]) for t in opened)
    available_cash = starting_cap + realized_pnl - invested - open_entry_fees - open_entry_slip

    enriched = [enrich_open_position(t, current_prices.get(t["market"]), s, now_ts) for t in opened]
    prices_ok = all(p["unrealized_net"] is not None for p in enriched)

    unrealized_net = sum(p["unrealized_net"] for p in enriched) if prices_ok else None
    unrealized_gross = sum(p["unrealized_gross"] for p in enriched) if prices_ok else None
    equity = (starting_cap + realized_pnl + unrealized_net) if prices_ok else None

    asset_balances = {}
    for p in enriched:
        sym = p["market"]
        asset_balances.setdefault(sym, {"qty": 0.0, "cost_basis": 0.0, "market_value": 0.0 if prices_ok else None})
        asset_balances[sym]["qty"] += float(p["qty"])
        asset_balances[sym]["cost_basis"] += float(p["entry"]) * float(p["qty"])
        if prices_ok and p["position_value"] is not None:
            asset_balances[sym]["market_value"] += p["position_value"]

    return {
        "starting_capital": starting_cap,
        "available_cash": available_cash,
        "invested_amount": invested,
        "realized_pnl": realized_pnl,
        "unrealized_pnl": unrealized_net,
        "unrealized_gross": unrealized_gross,
        "fees": closed_fees + open_entry_fees,
        "open_positions": enriched,
        "asset_balances": asset_balances,
        "equity": equity,
    }


def compute_futures_account(s, trades, current_prices, now_ts=None):
    fut_trades = [t for t in trades if str(t.get("market_type", "")).lower() == "futures"]
    closed = [t for t in fut_trades if t["status"] == "CLOSED"]
    opened = [t for t in fut_trades if t["status"] == "OPEN"]

    starting_cap = _safe_float(s.get("futures_capital"), 5000.0)
    realized_pnl = sum(_safe_float(t.get("pnl")) for t in closed)
    closed_fees = sum(_safe_float(t.get("fees")) for t in closed)
    closed_funding = sum(_safe_float(t.get("funding")) for t in closed)

    enriched = [enrich_open_position(t, current_prices.get(t["market"]), s, now_ts) for t in opened]
    prices_ok = all(p["unrealized_net"] is not None for p in enriched)

    used_margin = sum(p["margin_used"] for p in enriched)
    open_entry_fees = sum(_safe_float(t.get("entry_fee"), _safe_float(t.get("fees"))) for t in opened)
    open_entry_slip = sum(_safe_float(t.get("slippage")) for t in opened)
    accrued_funding = sum(p["funding_accrued"] for p in enriched)

    wallet_balance = starting_cap + realized_pnl
    available_margin = wallet_balance - used_margin - open_entry_fees - open_entry_slip - accrued_funding

    unrealized_net = sum(p["unrealized_net"] for p in enriched) if prices_ok else None
    unrealized_gross = sum(p["unrealized_gross"] for p in enriched) if prices_ok else None
    equity = (wallet_balance + unrealized_net) if prices_ok else None
    margin_util = (used_margin / equity * 100.0) if (equity is not None and equity > 0) else None
    avg_lev = (sum(p["leverage"] for p in enriched) / len(enriched)) if enriched else _safe_float(s.get("max_leverage"), 1.0)

    return {
        "starting_capital": starting_cap,
        "wallet_balance": wallet_balance,
        "available_margin": available_margin,
        "used_margin": used_margin,
        "realized_pnl": realized_pnl,
        "unrealized_pnl": unrealized_net,
        "unrealized_gross": unrealized_gross,
        "fees": closed_fees + open_entry_fees,
        "funding_costs": closed_funding + accrued_funding,
        "leverage": avg_lev,
        "margin_utilization_pct": margin_util,
        "open_positions": enriched,
        "equity": equity,
    }


def compute_max_drawdown(closed_trades, starting_capital):
    if not closed_trades:
        return None, None
    ordered = sorted(closed_trades, key=lambda t: _safe_float(t.get("closed_at")))
    eq = float(starting_capital)
    peak = eq
    max_dd = 0.0
    max_dd_pct = 0.0
    for t in ordered:
        eq += _safe_float(t.get("pnl"))
        if eq > peak:
            peak = eq
        dd = peak - eq
        if dd > max_dd:
            max_dd = dd
            max_dd_pct = (dd / peak * 100.0) if peak > 0 else 0.0
    return max_dd, max_dd_pct


def compute_analytics(s, trades, current_prices, now_ts=None):
    now_ts = now_ts or time.time()
    spot = compute_spot_account(s, trades, current_prices, now_ts)
    fut = compute_futures_account(s, trades, current_prices, now_ts)

    total_capital = spot["starting_capital"] + fut["starting_capital"]
    realized_pnl = spot["realized_pnl"] + fut["realized_pnl"]

    if spot["unrealized_pnl"] is not None and fut["unrealized_pnl"] is not None:
        unrealized_pnl = spot["unrealized_pnl"] + fut["unrealized_pnl"]
        equity = spot["equity"] + fut["equity"]
    else:
        unrealized_pnl = None
        equity = None

    available_balance = spot["available_cash"] + fut["available_margin"]

    closed = [t for t in trades if t["status"] == "CLOSED"]
    opened = [t for t in trades if t["status"] == "OPEN"]
    day_start = now_ts - (now_ts % 86400)
    today_realized = sum(_safe_float(t.get("pnl")) for t in closed if _safe_float(t.get("closed_at")) >= day_start)
    today_pnl = (today_realized + unrealized_pnl) if unrealized_pnl is not None else None

    total_trades = len(closed)
    wins = [t for t in closed if _safe_float(t.get("pnl")) > 0]
    losses = [t for t in closed if _safe_float(t.get("pnl")) <= 0]
    win_count = len(wins)
    loss_count = len(losses)
    win_rate = (win_count / total_trades * 100.0) if total_trades > 0 else None

    gross_profit = sum(_safe_float(t.get("pnl")) for t in wins)
    gross_loss = abs(sum(_safe_float(t.get("pnl")) for t in losses))
    profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else (float("inf") if gross_profit > 0 else None)

    max_dd, max_dd_pct = compute_max_drawdown(closed, total_capital)

    avg_win = (gross_profit / win_count) if win_count > 0 else None
    avg_loss = (sum(_safe_float(t.get("pnl")) for t in losses) / loss_count) if loss_count > 0 else None
    largest_win = max((_safe_float(t.get("pnl")) for t in wins), default=None)
    largest_loss = min((_safe_float(t.get("pnl")) for t in losses), default=None)

    avg_rr = (avg_win / abs(avg_loss)) if (avg_win is not None and avg_loss is not None and avg_loss != 0) else None
    expectancy = (realized_pnl / total_trades) if total_trades > 0 else None

    durations = [
        (_safe_float(t.get("closed_at")) - _safe_float(t.get("opened_at")))
        for t in closed
        if t.get("closed_at") and t.get("opened_at")
    ]
    avg_duration_hrs = (sum(durations) / len(durations) / 3600.0) if durations else None

    max_consec_wins = 0
    max_consec_losses = 0
    cur_w = 0
    cur_l = 0
    for t in sorted(closed, key=lambda x: _safe_float(x.get("closed_at"))):
        if _safe_float(t.get("pnl")) > 0:
            cur_w += 1
            cur_l = 0
            max_consec_wins = max(max_consec_wins, cur_w)
        else:
            cur_l += 1
            cur_w = 0
            max_consec_losses = max(max_consec_losses, cur_l)

    all_open = spot["open_positions"] + fut["open_positions"]
    current_risk_exposure = sum(p["current_risk"] for p in all_open)

    return {
        "total_capital": total_capital,
        "equity": equity,
        "available_balance": available_balance,
        "realized_pnl": realized_pnl,
        "unrealized_pnl": unrealized_pnl,
        "today_pnl": today_pnl,
        "today_realized": today_realized,
        "total_trades": total_trades,
        "winning_trades": win_count,
        "losing_trades": loss_count,
        "win_rate": win_rate,
        "profit_factor": profit_factor,
        "max_drawdown": max_dd,
        "max_drawdown_pct": max_dd_pct,
        "open_positions_count": len(opened),
        "current_risk_exposure": current_risk_exposure,
        "avg_win": avg_win,
        "avg_loss": avg_loss,
        "largest_win": largest_win,
        "largest_loss": largest_loss,
        "avg_rr": avg_rr,
        "expectancy": expectancy,
        "avg_duration_hrs": avg_duration_hrs,
        "max_consec_wins": max_consec_wins if total_trades > 0 else None,
        "max_consec_losses": max_consec_losses if total_trades > 0 else None,
        "spot": spot,
        "futures": fut,
        "open_positions": all_open,
    }


def compute_performance_score(trades, analytics):
    """Compute transparent 0-100 Trading Performance Score from actual DB records.
    Components:
      - Consistency: 100 - (max_drawdown_pct * 5), clamped [0, 100] (0 if no closed trades)
      - Risk/Reward: min(100, (avg_rr / 3.0) * 100) (0 if unavailable)
      - Win Rate: actual win_rate % (0 if no closed trades)
      - Stop-Loss Usage: % of all trades with valid stop > 0 (0 if no trades)
    """
    closed = [t for t in trades if t.get("status") == "CLOSED"]
    total_all = len(trades)
    total_closed = len(closed)

    if total_all > 0:
        with_sl = sum(1 for t in trades if _safe_float(t.get("stop"), 0.0) > 0.0)
        sl_usage = (with_sl / total_all) * 100.0
    else:
        sl_usage = 0.0

    if total_closed == 0:
        return {
            "has_trades": False,
            "overall": 0.0,
            "consistency": 0.0,
            "risk_reward": 0.0,
            "win_rate": 0.0,
            "stop_loss_usage": round(sl_usage, 2),
        }

    win_rate = float(analytics.get("win_rate") or 0.0)
    avg_rr = analytics.get("avg_rr")
    if avg_rr is not None:
        rr_score = min(100.0, max(0.0, (float(avg_rr) / 3.0) * 100.0))
    else:
        rr_score = 100.0 if (analytics.get("winning_trades", 0) > 0 and analytics.get("losing_trades", 0) == 0) else 0.0

    dd_pct = analytics.get("max_drawdown_pct")
    consistency = max(0.0, min(100.0, 100.0 - float(dd_pct or 0.0) * 5.0))

    overall = (consistency + rr_score + win_rate + sl_usage) / 4.0
    return {
        "has_trades": True,
        "overall": round(overall, 1),
        "consistency": round(consistency, 1),
        "risk_reward": round(rr_score, 1),
        "win_rate": round(win_rate, 1),
        "stop_loss_usage": round(sl_usage, 1),
    }


def build_balance_equity_history(starting_capital, trades, snapshots, current_balance, current_equity, now_ts=None):
    """Construct genuine historical Balance (realized) and Equity (compounded/MTM) series."""
    now_ts = now_ts or time.time()
    closed = sorted(
        [t for t in trades if t.get("status") == "CLOSED" and t.get("closed_at") is not None],
        key=lambda t: float(t["closed_at"]),
    )
    first_ts = None
    all_ts = [float(t["opened_at"]) for t in trades if t.get("opened_at") is not None]
    if all_ts:
        first_ts = min(all_ts)
    elif snapshots:
        first_ts = min(
            pd.to_datetime(r["ist_date"]).tz_localize("Asia/Kolkata").timestamp()
            for r in snapshots
        )
    else:
        first_ts = now_ts

    bal = float(starting_capital)
    bal_rows = [{"dt": pd.to_datetime(first_ts, unit="s", utc=True), "balance": bal, "label": "Start"}]
    max_bal = bal
    for t in closed:
        bal += _safe_float(t.get("pnl"))
        max_bal = max(max_bal, bal)
        bal_rows.append({
            "dt": pd.to_datetime(float(t["closed_at"]), unit="s", utc=True),
            "balance": bal,
            "label": f"Trade #{t.get('id')} ({t.get('side', '')})",
        })
    bal_rows.append({"dt": pd.to_datetime(now_ts, unit="s", utc=True), "balance": float(current_balance), "label": "Current Balance"})
    max_bal = max(max_bal, float(current_balance))

    eq_rows = []
    max_eq = float(starting_capital)
    for r in sorted(snapshots or [], key=lambda x: x["ist_date"]):
        dt_val = pd.to_datetime(r["ist_date"]).tz_localize("Asia/Kolkata").tz_convert("UTC")
        ce = _safe_float(r.get("closing_equity"), float(starting_capital))
        max_eq = max(max_eq, ce)
        eq_rows.append({"dt": dt_val, "equity": ce, "label": f"IST {r['ist_date']}"})

    cur_eq = float(current_equity) if current_equity is not None else float(current_balance)
    max_eq = max(max_eq, max_bal, cur_eq)
    if not eq_rows:
        eq_rows.append({"dt": pd.to_datetime(first_ts, unit="s", utc=True), "equity": float(starting_capital), "label": "Start"})
    eq_rows.append({"dt": pd.to_datetime(now_ts, unit="s", utc=True), "equity": cur_eq, "label": "Current Equity"})

    return pd.DataFrame(bal_rows), pd.DataFrame(eq_rows), max_bal, max_eq
