"""Paper-trading bot. Reads settings from the DB every loop; trades only while 'running' is on."""
import time
import db
import strategy
import risk
import market_data
import accounting

URL = market_data.URL


def candles(pair, interval, limit=300):
    return market_data.candles(pair, interval, limit=limit)


def open_trades():
    return db.get_trades(status="OPEN")


def close_trade(s, t, exit_price, reason):
    return accounting.close_paper_trade(s, t, exit_price, reason)


def manage(s):
    """Stop-loss + ATR trailing stop, each trade evaluated on its own pair's candles."""
    cache = {}
    for t in open_trades():
        h1 = cache.setdefault(t["market"], candles(t["market"], "1h"))
        cur = h1.iloc[-1]
        a = strategy.atr(h1.iloc[:-1]).iloc[-1]
        if t["side"] == "LONG":
            if cur.low <= t["stop"]:
                close_trade(s, t, t["stop"], "stop")
                continue
            new = cur.high - a * float(s["atr_trail_mult"])
            better = new > t["stop"]
        else:
            if cur.high >= t["stop"]:
                close_trade(s, t, t["stop"], "stop")
                continue
            new = cur.low + a * float(s["atr_trail_mult"])
            better = new < t["stop"]
        if better:
            with db.conn() as c:
                c.execute("UPDATE trades SET stop=? WHERE id=?", (float(new), t["id"]))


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
    db.set_state("bot_heartbeat_ts", str(time.time()))
    s = db.get_settings()
    pair = s["pair"]
    if not s["running"]:
        for t in open_trades():
            price = candles(t["market"], "1h").close.iloc[-1]
            close_trade(s, t, price, "manual stop")
        return

    manage(s)
    h1, h4 = candles(pair, "1h"), candles(pair, "4h")

    cid = h1.time.iloc[-2]
    if last_candle.get(pair) == cid:
        return
    last_candle[pair] = cid
    db.set_state("last_processed_candle_ts", str(time.time()))

    h1_closed = h1.iloc[:-1]
    h4_closed = h4.iloc[:-1]
    diag = market_data.analyze_signal(h4_closed, h1_closed, s)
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

    entry = float(h1.close.iloc[-2])
    qty, dist = risk.position_size(s, entry, a)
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

    stop = entry - dist if sig == "LONG" else entry + dist
    accounting.open_paper_trade(s, pair, s["market_type"], sig, entry, stop, qty, why)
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
