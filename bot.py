"""Paper-trading bot. Reads settings from the DB every loop; trades only while 'running' is on."""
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

URL = market_data.URL


def candles(pair, interval, limit=300):
    return market_data.candles(pair, interval, limit=limit)


def open_trades():
    return db.get_trades(status="OPEN")


def close_trade(s, t, exit_price, reason):
    return accounting.close_paper_trade(s, t, exit_price, reason)


def manage(s, breakeven_enabled=None, breakeven_sides=("LONG", "SHORT")):
    """SL + TP management; breakeven move at +1.8R only when breakeven_enabled is True."""
    if breakeven_enabled is None:
        breakeven_enabled = bool(s.get("breakeven_enabled", True))
    cache = {}
    for t in open_trades():
        h1 = cache.setdefault(t["market"], candles(t["market"], "1h"))
        cur = h1.iloc[-1]
        entry = float(t["entry"])
        stop = float(t["stop"])
        init_stop = float(t.get("initial_stop") or stop)
        r_dist = abs(entry - init_stop)
        tp = t.get("take_profit")

        if t["side"] == "LONG":
            if cur.low <= stop:
                reason = "breakeven" if abs(stop - entry) < 1e-9 else "stop"
                close_trade(s, t, min(float(cur.open), stop), reason)
                continue
            if tp is not None and cur.high >= float(tp):
                close_trade(s, t, float(tp), "take_profit")
                continue
            if breakeven_enabled and "LONG" in breakeven_sides and r_dist > 0 and cur.high >= entry + 1.8 * r_dist and stop < entry:
                with db.conn() as c:
                    c.execute("UPDATE trades SET stop=? WHERE id=?", (entry, t["id"]))
        else:
            if cur.high >= stop:
                reason = "breakeven" if abs(stop - entry) < 1e-9 else "stop"
                close_trade(s, t, max(float(cur.open), stop), reason)
                continue
            if tp is not None and cur.low <= float(tp):
                close_trade(s, t, float(tp), "take_profit")
                continue
            if breakeven_enabled and "SHORT" in breakeven_sides and r_dist > 0 and cur.low <= entry - 1.8 * r_dist and stop > entry:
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


def step(last_candle):
    assert tc.PAPER_ONLY is True and tc.LIVE_EXECUTION_ENABLED is False
    db.set_state("bot_heartbeat_ts", str(time.time()))
    s = db.get_settings()
    cfg = tc.get_trading_config()
    pair = s["pair"]
    if not s["running"]:
        # Stopped: prevent new entries and safely preserve existing paper positions
        return

    active_strat = sreg.get_active_strategy()
    active_id = active_strat["id"]
    if active_id == "macd_15m":
        manage(s, breakeven_enabled=True, breakeven_sides=("LONG",))
    else:
        manage(s, breakeven_enabled=cfg["breakeven_enabled"])
    h1, h4 = candles(pair, "1h"), candles(pair, "4h")
    m15 = candles(pair, "15m", limit=400) if active_id == "macd_15m" else None

    # Enforce daily loss limit emergency policy (flatten open positions, halt entries until next UTC day)
    cur_prices = {pair: float(h1.close.iloc[-1])}
    for t in open_trades():
        if t["market"] not in cur_prices:
            cur_prices[t["market"]] = float(candles(t["market"], "1h").close.iloc[-1])
    if risk.daily_limit_hit(s, current_prices=cur_prices):
        for t in open_trades():
            close_trade(s, t, cur_prices[t["market"]], "daily_loss_limit")
        db.log_event("WARNING", "risk", "Daily loss limit breached: flattened open paper positions and halted entries until next UTC day.")
        return

    base_df = m15 if (active_id == "macd_15m" and m15 is not None) else h1
    cid = base_df.time.iloc[-2]
    state_cid_key = f"last_candle_id_{pair}"
    persisted_cid = db.get_state().get(state_cid_key)
    if last_candle.get(pair) == cid or (persisted_cid is not None and persisted_cid == str(cid)):
        last_candle[pair] = cid
        return
    last_candle[pair] = cid
    db.set_state(state_cid_key, str(cid))
    db.set_state("last_processed_candle_ts", str(time.time()))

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

    if sig == "NO_TRADE":
        log_signal(pair, sig, why, diag=diag, market_type=s["market_type"], status="LOGGED")
        return

    # Duplicate open position prevention on same instrument & direction
    if any(t["status"] == "OPEN" and t["market"] == pair and t["side"] == sig for t in all_trades):
        log_signal(pair, sig, f"{why} [blocked: duplicate open {sig} on {pair}]", diag=diag, market_type=s["market_type"], status="SKIPPED_DUPLICATE")
        db.log_event("WARNING", "risk", f"Blocked duplicate {sig} on {pair}: open {sig} position already exists.")
        return

    entry_df = m15_closed if (active_id == "macd_15m" and m15_closed is not None) else h1_closed
    entry = float(base_df.close.iloc[-2])
    rr_ratio = float(active_strat.get("rr_ratio", cfg["rr_ratio"]))
    stop, tp, dist = strategy.swing_stop_and_tp(entry_df, sig, entry, a, rr=rr_ratio)
    sizing_cfg = {
        **cfg,
        "paper_capital": float(s.get("futures_capital", cfg["paper_capital"])),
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
        return

    accounting.open_paper_trade(s, pair, s["market_type"], sig, entry, stop, qty, why, take_profit=tp)
    log_signal(pair, sig, why, diag=diag, market_type=s["market_type"], status="EXECUTED")


if __name__ == "__main__":
    db.init()
    last = {}
    db.log_event("INFO", "bot", "Bot process started (PAPER mode).")
    print("Bot started (PAPER mode). Use the dashboard to start/stop trading.")
    while True:
        try:
            step(last)
        except Exception as e:
            db.log_event("ERROR", "bot", str(e))
            print("error:", e)
        time.sleep(30)
