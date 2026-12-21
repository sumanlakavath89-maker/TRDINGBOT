"""Paper-trading bot. Reads settings from the DB every loop; trades only while 'running' is on."""
import math
import os
import signal
import sqlite3
import threading
import time
from dotenv import load_dotenv

load_dotenv(override=False)

import db
import strategy
import risk
import market_data
import accounting
import trading_config as tc
import strategy_registry as sreg
import compounding
import paper_execution
import reconciliation

URL = market_data.URL

HEARTBEAT_INTERVAL_SEC = 30
STALE_HEARTBEAT_THRESHOLD_SEC = 120
MAX_CONSECUTIVE_ERRORS = 5
HEALTH_STATES = {"HEALTHY", "DEGRADED", "HALTED", "RECOVERING", "DB_UNAVAILABLE", "RECONCILIATION_ERROR"}
RUNNER_LOCK_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".bot_runner.lock")


def _is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def acquire_runner_lock(lock_path: str = RUNNER_LOCK_FILE) -> tuple[bool, int | None]:
    """Acquire an exclusive PID lockfile to prevent duplicate runner instances."""
    cur_pid = os.getpid()
    for _ in range(2):
        try:
            fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                os.write(fd, str(cur_pid).encode("utf-8"))
            finally:
                os.close(fd)
            return True, cur_pid
        except FileExistsError:
            try:
                with open(lock_path, "r", encoding="utf-8") as fh:
                    existing_pid = int(fh.read().strip() or "0")
            except Exception:
                existing_pid = 0
            if existing_pid and existing_pid != cur_pid and _is_pid_alive(existing_pid):
                return False, existing_pid
            # Stale lock from a crashed process -> remove and retry once
            try:
                os.remove(lock_path)
            except OSError:
                return False, existing_pid or None
    return False, None


def release_runner_lock(lock_path: str = RUNNER_LOCK_FILE) -> None:
    try:
        if os.path.exists(lock_path):
            with open(lock_path, "r", encoding="utf-8") as fh:
                owner = int(fh.read().strip() or "0")
            if owner in (0, os.getpid()):
                os.remove(lock_path)
    except OSError:
        pass


def get_runner_health(now_ts: float | None = None, stale_threshold: float = STALE_HEARTBEAT_THRESHOLD_SEC) -> dict:
    """Inspect background runner heartbeat and detect stale or stalled execution."""
    now_ts = time.time() if now_ts is None else float(now_ts)
    try:
        state = db.get_state()
        s = db.get_settings()
    except Exception as exc:
        return {
            "status": "DB_UNAVAILABLE",
            "stale": True,
            "heartbeat_ts": None,
            "age_sec": None,
            "pid": None,
            "consecutive_errors": 0,
            "last_error": str(exc),
        }

    raw_hb = state.get("bot_heartbeat_ts")
    hb_ts = float(raw_hb) if raw_hb not in (None, "") else None
    age_sec = max(0.0, now_ts - hb_ts) if hb_ts is not None else None
    stale = (age_sec is None) or (age_sec > float(stale_threshold))
    runner_status = state.get("bot_runner_status") or ("STOPPED" if not s.get("running") else "UNKNOWN")
    consec_err = int(float(state.get("bot_consecutive_errors") or 0))
    last_err = state.get("bot_last_error") or ""
    pid_raw = state.get("bot_runner_pid")
    pid = int(float(pid_raw)) if pid_raw not in (None, "") else None

    if not s.get("running") and runner_status == "STOPPED":
        status = "STOPPED"
    elif runner_status in ("DB_UNAVAILABLE", "RECONCILIATION_ERROR", "HALTED", "RECOVERING", "DEGRADED"):
        status = runner_status
    elif runner_status == "DEGRADED_API":
        status = "DEGRADED"
    elif stale:
        status = "STALE"
    elif runner_status == "ERROR":
        status = "HALTED" if consec_err >= MAX_CONSECUTIVE_ERRORS else "DEGRADED"
    else:
        status = "HEALTHY"

    return {
        "status": status,
        "stale": stale,
        "entries_blocked": status != "HEALTHY",
        "heartbeat_ts": hb_ts,
        "age_sec": age_sec,
        "pid": pid,
        "consecutive_errors": consec_err,
        "last_error": last_err,
    }


def candles(pair, interval, limit=300):
    return market_data.candles(pair, interval, limit=limit)


def open_trades():
    return db.get_trades(status="OPEN")


def close_trade(s, t, exit_price, reason):
    return accounting.close_paper_trade(s, t, exit_price, reason)


def manage(s, breakeven_enabled=None, breakeven_sides=("LONG", "SHORT"), interval="1h", now_ts=None):
    """Chronological SL + TP management; breakeven move at +1.8R only when breakeven_enabled is True."""
    if breakeven_enabled is None:
        breakeven_enabled = bool(s.get("breakeven_enabled", True))
    now_ts = time.time() if now_ts is None else float(now_ts)
    iv_sec = market_data.INTERVAL_SECONDS.get(interval, 3600)
    cache = {}
    for t in open_trades():
        raw_df = cache.setdefault(t["market"], _normalize_candles(candles(t["market"], interval)))
        if raw_df is None or raw_df.empty:
            db.log_event("WARNING", "market_data", f"Empty {interval} candles managing open trade #{t['id']} {t['market']}; skipping tick.")
            continue

        entry = float(t["entry"])
        stop = float(t["stop"])
        init_stop = float(t.get("initial_stop") or stop)
        if not (math.isfinite(entry) and math.isfinite(stop) and entry > 0 and stop > 0):
            db.log_event("WARNING", "risk", f"Invalid entry/stop on open trade #{t['id']}; skipping.")
            continue
        r_dist = abs(entry - init_stop)
        tp = t.get("take_profit")
        tp_val = float(tp) if (tp is not None and math.isfinite(float(tp))) else None
        opened_at = float(t.get("opened_at") or 0.0)

        eligible = []
        for _, cur in raw_df.iterrows():
            c_sec = market_data._to_seconds(cur["time"])
            if c_sec > now_ts:
                continue
            if opened_at > 0 and (c_sec + iv_sec) <= opened_at:
                continue
            eligible.append(cur)
        if not eligible:
            last_row = raw_df.iloc[-1]
            if market_data._to_seconds(last_row["time"]) <= now_ts:
                eligible = [last_row]

        for cur in eligible:
            c_open, c_high, c_low = float(cur["open"]), float(cur["high"]), float(cur["low"])
            if not (math.isfinite(c_open) and math.isfinite(c_high) and math.isfinite(c_low)):
                continue

            if t["side"] == "LONG":
                # Conservative collision rule: check SL first before TP
                if c_low <= stop:
                    reason = "breakeven" if abs(stop - entry) < 1e-9 else "stop"
                    close_trade(s, t, min(c_open, stop), reason)
                    break
                if tp_val is not None and c_high >= tp_val:
                    close_trade(s, t, tp_val, "take_profit")
                    break
                if breakeven_enabled and "LONG" in breakeven_sides and r_dist > 0 and c_high >= entry + 1.8 * r_dist and stop < entry:
                    stop = entry
                    with db.conn() as c:
                        c.execute("UPDATE trades SET stop=? WHERE id=?", (entry, t["id"]))
            else:
                if c_high >= stop:
                    reason = "breakeven" if abs(stop - entry) < 1e-9 else "stop"
                    close_trade(s, t, max(c_open, stop), reason)
                    break
                if tp_val is not None and c_low <= tp_val:
                    close_trade(s, t, tp_val, "take_profit")
                    break
                if breakeven_enabled and "SHORT" in breakeven_sides and r_dist > 0 and c_low <= entry - 1.8 * r_dist and stop > entry:
                    stop = entry
                    with db.conn() as c:
                        c.execute("UPDATE trades SET stop=? WHERE id=?", (entry, t["id"]))


def log_signal(pair, sig, note, diag=None, market_type=None, status="LOGGED"):
    diag = diag or {}
    with db.conn() as c:
        c.execute(
            """INSERT INTO signals(
                ts, market, signal, note, market_type, trend_4h, entry_cond,
                ema_alignment, adx_val, atr_val, entry_ref, stop_ref, status
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                time.time(),
                pair,
                sig,
                note,
                market_type,
                diag.get("trend_4h"),
                diag.get("entry_cond"),
                diag.get("ema_alignment"),
                diag.get("adx_val"),
                diag.get("atr_val"),
                diag.get("entry_ref"),
                diag.get("stop_ref"),
                status,
            ),
        )


_STEP_LOCK = threading.Lock()


def _normalize_candles(df):
    """Sort candles chronologically and deduplicate timestamps, keeping the latest bar per timestamp."""
    if df is None or df.empty:
        return df
    out = df.copy()
    out["_t_sec"] = out["time"].apply(market_data._to_seconds)
    out = out.sort_values("_t_sec").drop_duplicates(subset=["_t_sec"], keep="last").drop(columns=["_t_sec"]).reset_index(drop=True)
    return out


def step(last_candle):
    assert tc.PAPER_ONLY is True and tc.LIVE_EXECUTION_ENABLED is False
    if not _STEP_LOCK.acquire(blocking=False):
        db.log_event("WARNING", "bot", "Overlapping candle-processing cycle prevented.")
        return
    try:
        _step_locked(last_candle)
    finally:
        _STEP_LOCK.release()


def _step_locked(last_candle):
    now_ts = time.time()
    # Verify DB & reconciliation before anything else; never silently discard or bypass
    try:
        s = db.get_settings()
        cfg = tc.get_trading_config()
        prev_state = db.get_state()
        prev_status = prev_state.get("bot_runner_status", "HEALTHY")
        db.set_state("bot_heartbeat_ts", str(now_ts))
        db.set_state("bot_runner_pid", str(os.getpid()))
    except sqlite3.OperationalError as exc:
        raise exc

    pair = s["pair"]
    if not s["running"]:
        # Stopped: prevent new entries and safely preserve existing paper positions
        db.set_state("bot_runner_status", "STOPPED")
        db.set_state("bot_consecutive_errors", "0")
        return

    rec = reconciliation.reconcile_paper_state()
    if rec.get("status") == "DB_UNAVAILABLE":
        db.set_state("bot_runner_status", "DB_UNAVAILABLE")
        db.log_event("ERROR", "bot", "Emergency DB_UNAVAILABLE during reconciliation; blocking new entries.")
        return
    if not rec.get("ok"):
        db.set_state("bot_runner_status", "RECONCILIATION_ERROR")
        db.log_event("ERROR", "reconciliation", f"RECONCILIATION_ERROR ({rec['issue_count']} issue(s)): blocking new entries, open positions preserved.")
        return

    if prev_status in ("DEGRADED", "DEGRADED_API", "HALTED", "DB_UNAVAILABLE", "RECONCILIATION_ERROR", "ERROR"):
        db.set_state("bot_runner_status", "RECOVERING")
        db.log_event("INFO", "bot", f"Runner transitioning {prev_status} -> RECOVERING.")

    active_strat = sreg.get_active_strategy()
    active_id = active_strat["id"]
    if active_id == "macd_15m":
        manage(s, breakeven_enabled=True, breakeven_sides=("LONG",), interval="15m")
    else:
        manage(s, breakeven_enabled=cfg["breakeven_enabled"], interval="1h")
    h1 = _normalize_candles(candles(pair, "1h"))
    h4 = _normalize_candles(candles(pair, "4h"))
    m15 = _normalize_candles(candles(pair, "15m", limit=400)) if active_id == "macd_15m" else None

    if h1 is None or h1.empty or len(h1) < 2 or h4 is None or h4.empty or len(h4) < 2:
        db.set_state("bot_runner_status", "DEGRADED")
        db.log_event("WARNING", "market_data", f"Unavailable or empty 1H/4H candles for {pair}; blocking new entries and preserving open positions.")
        return
    if active_id == "macd_15m" and (m15 is None or m15.empty or len(m15) < 2):
        db.set_state("bot_runner_status", "DEGRADED")
        db.log_event("WARNING", "market_data", f"Unavailable or empty 15M candles for {pair}; blocking new entries and preserving open positions.")
        return

    stale_base, _ = market_data.is_data_stale(m15 if (active_id == "macd_15m" and m15 is not None) else h1, "15m" if active_id == "macd_15m" else "1h")

    # Enforce daily loss limit emergency policy (flatten open positions, halt entries until next IST day)
    cur_prices = {pair: float(h1.close.iloc[-1])}
    for t in open_trades():
        if t["market"] not in cur_prices:
            m_df = _normalize_candles(candles(t["market"], "1h"))
            if m_df is None or m_df.empty:
                db.set_state("bot_runner_status", "DEGRADED")
                db.log_event("WARNING", "market_data", f"Unavailable 1H price for open position {t['market']}; skipping daily-limit check.")
                return
            cur_prices[t["market"]] = float(m_df.close.iloc[-1])
    if risk.daily_limit_hit(s, current_prices=cur_prices):
        for t in open_trades():
            close_trade(s, t, cur_prices[t["market"]], "daily_loss_limit")
        db.log_event("WARNING", "risk", "Daily loss limit breached: flattened open paper positions and halted entries until next IST day.")
        db.set_state("bot_runner_status", "HEALTHY")
        db.set_state("bot_consecutive_errors", "0")
        return

    tf = "15m" if active_id == "macd_15m" else "1h"
    base_df = m15 if (active_id == "macd_15m" and m15 is not None) else h1
    cid_raw = base_df["time"].iloc[-2]
    cid_sec = market_data._to_seconds(cid_raw)
    mem_key = (pair, active_id, tf)
    state_cid_key = f"last_candle_id_{pair}_{active_id}_{tf}"
    persisted_raw = db.get_state().get(state_cid_key)
    persisted_sec = market_data._to_seconds(persisted_raw) if persisted_raw not in (None, "") else None
    mem_sec = last_candle.get(mem_key)

    # Monotonic & persistent idempotency: never reprocess or go backwards
    if (
        (mem_sec is not None and cid_sec <= float(mem_sec))
        or (persisted_sec is not None and cid_sec <= float(persisted_sec))
        or db.is_candle_processed(active_id, pair, tf, cid_sec)
    ):
        last_candle[mem_key] = max(float(mem_sec or 0.0), float(persisted_sec or 0.0), cid_sec)
        db.set_state("bot_runner_status", "HEALTHY")
        db.set_state("bot_consecutive_errors", "0")
        return

    h1_closed = h1.iloc[:-1]
    h4_closed = h4.iloc[:-1]
    m15_closed = m15.iloc[:-1] if m15 is not None else None
    diag = sreg.evaluate_active_strategy(h4_closed, h1_closed, m15_closed=m15_closed, adx_min=s["adx_min"], vol_mult=s["vol_mult"])
    sig = diag["signal"]
    a = diag["atr_val"]
    why = diag["reason"]
    db.set_state("last_signal_eval_ts", str(time.time()))

    if sig != "NO_TRADE" and not (a and a == a and a > 0):
        sig, why = "NO_TRADE", "invalid ATR"
    if sig == "SHORT" and s["market_type"] == "spot":
        sig, why = "NO_TRADE", "no short selling in spot"

    all_trades = db.get_trades()
    stale, _ = market_data.is_data_stale(h1, "1h")
    current_prices = {pair: float(h1.close.iloc[-1])}
    comp = compounding.sync_daily_compounding(s, trades=all_trades, current_prices=current_prices)

    if sig == "NO_TRADE":
        log_signal(pair, sig, why, diag=diag, market_type=s["market_type"], status="LOGGED")
        db.record_processed_candle(active_id, pair, tf, cid_sec, sig, "LOGGED")
        last_candle[mem_key] = cid_sec
        db.set_state("bot_runner_status", "HEALTHY")
        db.set_state("bot_consecutive_errors", "0")
        return

    # Duplicate open position prevention on same instrument & direction
    if any(t["status"] == "OPEN" and t["market"] == pair and t["side"] == sig for t in all_trades):
        log_signal(pair, sig, f"{why} [blocked: duplicate open {sig} on {pair}]", diag=diag, market_type=s["market_type"], status="SKIPPED_DUPLICATE")
        db.log_event("WARNING", "risk", f"Blocked duplicate {sig} on {pair}: open {sig} position already exists.")
        db.record_processed_candle(active_id, pair, tf, cid_sec, sig, "SKIPPED_DUPLICATE")
        last_candle[mem_key] = cid_sec
        return

    entry_df = m15_closed if (active_id == "macd_15m" and m15_closed is not None) else h1_closed
    entry = float(base_df.close.iloc[-2])
    rr_ratio = float(cfg.get("rr_ratio") or active_strat.get("rr_ratio", 3.0))
    stop, tp, dist = strategy.swing_stop_and_tp(entry_df, sig, entry, a, rr=rr_ratio)
    sizing_cfg = {
        **cfg,
        "paper_capital": float(comp["current_compounded_capital"]),
        "risk_pct": float(s.get("risk_pct", cfg["risk_pct"])),
        "fee_pct": float(s.get("fee_pct", cfg["fee_pct"])),
        "slippage_pct": float(s.get("slippage_pct", cfg["slippage_pct"])),
        "funding_rate_pct": float(s.get("funding_rate_pct", cfg["funding_rate_pct"])),
        "max_leverage": float(s.get("max_leverage", cfg["max_leverage"])),
    }
    sizing = tc.calculate_planned_risk_and_sizing(sizing_cfg, entry, stop)
    qty = float(sizing.get("qty", 0.0))
    if qty <= 0:
        log_signal(pair, sig, "position size <= 0", diag=diag, market_type=s["market_type"], status="SKIPPED_SIZE")
        db.record_processed_candle(active_id, pair, tf, cid_sec, sig, "SKIPPED_SIZE")
        last_candle[mem_key] = cid_sec
        return

    lev = 1.0 if s["market_type"] == "spot" else float(s["max_leverage"])
    req_margin = (entry * qty) / lev
    allowed, block_reasons = risk.can_open_new_trade(
        s, all_trades, s["market_type"], req_margin, market_stale=stale, current_prices=current_prices
    )
    if not allowed:
        reason_str = "; ".join(block_reasons)
        log_signal(pair, sig, f"{why} [blocked: {reason_str}]", diag=diag, market_type=s["market_type"], status="SKIPPED_RISK")
        db.log_event("WARNING", "risk", f"Blocked {sig} on {pair}: {reason_str}")
        db.record_processed_candle(active_id, pair, tf, cid_sec, sig, "SKIPPED_RISK")
        last_candle[mem_key] = cid_sec
        if stale or stale_base:
            db.set_state("bot_runner_status", "DEGRADED")
        return

    order = paper_execution.submit_paper_order(
        strategy_id=active_id,
        market=pair,
        market_type=s["market_type"],
        side=sig,
        requested_qty=qty,
        signal_price=entry,
        stop=stop,
        take_profit=tp,
        signal_ts=cid_sec,
        note=why,
    )
    if order.get("duplicate") and order.get("status") in ("FILLED", "CANCELLED", "REJECTED"):
        db.record_processed_candle(active_id, pair, tf, cid_sec, sig, str(order["status"]))
        last_candle[mem_key] = cid_sec
        return
    if order["status"] == "REJECTED":
        log_signal(pair, sig, f"{why} [rejected: {order.get('reject_reason')}]", diag=diag, market_type=s["market_type"], status="REJECTED")
        db.record_processed_candle(active_id, pair, tf, cid_sec, sig, "REJECTED")
        last_candle[mem_key] = cid_sec
        return

    exec_res = paper_execution.execute_paper_order(s, order["order_id"], candle=base_df.iloc[-1])
    exec_status = "EXECUTED" if exec_res.get("status") == "FILLED" else str(exec_res.get("status", "REJECTED"))
    log_signal(pair, sig, why, diag=diag, market_type=s["market_type"], status=exec_status)
    db.record_processed_candle(active_id, pair, tf, cid_sec, sig, exec_status)
    last_candle[mem_key] = cid_sec
    db.set_state("bot_runner_status", "HEALTHY")
    db.set_state("bot_consecutive_errors", "0")


def prompt_startup_configuration(input_fn=None) -> tuple[bool, dict | None]:
    """Interactive startup configuration with validation, summary, and explicit confirmation."""
    assert tc.PAPER_ONLY is True and tc.LIVE_EXECUTION_ENABLED is False
    fn = input_fn or input
    db.init()
    cur_cfg = tc.get_trading_config()
    s = db.get_settings()
    active_strat = sreg.get_active_strategy()
    has_history = bool(db.get_trades()) or any(
        int(r.get("finalized") or 0) == 1 for r in db.get_daily_snapshots(limit=10)
    )

    def _ask_float(prompt_label: str, default_val: float) -> float:
        raw = str(fn(f"{prompt_label} [{default_val}]: ")).strip()
        if raw == "":
            return float(default_val)
        return float(raw)

    print("\n=== CoinDCX Paper Trading Startup Configuration (PAPER_ONLY=True) ===")
    print(f"Active Strategy: {active_strat['name']} ({active_strat['id']})")
    try:
        if has_history:
            print(f"Initial Paper Capital (preserved due to existing history): {cur_cfg['paper_capital']} USDT")
            new_cap = float(cur_cfg["paper_capital"])
        else:
            new_cap = _ask_float("1. Initial paper capital (USDT)", float(cur_cfg["paper_capital"]))
        new_rr = _ask_float("2. Risk-to-reward ratio (e.g. 2, 3, 4 for 1:2, 1:3, 1:4)", float(cur_cfg.get("rr_ratio", 3.0)))
        new_daily = _ask_float("3. Daily maximum loss percentage (%)", float(s.get("daily_loss_pct", cur_cfg.get("daily_loss_pct", 5.0))))
        new_total = _ask_float("4. Maximum total account loss percentage (%)", float(s.get("max_total_loss_pct", cur_cfg.get("max_total_loss_pct", 10.0))))
        new_risk = _ask_float("5. Risk per trade percentage (%)", float(s.get("risk_pct", cur_cfg.get("risk_pct", 0.5))))
    except (ValueError, EOFError, KeyboardInterrupt, OSError) as exc:
        print(f"Startup configuration cancelled or invalid input: {exc}")
        return False, None

    candidate = {
        **cur_cfg,
        "paper_capital": new_cap,
        "rr_ratio": new_rr,
        "daily_loss_pct": new_daily,
        "max_total_loss_pct": new_total,
        "risk_pct": new_risk,
    }
    ok, errs = tc.validate_trading_config(candidate)
    if not ok:
        print("Configuration validation failed:")
        for e in errs:
            print(f"  - {e}")
        return False, None

    print("\n--- Configuration Summary ---")
    print(f"  Active Strategy       : {active_strat['name']} ({active_strat['id']})")
    print(f"  Initial Capital       : {candidate['paper_capital']:,.2f} USDT")
    print(f"  Risk-to-Reward Ratio  : 1:{candidate['rr_ratio']:g}")
    print(f"  Daily Max Loss (IST)  : {candidate['daily_loss_pct']:.2f}%")
    print(f"  Max Total Loss        : {candidate['max_total_loss_pct']:.2f}% (from initial baseline)")
    print(f"  Risk Per Trade        : {candidate['risk_pct']:.2f}%")
    print("  Mode                  : PAPER_ONLY=True | LIVE_EXECUTION_ENABLED=False")

    try:
        ans = str(fn("Confirm startup with these settings? (y/N): ")).strip().lower()
    except (EOFError, KeyboardInterrupt, OSError):
        ans = "n"
    if ans not in ("y", "yes"):
        print("Startup cancelled by user. Existing settings unchanged.")
        return False, None

    saved, save_errs = tc.save_trading_config(candidate)
    if not saved:
        print("Failed to persist configuration:", save_errs)
        return False, None
    return True, tc.get_trading_config()


def run_forever(
    interval_sec: float = HEARTBEAT_INTERVAL_SEC,
    lock_path: str = RUNNER_LOCK_FILE,
    stop_event: threading.Event | None = None,
    max_iterations: int | None = None,
    interactive: bool = False,
) -> int:
    """Run the background paper-trading loop with optional interactive startup config, duplicate lock, and recovery."""
    assert tc.PAPER_ONLY is True and tc.LIVE_EXECUTION_ENABLED is False
    if interactive:
        ok_cfg, _ = prompt_startup_configuration()
        if not ok_cfg:
            return 1
    acquired, owner_pid = acquire_runner_lock(lock_path)
    if not acquired:
        msg = f"Duplicate bot runner prevented: PID {owner_pid} already holds {lock_path}."
        db.log_event("WARNING", "bot", msg)
        print(msg)
        return 1

    stop_ev = stop_event or threading.Event()
    if threading.current_thread() is threading.main_thread():
        def _handle_sig(signum, _frame):
            db.log_event("INFO", "bot", f"Received signal {signum}; shutting down gracefully.")
            stop_ev.set()

        for sig_name in ("SIGINT", "SIGTERM"):
            sig_obj = getattr(signal, sig_name, None)
            if sig_obj is not None:
                try:
                    signal.signal(sig_obj, _handle_sig)
                except Exception:
                    pass

    last: dict = {}
    consec_errors = 0
    iterations = 0
    try:
        try:
            db.init()
            rec = reconciliation.reconcile_paper_state()
            if rec["ok"]:
                db.set_state("bot_runner_status", "HEALTHY")
                db.log_event("INFO", "reconciliation", f"Startup reconciliation OK ({rec['summary']['orders']} orders, {rec['summary']['trades']} trades).")
            elif rec.get("status") == "DB_UNAVAILABLE":
                db.set_state("bot_runner_status", "DB_UNAVAILABLE")
            else:
                db.set_state("bot_runner_status", "RECONCILIATION_ERROR")
                db.log_event("WARNING", "reconciliation", f"Startup reconciliation detected {rec['issue_count']} issue(s); read-only report preserved.")
            db.set_state("bot_runner_pid", str(os.getpid()))
            db.set_state("bot_consecutive_errors", "0")
            db.log_event("INFO", "bot", f"Bot runner started (PAPER_ONLY=True, PID={os.getpid()}, interval={interval_sec}s).")
        except sqlite3.Error as exc:
            print("DB init warning (will retry in loop):", exc)

        print("Bot started (PAPER mode). Use the dashboard to start/stop trading.")
        while not stop_ev.is_set():
            try:
                step(last)
                consec_errors = 0
                wait_sec = float(interval_sec)
            except Exception as exc:
                consec_errors += 1
                err_msg = f"Runner iteration error #{consec_errors}: {exc}"
                print(err_msg)
                new_state = (
                    "DB_UNAVAILABLE"
                    if isinstance(exc, sqlite3.OperationalError)
                    else ("HALTED" if consec_errors >= MAX_CONSECUTIVE_ERRORS else "DEGRADED")
                )
                try:
                    db.set_state("bot_runner_status", new_state)
                    db.set_state("bot_consecutive_errors", str(consec_errors))
                    db.set_state("bot_last_error", str(exc)[:500])
                    db.log_event("ERROR", "bot", f"[{new_state}] {err_msg}")
                except Exception:
                    pass
                wait_sec = min(float(interval_sec) * min(consec_errors, 4), 120.0)

            iterations += 1
            if max_iterations is not None and iterations >= int(max_iterations):
                break
            stop_ev.wait(wait_sec)
    finally:
        try:
            db.set_state("bot_runner_status", "STOPPED")
            db.log_event("INFO", "bot", f"Bot runner stopped gracefully (PID={os.getpid()}).")
        except Exception:
            pass
        release_runner_lock(lock_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(run_forever(interactive=True))
