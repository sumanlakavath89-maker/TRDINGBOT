"""Read-Only Order, Execution, Trade, and Position Reconciliation Audit.
Detects and reports inconsistencies without modifying or deleting historical records.
Maintains PAPER_ONLY = True and LIVE_EXECUTION_ENABLED = False.
"""
import math
import sqlite3
import time

import db
import paper_execution as pe

PAPER_ONLY = True
LIVE_EXECUTION_ENABLED = False


def reconcile_paper_state() -> dict:
    """Perform a read-only reconciliation across paper_orders, paper_executions, trades, and snapshots."""
    assert PAPER_ONLY is True and LIVE_EXECUTION_ENABLED is False
    categories = {
        "order_to_trade": [],
        "execution_to_order": [],
        "position_to_trade": [],
        "quantity_reconciliation": [],
        "avg_fill_price_reconciliation": [],
        "duplicate_ids": [],
        "orphan_records": [],
        "invalid_lifecycle": [],
        "open_position_sl_tp": [],
        "historical_integrity": [],
    }

    try:
        with db.conn() as c:
            orders = [dict(r) for r in c.execute("SELECT * FROM paper_orders ORDER BY created_at ASC")]
            execs = [dict(r) for r in c.execute("SELECT * FROM paper_executions ORDER BY executed_at ASC")]
            trades = [dict(r) for r in c.execute("SELECT * FROM trades ORDER BY id ASC")]
            snaps = [dict(r) for r in c.execute("SELECT * FROM daily_capital_snapshots ORDER BY ist_date ASC")]
    except sqlite3.OperationalError as exc:
        return {
            "ok": False,
            "status": "DB_UNAVAILABLE",
            "checked_at": time.time(),
            "error": str(exc),
            "issue_count": 1,
            "categories": categories,
            "summary": {"orders": 0, "executions": 0, "trades": 0, "open_trades": 0, "snapshots": 0},
        }

    orders_by_id = {o["order_id"]: o for o in orders}
    trades_by_id = {t["id"]: t for t in trades}
    execs_by_order: dict[str, list[dict]] = {}
    for ex in execs:
        execs_by_order.setdefault(ex["order_id"], []).append(ex)

    # 1. Duplicate trade_id associations across orders
    seen_trade_ids: dict[int, str] = {}
    for o in orders:
        tid = o.get("trade_id")
        if tid is not None:
            if tid in seen_trade_ids:
                categories["duplicate_ids"].append(
                    f"Duplicate trade_id={tid} referenced by orders {seen_trade_ids[tid]} and {o['order_id']}."
                )
            else:
                seen_trade_ids[tid] = o["order_id"]

    # 2. Execution-to-order & orphan execution checks
    for ex in execs:
        if ex["order_id"] not in orders_by_id:
            categories["orphan_records"].append(
                f"Orphan execution {ex['exec_id']} references missing order_id={ex['order_id']}."
            )

    # 3. Order-to-trade, lifecycle, quantity, and avg_fill_price checks
    for o in orders:
        oid = o["order_id"]
        status = o.get("status")
        req_qty = float(o.get("requested_qty") or 0.0)
        exec_qty = float(o.get("executed_qty") or 0.0)
        avg_px = o.get("avg_fill_price")
        tid = o.get("trade_id")
        o_execs = execs_by_order.get(oid, [])

        if status not in pe.VALID_STATUSES:
            categories["invalid_lifecycle"].append(f"Order {oid} has invalid status '{status}'.")
        if exec_qty > req_qty + 1e-9:
            categories["quantity_reconciliation"].append(
                f"Order {oid} executed_qty={exec_qty:.6f} exceeds requested_qty={req_qty:.6f}."
            )
        if status == "FILLED" and exec_qty + 1e-9 < req_qty:
            categories["invalid_lifecycle"].append(
                f"FILLED order {oid} has executed_qty={exec_qty:.6f} < requested_qty={req_qty:.6f}."
            )
        if status == "CANCELLED" and req_qty > 0 and abs(exec_qty - req_qty) <= 1e-9:
            categories["invalid_lifecycle"].append(
                f"Order {oid} is CANCELLED despite being 100% filled ({exec_qty:.6f})."
            )
        if status == "REJECTED" and (exec_qty > 0 or tid is not None):
            categories["invalid_lifecycle"].append(
                f"REJECTED order {oid} has executed_qty={exec_qty} or trade_id={tid}."
            )

        # Execution sum vs order executed_qty & VWAP vs avg_fill_price
        if o_execs:
            sum_fq = sum(float(e["fill_qty"]) for e in o_execs)
            if abs(sum_fq - exec_qty) > 1e-6:
                categories["execution_to_order"].append(
                    f"Order {oid} executed_qty={exec_qty:.6f} != sum(executions.fill_qty)={sum_fq:.6f}."
                )
            if sum_fq > 0 and avg_px is not None and float(avg_px) > 0:
                vwap = sum(float(e["fill_price"]) * float(e["fill_qty"]) for e in o_execs) / sum_fq
                if abs(vwap - float(avg_px)) / float(avg_px) > 0.05:
                    categories["avg_fill_price_reconciliation"].append(
                        f"Order {oid} avg_fill_price={float(avg_px):.4f} diverges >5% from execution VWAP={vwap:.4f}."
                    )

        # Order <-> Trade mapping
        if status == "FILLED":
            if tid is None or tid not in trades_by_id:
                categories["order_to_trade"].append(
                    f"FILLED order {oid} missing valid trade_id (got {tid})."
                )
        elif tid is not None and tid not in trades_by_id:
            categories["orphan_records"].append(
                f"Order {oid} references missing trade_id={tid}."
            )

        if tid is not None and tid in trades_by_id:
            tr = trades_by_id[tid]
            if abs(exec_qty - float(tr["qty"])) > 1e-6:
                categories["quantity_reconciliation"].append(
                    f"Order {oid} executed_qty={exec_qty:.6f} != Trade #{tid} qty={float(tr['qty']):.6f}."
                )
            if avg_px is not None and abs(float(avg_px) - float(tr["entry"])) > 1e-4:
                categories["avg_fill_price_reconciliation"].append(
                    f"Order {oid} avg_fill_price={float(avg_px):.4f} != Trade #{tid} entry={float(tr['entry']):.4f}."
                )

    # 4. Trade / Position consistency & open SL/TP validity
    open_trades = []
    for t in trades:
        tid = t["id"]
        st = t.get("status")
        if st == "OPEN":
            open_trades.append(t)
            if t.get("closed_at") is not None or t.get("exit") is not None:
                categories["position_to_trade"].append(
                    f"Trade #{tid} has status=OPEN but closed_at/exit is populated (closed_at={t.get('closed_at')}, exit={t.get('exit')})."
                )
            entry = float(t.get("entry") or 0.0)
            stop = t.get("stop")
            tp = t.get("take_profit")
            if stop is None or not math.isfinite(float(stop)) or float(stop) <= 0:
                categories["open_position_sl_tp"].append(f"Open Trade #{tid} has invalid stop-loss ({stop}).")
            else:
                sf = float(stop)
                if t.get("side") == "LONG" and sf > entry + 1e-9:
                    categories["open_position_sl_tp"].append(f"Open LONG Trade #{tid} stop ({sf}) > entry ({entry}).")
                if t.get("side") == "SHORT" and sf < entry - 1e-9:
                    categories["open_position_sl_tp"].append(f"Open SHORT Trade #{tid} stop ({sf}) < entry ({entry}).")
            if tp is not None:
                tpf = float(tp)
                if not math.isfinite(tpf) or tpf <= 0:
                    categories["open_position_sl_tp"].append(f"Open Trade #{tid} has invalid take_profit ({tp}).")
                elif t.get("side") == "LONG" and tpf <= entry:
                    categories["open_position_sl_tp"].append(f"Open LONG Trade #{tid} TP ({tpf}) <= entry ({entry}).")
                elif t.get("side") == "SHORT" and tpf >= entry:
                    categories["open_position_sl_tp"].append(f"Open SHORT Trade #{tid} TP ({tpf}) >= entry ({entry}).")
        elif st == "CLOSED":
            if t.get("closed_at") is None or t.get("exit") is None:
                categories["position_to_trade"].append(
                    f"Trade #{tid} has status=CLOSED but missing closed_at or exit."
                )

    # 5. Historical daily snapshot continuity
    for idx in range(1, len(snaps)):
        prev_s = snaps[idx - 1]
        cur_s = snaps[idx]
        if int(prev_s.get("finalized") or 0) == 1:
            if abs(float(cur_s["starting_capital"]) - float(prev_s["closing_equity"])) > 1e-4:
                categories["historical_integrity"].append(
                    f"Snapshot {cur_s['ist_date']} starting_capital ({cur_s['starting_capital']:.4f}) != "
                    f"prev {prev_s['ist_date']} closing_equity ({prev_s['closing_equity']:.4f})."
                )

    issue_count = sum(len(v) for v in categories.values())
    return {
        "ok": issue_count == 0,
        "status": "RECONCILED" if issue_count == 0 else "INCONSISTENCIES_DETECTED",
        "checked_at": time.time(),
        "issue_count": issue_count,
        "categories": categories,
        "summary": {
            "orders": len(orders),
            "executions": len(execs),
            "trades": len(trades),
            "open_trades": len(open_trades),
            "snapshots": len(snaps),
        },
    }
