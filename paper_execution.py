"""Isolated Paper Order Execution Engine (PAPER_ONLY = True, LIVE_EXECUTION_ENABLED = False).
Separates signal generation from paper order validation, lifecycle tracking, and candle-based fills.
Never imports or calls any CoinDCX live order endpoint.
"""
import math
import time
import uuid

import accounting
import db
import market_data

PAPER_ONLY = True
LIVE_EXECUTION_ENABLED = False

VALID_STATUSES = {
    "CREATED",
    "ACCEPTED",
    "PARTIALLY_FILLED",
    "FILLED",
    "CANCELLED",
    "REJECTED",
}


def _require_paper_only():
    assert PAPER_ONLY is True and LIVE_EXECUTION_ENABLED is False, "Live execution is strictly prohibited."


def validate_paper_order(
    market: str,
    market_type: str,
    side: str,
    requested_qty: float,
    signal_price: float,
    stop: float,
    take_profit: float | None = None,
) -> tuple[bool, str | None]:
    """Validate proposed paper order parameters before acceptance."""
    _require_paper_only()
    if not market or "_" not in str(market):
        return False, "Invalid market pair."
    mtype = str(market_type).lower()
    if mtype not in ("spot", "futures"):
        return False, f"Invalid market_type: {market_type}."
    s_side = str(side).upper()
    if s_side not in ("LONG", "SHORT"):
        return False, f"Invalid order side: {side}."
    if mtype == "spot" and s_side == "SHORT":
        return False, "Spot market does not allow SHORT orders."
    for label, val in (("requested_qty", requested_qty), ("signal_price", signal_price), ("stop", stop)):
        if val is None or not math.isfinite(float(val)) or float(val) <= 0:
            return False, f"{label} must be positive and finite."
    if abs(float(signal_price) - float(stop)) <= 0:
        return False, "Stop-loss cannot equal signal price."
    if s_side == "LONG" and float(stop) >= float(signal_price):
        return False, "LONG stop-loss must be below signal price."
    if s_side == "SHORT" and float(stop) <= float(signal_price):
        return False, "SHORT stop-loss must be above signal price."
    if take_profit is not None:
        if not math.isfinite(float(take_profit)) or float(take_profit) <= 0:
            return False, "take_profit must be positive and finite."
        if s_side == "LONG" and float(take_profit) <= float(signal_price):
            return False, "LONG take_profit must be above signal price."
        if s_side == "SHORT" and float(take_profit) >= float(signal_price):
            return False, "SHORT take_profit must be below signal price."
    return True, None


def make_order_id(strategy_id: str, market: str, side: str, signal_ts: float | None) -> str:
    if signal_ts is not None:
        ts_sec = int(market_data._to_seconds(signal_ts))
        return f"PO-{strategy_id}-{market}-{side.upper()}-{ts_sec}"
    return f"PO-{strategy_id}-{market}-{side.upper()}-{uuid.uuid4().hex[:10]}"


def submit_paper_order(
    strategy_id: str,
    market: str,
    market_type: str,
    side: str,
    requested_qty: float,
    signal_price: float,
    stop: float,
    take_profit: float | None = None,
    signal_ts: float | None = None,
    note: str = "",
) -> dict:
    """Create & validate a paper order (CREATED -> ACCEPTED or REJECTED) with duplicate prevention."""
    _require_paper_only()
    sig_sec = market_data._to_seconds(signal_ts) if signal_ts is not None else None
    order_id = make_order_id(strategy_id, market, side, sig_sec)

    existing = db.get_paper_order(order_id)
    if existing is not None:
        return {**existing, "duplicate": True}

    ok, err = validate_paper_order(market, market_type, side, requested_qty, signal_price, stop, take_profit)
    # Atomic CREATED -> ACCEPTED/REJECTED persistence (zero stranded CREATED orders on crash)
    final_status = "ACCEPTED" if ok else "REJECTED"
    with db.conn() as c:
        db.create_paper_order(
            order_id=order_id,
            strategy_id=strategy_id,
            market=market,
            market_type=str(market_type).lower(),
            side=str(side).upper(),
            requested_qty=float(requested_qty),
            signal_price=float(signal_price),
            stop=float(stop),
            take_profit=float(take_profit) if take_profit is not None else None,
            signal_ts=sig_sec,
            status=final_status,
            reject_reason=err,
            note=note,
            conn=c,
        )
    if not ok:
        db.log_event("WARNING", "paper_execution", f"Paper order {order_id} REJECTED: {err}")
    else:
        db.log_event("INFO", "paper_execution", f"Paper order {order_id} ACCEPTED ({side} {market} qty={float(requested_qty):.6f}).")

    rec = db.get_paper_order(order_id)
    return {**rec, "duplicate": False}


def cancel_paper_order(order_id: str, reason: str = "cancelled") -> dict | None:
    _require_paper_only()
    order = db.get_paper_order(order_id)
    if order is None:
        return None
    if order["status"] in ("FILLED", "CANCELLED", "REJECTED"):
        return order
    db.update_paper_order(order_id, status="CANCELLED", reject_reason=reason)
    db.log_event("INFO", "paper_execution", f"Paper order {order_id} CANCELLED ({reason}).")
    return db.get_paper_order(order_id)


def execute_paper_order(
    s: dict,
    order_id: str,
    candle=None,
    fill_ratio: float = 1.0,
    cancel_remainder: bool = False,
    now_ts: float | None = None,
) -> dict:
    """Simulate paper fill using the next eligible market candle strictly after signal_ts (no same-candle or future fills)."""
    _require_paper_only()
    now_ts = time.time() if now_ts is None else float(now_ts)
    order = db.get_paper_order(order_id)
    if order is None:
        raise ValueError(f"Unknown paper order: {order_id}")

    if order["status"] in ("FILLED", "CANCELLED", "REJECTED"):
        return {**order, "duplicate_execution": True}

    if candle is None:
        db.update_paper_order(order_id, status="REJECTED", reject_reason="Market data unavailable for paper fill")
        db.log_event("WARNING", "paper_execution", f"Paper order {order_id} REJECTED: market data unavailable.")
        return db.get_paper_order(order_id)

    c_dict = candle.to_dict() if hasattr(candle, "to_dict") else dict(candle)
    for field in ("time", "open", "high", "low", "close"):
        if field not in c_dict or c_dict[field] is None or not math.isfinite(float(c_dict[field])):
            db.update_paper_order(order_id, status="REJECTED", reject_reason=f"Invalid candle field '{field}'")
            return db.get_paper_order(order_id)

    candle_sec = market_data._to_seconds(c_dict["time"])
    sig_ts = order.get("signal_ts")
    if sig_ts is not None and candle_sec <= float(sig_ts):
        db.update_paper_order(
            order_id,
            status="REJECTED",
            reject_reason="Execution candle must be strictly after signal candle (no same-candle or pre-signal fill)",
        )
        db.log_event("WARNING", "paper_execution", f"Paper order {order_id} REJECTED: candle_ts ({candle_sec}) <= signal_ts ({sig_ts}).")
        return db.get_paper_order(order_id)
    if candle_sec > now_ts:
        db.update_paper_order(
            order_id,
            status="REJECTED",
            reject_reason="Future candle cannot be accessed prematurely",
        )
        db.log_event("WARNING", "paper_execution", f"Paper order {order_id} REJECTED: future candle ({candle_sec} > {now_ts}).")
        return db.get_paper_order(order_id)

    # Require verified fee rate
    fee_pct = accounting._require_fee_pct(s)
    slip_pct = max(0.0, float(s.get("slippage_pct", 0.0) or 0.0))

    req_qty = float(order["requested_qty"])
    prev_exec_qty = float(order.get("executed_qty") or 0.0)
    rem_qty = max(0.0, req_qty - prev_exec_qty)
    if rem_qty <= 0:
        db.update_paper_order(order_id, status="FILLED")
        return db.get_paper_order(order_id)

    ratio = min(1.0, max(0.0, float(fill_ratio)))
    if ratio <= 0:
        return order
    fill_qty = min(rem_qty, req_qty * ratio)

    # Reference price from next eligible candle's observable open (bounded within [low, high])
    raw_ref = float(c_dict["open"])
    ref_px = min(float(c_dict["high"]), max(float(c_dict["low"]), raw_ref))
    slip_rate = slip_pct / 100.0
    is_long = order["side"] == "LONG"
    eff_fill_px = ref_px * (1.0 + slip_rate) if is_long else ref_px * (1.0 - slip_rate)
    slip_cost = abs(eff_fill_px - ref_px) * fill_qty
    fee_cost = accounting.calc_fee(ref_px, fill_qty, fee_pct)

    existing_execs = db.get_paper_executions(order_id)
    exec_id = f"PE-{order_id}-{len(existing_execs) + 1}"
    # Prevent duplicate execution record for same exec_id / candle_ts if already recorded
    if any(ex.get("candle_ts") == candle_sec and ex["exec_id"] == exec_id for ex in existing_execs):
        return {**order, "duplicate_execution": True}

    new_exec_qty = prev_exec_qty + fill_qty
    prev_avg = float(order.get("avg_fill_price") or 0.0)
    # Keep avg_fill_price at genuine candle reference price so accounting.open_paper_trade applies slippage & fees once
    new_avg_px = ((prev_avg * prev_exec_qty) + (ref_px * fill_qty)) / new_exec_qty

    if new_exec_qty + 1e-12 >= req_qty:
        new_status = "FILLED"
        new_exec_qty = req_qty
    elif cancel_remainder:
        new_status = "CANCELLED"
    else:
        new_status = "PARTIALLY_FILLED"

    # Atomic transaction: record execution + open trade (when FILLED/CANCELLED) + update paper_order
    trade_id = order.get("trade_id")
    eff_tp = order.get("take_profit")
    with db.conn() as c:
        db.record_paper_execution(
            exec_id=exec_id,
            order_id=order_id,
            candle_ts=candle_sec,
            fill_qty=fill_qty,
            fill_price=eff_fill_px,
            fee=fee_cost,
            slippage=slip_cost,
            status=new_status,
            conn=c,
        )

        if new_status in ("FILLED", "CANCELLED") and new_exec_qty > 0 and trade_id is None:
            stop_f = float(order["stop"])
            sig_px = float(order["signal_price"])
            if eff_tp is not None and abs(sig_px - stop_f) > 0:
                rr = abs(float(eff_tp) - sig_px) / abs(sig_px - stop_f)
                r_actual = abs(new_avg_px - stop_f)
                eff_tp = (new_avg_px + rr * r_actual) if order["side"] == "LONG" else (new_avg_px - rr * r_actual)
            trade_id = accounting.open_paper_trade(
                s=s,
                pair=order["market"],
                market_type=order["market_type"],
                side=order["side"],
                entry=new_avg_px,
                stop=stop_f,
                qty=new_exec_qty,
                signal_note=order.get("note") or "",
                take_profit=eff_tp,
                conn=c,
            )

        db.update_paper_order(
            order_id,
            conn=c,
            executed_qty=new_exec_qty,
            avg_fill_price=new_avg_px,
            take_profit=eff_tp,
            status=new_status,
            trade_id=trade_id,
        )
    return db.get_paper_order(order_id)
