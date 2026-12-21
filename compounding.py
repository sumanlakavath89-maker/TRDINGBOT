"""Daily IST Capital Compounding, 00:00 IST Rollover, and Restart-Safe Persistence.
Maintains PAPER_ONLY = True and LIVE_EXECUTION_ENABLED = False.
"""
from datetime import datetime, timedelta, timezone
import threading
import time

import db
import accounting

_COMPOUNDING_LOCK = threading.Lock()

PAPER_ONLY = True
LIVE_EXECUTION_ENABLED = False

IST = timezone(timedelta(hours=5, minutes=30))
IST_TRADING_START = (6, 30)   # 06:30 IST
IST_TRADING_END = (23, 30)    # 23:30 IST

STATE_ACTIVE_DATE = "compounding_active_ist_date"
STATE_DAY_START_CAP = "compounding_day_start_capital"
STATE_LAST_RESET_TS = "compounding_last_reset_ts"


def ist_day_str(ts: float | None = None) -> str:
    ts = time.time() if ts is None else float(ts)
    return datetime.fromtimestamp(ts, tz=IST).strftime("%Y-%m-%d")


def ist_day_bounds(day_str: str) -> tuple[float, float]:
    dt = datetime.strptime(day_str, "%Y-%m-%d").replace(tzinfo=IST)
    start_ts = dt.timestamp()
    return start_ts, start_ts + 86400.0


def is_within_ist_trading_window(ts: float | None = None) -> bool:
    """Return True if timestamp falls within 06:30–23:30 IST."""
    ts = time.time() if ts is None else float(ts)
    dt = datetime.fromtimestamp(ts, tz=IST)
    hm = (dt.hour, dt.minute)
    return IST_TRADING_START <= hm < IST_TRADING_END


def get_original_configured_capital(s: dict) -> float:
    mtype = str(s.get("market_type", "futures")).lower()
    spot_cap = float(s.get("spot_capital", 0.0) or 0.0)
    fut_cap = float(s.get("futures_capital", 0.0) or 0.0)
    if mtype == "futures" and fut_cap > 0:
        return fut_cap
    if mtype == "spot" and spot_cap > 0:
        return spot_cap
    if spot_cap + fut_cap > 0:
        return spot_cap + fut_cap
    return float(s.get("capital", 10000.0) or 10000.0)


def _day_realized_metrics(closed_trades: list[dict], start_ts: float, end_ts: float) -> tuple[float, float, float, float]:
    """Sum realized net P&L (already net of fees, slippage, funding) and cost components once per trade."""
    day_trades = [
        t for t in closed_trades
        if start_ts <= float(t.get("closed_at") or 0.0) < end_ts
    ]
    realized = sum(float(t.get("pnl") or 0.0) for t in day_trades)
    fees = sum(float(t.get("fees") or 0.0) for t in day_trades)
    slippage = sum(float(t.get("slippage") or 0.0) for t in day_trades)
    funding = sum(float(t.get("funding") or 0.0) for t in day_trades)
    return realized, fees, slippage, funding


def _open_unrealized_pnl(s: dict, trades: list[dict], current_prices: dict | None, now_ts: float) -> tuple[float, bool]:
    opened = [t for t in trades if t.get("status") == "OPEN"]
    if not opened:
        return 0.0, True
    if current_prices is None:
        return 0.0, False
    total = 0.0
    for t in opened:
        px = current_prices.get(t.get("market"))
        if px is None:
            return 0.0, False
        enriched = accounting.enrich_open_position(t, px, s, now_ts)
        total += float(enriched["unrealized_net"])
    return total, True


def sync_daily_compounding(
    s: dict,
    trades: list[dict] | None = None,
    current_prices: dict | None = None,
    now_ts: float | None = None,
) -> dict:
    """Idempotently synchronize IST daily capital snapshots and perform 00:00 IST rollover once per day."""
    with _COMPOUNDING_LOCK:
        return _sync_daily_compounding_locked(s, trades=trades, current_prices=current_prices, now_ts=now_ts)


def _sync_daily_compounding_locked(
    s: dict,
    trades: list[dict] | None = None,
    current_prices: dict | None = None,
    now_ts: float | None = None,
) -> dict:
    now_ts = time.time() if now_ts is None else float(now_ts)
    today_ist = ist_day_str(now_ts)
    today_start, today_end = ist_day_bounds(today_ist)
    orig_cap = get_original_configured_capital(s)

    if trades is None:
        trades = db.get_trades()
    closed_trades = [t for t in trades if t.get("status") == "CLOSED"]

    snapshots = sorted(db.get_daily_snapshots(limit=365, raise_on_error=True), key=lambda r: r["ist_date"])

    if not snapshots:
        prior_realized = sum(
            float(t.get("pnl") or 0.0)
            for t in closed_trades
            if float(t.get("closed_at") or 0.0) < today_start
        )
        today_start_cap = max(0.0, orig_cap + prior_realized)
        db.set_state(STATE_ACTIVE_DATE, today_ist)
        db.set_state(STATE_DAY_START_CAP, f"{today_start_cap:.8f}")
        db.set_state(STATE_LAST_RESET_TS, str(now_ts))
    else:
        last_snap = snapshots[-1]
        last_date = last_snap["ist_date"]

        if last_date < today_ist:
            # Finalize last_date and any intermediate missed IST days chronologically
            cur_date = last_date
            cur_start_cap = float(last_snap["starting_capital"])
            while cur_date < today_ist:
                d_start, d_end = ist_day_bounds(cur_date)
                r_pnl, fees, slip, fund = _day_realized_metrics(closed_trades, d_start, d_end)
                # Finalized EOD equity uses realized net P&L so open-position unrealized P&L is never double-counted
                closing_eq = max(0.0, cur_start_cap + r_pnl)
                db.upsert_daily_snapshot(
                    ist_date=cur_date,
                    starting_capital=cur_start_cap,
                    realized_pnl=r_pnl,
                    fees=fees,
                    slippage=slip,
                    funding=fund,
                    unrealized_pnl=0.0,
                    closing_equity=closing_eq,
                    finalized=1,
                    updated_at=now_ts,
                )
                next_dt = datetime.strptime(cur_date, "%Y-%m-%d") + timedelta(days=1)
                cur_date = next_dt.strftime("%Y-%m-%d")
                cur_start_cap = closing_eq

            today_start_cap = cur_start_cap
            db.set_state(STATE_ACTIVE_DATE, today_ist)
            db.set_state(STATE_DAY_START_CAP, f"{today_start_cap:.8f}")
            db.set_state(STATE_LAST_RESET_TS, str(now_ts))
            db.log_event(
                "INFO",
                "compounding",
                f"IST daily compounding reset for {today_ist}: starting_capital={today_start_cap:.2f} USDT.",
            )
        else:
            # Same IST day (or restart recovery on same IST day): never reset starting_capital
            today_row = next((r for r in snapshots if r["ist_date"] == today_ist), last_snap)
            today_start_cap = float(today_row["starting_capital"])
            # If user has 0 trades and 1 unfinalized snapshot, sync initial capital edits cleanly
            if len(snapshots) == 1 and not trades and int(today_row.get("finalized", 0)) == 0:
                today_start_cap = orig_cap

    today_realized, today_fees, today_slip, today_fund = _day_realized_metrics(
        closed_trades, today_start, today_end
    )
    today_unrealized, unreal_ok = _open_unrealized_pnl(s, trades, current_prices, now_ts)
    today_closing_eq = max(0.0, today_start_cap + today_realized + (today_unrealized if unreal_ok else 0.0))

    # Re-run rollover + today's snapshot + state keys atomically where needed:
    # (Above rollover writes are idempotent; persist today's snapshot & state keys in one atomic transaction)
    with db.conn() as c:
        db.set_state(STATE_ACTIVE_DATE, today_ist, conn=c)
        db.set_state(STATE_DAY_START_CAP, f"{today_start_cap:.8f}", conn=c)
        db.upsert_daily_snapshot(
            ist_date=today_ist,
            starting_capital=today_start_cap,
            realized_pnl=today_realized,
            fees=today_fees,
            slippage=today_slip,
            funding=today_fund,
            unrealized_pnl=today_unrealized if unreal_ok else 0.0,
            closing_equity=today_closing_eq,
            finalized=0,
            updated_at=now_ts,
            conn=c,
        )

    history = db.get_daily_snapshots(limit=90)
    return {
        "ist_date": today_ist,
        "original_configured_capital": orig_cap,
        "today_starting_capital": today_start_cap,
        "today_realized_pnl": today_realized,
        "today_unrealized_pnl": today_unrealized if unreal_ok else None,
        "today_closing_equity": today_closing_eq,
        "current_compounded_capital": today_closing_eq,
        "today_fees": today_fees,
        "today_slippage": today_slip,
        "today_funding": today_fund,
        "unrealized_included": unreal_ok,
        "history": history,
    }
