"""Risk layer: every entry must pass through here."""
import time
import db
import accounting
import compounding


def _total_capital(s):
    spot_cap = float(s.get("spot_capital", 0.0))
    fut_cap = float(s.get("futures_capital", 0.0))
    if spot_cap + fut_cap > 0:
        return spot_cap + fut_cap
    return float(s.get("capital", 10000.0))


def _account_capital(s, market_type, now_ts=None):
    base = (
        float(s.get("spot_capital", _total_capital(s)))
        if str(market_type).lower() == "spot"
        else float(s.get("futures_capital", _total_capital(s)))
    )
    try:
        comp = compounding.sync_daily_compounding(s, now_ts=now_ts)
        return float(comp["current_compounded_capital"])
    except Exception:
        return base


def position_size(s, entry, atr, stop_price=None):
    """Size position so max loss at stop (including entry/exit fees & slippage) never exceeds 0.5% of account capital."""
    if entry <= 0:
        return 0.0, 0.0
    mtype = str(s.get("market_type", "futures")).lower()
    acct_cap = _account_capital(s, mtype)
    eff_risk_pct = min(float(s.get("risk_pct", 0.5)), 0.5)
    risk_amt = acct_cap * eff_risk_pct / 100.0

    if stop_price is not None:
        s_px = float(stop_price)
        stop_dist = abs(float(entry) - s_px)
    else:
        if not atr or atr != atr or atr <= 0:
            return 0.0, 0.0
        stop_dist = float(atr) * float(s["atr_stop_mult"])
        s_px = float(entry) - stop_dist

    if stop_dist <= 0:
        return 0.0, 0.0

    raw_fee = s.get("fee_pct")
    if raw_fee in ("", None):
        raise ValueError("Exact CoinDCX fee_pct is unavailable; cannot size trade without verified fee rate.")
    charge_rate = (float(raw_fee) + float(s.get("slippage_pct", 0.05))) / 100.0
    loss_per_unit = stop_dist + (float(entry) + max(0.0, s_px)) * charge_rate
    qty = risk_amt / loss_per_unit if loss_per_unit > 0 else 0.0
    lev = 1.0 if mtype == "spot" else float(s["max_leverage"])
    qty = min(qty, acct_cap * lev / float(entry))
    return qty, stop_dist


def fee(s, price, qty):
    return float(price) * float(qty) * float(s["fee_pct"]) / 100.0


def daily_pnl_breakdown(s, trades=None, current_prices=None, now_ts=None):
    now_ts = now_ts or time.time()
    if trades is None:
        trades = db.get_trades()
    comp = compounding.sync_daily_compounding(s, trades=trades, current_prices=current_prices, now_ts=now_ts)
    realized_daily = float(comp["today_realized_pnl"])
    unrealized_available = bool(comp["unrealized_included"])
    unrealized_daily = comp["today_unrealized_pnl"]

    starting_daily_cap = float(comp["today_starting_capital"])
    daily_limit_amt = starting_daily_cap * float(s.get("daily_loss_pct", 5.0)) / 100.0
    total_daily = (realized_daily + unrealized_daily) if unrealized_available else realized_daily
    remaining_allowance = daily_limit_amt + total_daily
    breached = total_daily <= -daily_limit_amt

    return {
        "ist_date": comp["ist_date"],
        "starting_daily_capital": starting_daily_cap,
        "current_compounded_capital": float(comp["current_compounded_capital"]),
        "daily_loss_limit": daily_limit_amt,
        "realized_daily_pnl": realized_daily,
        "unrealized_daily_pnl": unrealized_daily,
        "total_daily_pnl": total_daily,
        "remaining_allowance": remaining_allowance,
        "breached": breached,
        "unrealized_included": unrealized_available,
    }


def daily_limit_hit(s, current_prices=None):
    return daily_pnl_breakdown(s, current_prices=current_prices)["breached"]


def portfolio_risk_summary(s, trades, current_prices=None, market_stale=False, now_ts=None):
    now_ts = now_ts or time.time()
    prices = current_prices or {}
    daily = daily_pnl_breakdown(s, trades=trades, current_prices=current_prices, now_ts=now_ts)
    analytics = accounting.compute_analytics(s, trades, prices, now_ts=now_ts)

    opened = analytics["open_positions"]
    total_cap = analytics["total_capital"]
    open_risk = sum(p["current_risk"] for p in opened)
    notional_exposure = sum(
        (p["position_value"] if p["position_value"] is not None else float(p["entry"]) * float(p["qty"]))
        for p in opened
    )
    exposure_pct = (notional_exposure / total_cap * 100.0) if total_cap > 0 else 0.0

    used_margin = analytics["futures"]["used_margin"]
    avail_margin = analytics["futures"]["available_margin"]
    margin_util = analytics["futures"]["margin_utilization_pct"]

    max_exp_pct = float(s.get("max_exposure_pct", 100.0))
    max_open_pos = int(float(s.get("max_open_positions", 3)))

    # Maximum total account loss relative to initial starting-equity baseline
    orig_baseline = compounding.get_original_configured_capital(s)
    max_total_loss_pct = float(s.get("max_total_loss_pct", 10.0))
    min_equity_floor = orig_baseline * (1.0 - max_total_loss_pct / 100.0)
    cur_comp_eq = float(daily.get("current_compounded_capital") or orig_baseline)
    total_loss_breached = orig_baseline > 0 and cur_comp_eq <= min_equity_floor

    warnings = []
    if total_loss_breached:
        warnings.append(f"Max total account loss limit ({max_total_loss_pct:.1f}%) breached: new entries are blocked.")
    if daily["breached"]:
        warnings.append("Daily loss limit breached: new entries are blocked.")
    elif daily["daily_loss_limit"] > 0 and daily["remaining_allowance"] < daily["daily_loss_limit"] * 0.25:
        warnings.append("Approaching daily loss limit (<25% allowance remaining).")
    if margin_util is not None and margin_util >= 80.0:
        warnings.append(f"High futures margin utilization ({margin_util:.1f}%).")
    if exposure_pct >= max_exp_pct * 0.85:
        warnings.append(f"Approaching max account exposure ({exposure_pct:.1f}% / {max_exp_pct:.1f}%).")
    if len(opened) >= max_open_pos:
        warnings.append(f"Max open positions reached ({len(opened)} / {max_open_pos}).")
    if market_stale:
        warnings.append("Market data is stale or unavailable: new entries are blocked.")

    trading_status = "BLOCKED" if (total_loss_breached or daily["breached"] or market_stale or len(opened) >= max_open_pos) else (
        "ACTIVE" if s.get("running") else "STOPPED"
    )

    return {
        **daily,
        "baseline_capital": orig_baseline,
        "max_total_loss_pct": max_total_loss_pct,
        "min_equity_floor": min_equity_floor,
        "total_loss_breached": total_loss_breached,
        "risk_pct_per_trade": float(s.get("risk_pct", 0.5)),
        "current_open_risk": open_risk,
        "account_exposure": notional_exposure,
        "exposure_pct": exposure_pct,
        "max_exposure_pct": max_exp_pct,
        "used_margin": used_margin,
        "available_margin": avail_margin,
        "margin_utilization_pct": margin_util,
        "max_drawdown": analytics["max_drawdown"],
        "max_drawdown_pct": analytics["max_drawdown_pct"],
        "open_positions_count": len(opened),
        "max_open_positions": max_open_pos,
        "trading_status": trading_status,
        "warnings": warnings,
    }


def can_open_new_trade(s, trades, market_type, required_margin, market_stale=False, current_prices=None, now_ts=None):
    reasons = []
    summary = portfolio_risk_summary(s, trades, current_prices=current_prices, market_stale=market_stale, now_ts=now_ts)
    if summary.get("total_loss_breached"):
        reasons.append("Max total account loss limit breached")
    if summary["breached"]:
        reasons.append("Daily loss limit breached")
    if market_stale:
        reasons.append("Market data is stale or invalid")
    if summary["open_positions_count"] >= summary["max_open_positions"]:
        reasons.append("Max open positions reached")
    total_cap = _total_capital(s)
    new_exposure_pct = ((summary["account_exposure"] + required_margin) / total_cap * 100.0) if total_cap > 0 else 999.0
    if new_exposure_pct > summary["max_exposure_pct"]:
        reasons.append("Max account exposure exceeded")

    analytics = accounting.compute_analytics(s, trades, current_prices or {}, now_ts=now_ts)
    if str(market_type).lower() == "spot":
        if required_margin > analytics["spot"]["available_cash"]:
            reasons.append("Insufficient Spot available cash")
    else:
        if required_margin > analytics["futures"]["available_margin"]:
            reasons.append("Insufficient Futures available margin")

    return len(reasons) == 0, reasons
