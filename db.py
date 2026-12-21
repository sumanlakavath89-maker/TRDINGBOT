"""Shared SQLite store: the dashboard writes settings, the bot reads them."""
import os
import sqlite3
import time

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bot.db")

DEFAULTS = {
    "running": "0",            # start/stop switch (always stopped by default)
    "capital": "10000",        # total paper capital (spot_capital + futures_capital)
    "spot_capital": "5000",    # paper spot account starting capital
    "futures_capital": "5000", # paper futures account starting capital
    "risk_pct": "0.5",         # % of capital risked per trade
    "daily_loss_pct": "5.0",   # stop trading for the day after this % loss
    "max_total_loss_pct": "10.0", # stop trading if total account equity drops by this % from initial capital
    "rr_ratio": "3.0",         # risk-to-reward ratio (e.g. 2.0, 3.0, 4.0)
    "fee_pct": "",             # unconfigured until verified from CoinDCX account or user
    "slippage_pct": "0.05",    # per side slippage assumption (%)
    "funding_rate_pct": "0.01",# per 8h futures funding rate assumption (%)
    "pair": "B-BTC_USDT",      # CoinDCX pair format
    "market_type": "futures",  # "spot" or "futures"
    "max_leverage": "3",
    "max_open_positions": "3",
    "max_exposure_pct": "100.0",
    "atr_stop_mult": "1.5",
    "atr_trail_mult": "2.0",
    "adx_min": "20",
    "vol_mult": "1.2",
    "refresh_interval": "30",
}

STRING_SETTINGS = {"pair", "market_type"}


def conn():
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    return c


def _ensure_columns(c, table, columns):
    existing = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
    for col, col_def in columns.items():
        if col not in existing:
            c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}")


def init():
    with conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS trades(
            id INTEGER PRIMARY KEY AUTOINCREMENT, opened_at REAL, closed_at REAL,
            market TEXT, market_type TEXT, side TEXT, entry REAL, stop REAL,
            qty REAL, exit REAL, pnl REAL, fees REAL, status TEXT, reason TEXT);
        CREATE TABLE IF NOT EXISTS signals(
            ts REAL, market TEXT, signal TEXT, note TEXT);
        CREATE TABLE IF NOT EXISTS system_logs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts REAL, level TEXT, component TEXT, message TEXT);
        CREATE TABLE IF NOT EXISTS system_state(
            key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS daily_capital_snapshots(
            ist_date TEXT PRIMARY KEY,
            starting_capital REAL NOT NULL,
            realized_pnl REAL NOT NULL DEFAULT 0.0,
            fees REAL NOT NULL DEFAULT 0.0,
            slippage REAL NOT NULL DEFAULT 0.0,
            funding REAL NOT NULL DEFAULT 0.0,
            unrealized_pnl REAL NOT NULL DEFAULT 0.0,
            closing_equity REAL NOT NULL,
            finalized INTEGER NOT NULL DEFAULT 0,
            updated_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS processed_candles(
            strategy_id TEXT NOT NULL,
            market TEXT NOT NULL,
            timeframe TEXT NOT NULL,
            candle_ts REAL NOT NULL,
            signal TEXT,
            status TEXT,
            processed_at REAL NOT NULL,
            PRIMARY KEY (strategy_id, market, timeframe, candle_ts)
        );
        CREATE TABLE IF NOT EXISTS paper_orders(
            order_id TEXT PRIMARY KEY,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL,
            strategy_id TEXT,
            market TEXT NOT NULL,
            market_type TEXT NOT NULL,
            side TEXT NOT NULL,
            requested_qty REAL NOT NULL,
            executed_qty REAL NOT NULL DEFAULT 0.0,
            signal_price REAL NOT NULL,
            avg_fill_price REAL,
            stop REAL NOT NULL,
            take_profit REAL,
            signal_ts REAL,
            status TEXT NOT NULL,
            trade_id INTEGER,
            reject_reason TEXT,
            note TEXT
        );
        CREATE TABLE IF NOT EXISTS paper_executions(
            exec_id TEXT PRIMARY KEY,
            order_id TEXT NOT NULL,
            executed_at REAL NOT NULL,
            candle_ts REAL,
            fill_qty REAL NOT NULL,
            fill_price REAL NOT NULL,
            fee REAL NOT NULL,
            slippage REAL NOT NULL,
            status TEXT NOT NULL
        );
        """)
        _ensure_columns(c, "trades", {
            "initial_stop": "REAL",
            "take_profit": "REAL",
            "entry_fee": "REAL DEFAULT 0.0",
            "exit_fee": "REAL DEFAULT 0.0",
            "slippage": "REAL DEFAULT 0.0",
            "funding": "REAL DEFAULT 0.0",
            "tds": "REAL DEFAULT 0.0",
            "leverage": "REAL DEFAULT 1.0",
            "margin_used": "REAL DEFAULT 0.0",
            "signal_note": "TEXT",
        })
        _ensure_columns(c, "signals", {
            "market_type": "TEXT",
            "trend_4h": "TEXT",
            "entry_cond": "TEXT",
            "ema_alignment": "TEXT",
            "adx_val": "REAL",
            "atr_val": "REAL",
            "entry_ref": "REAL",
            "stop_ref": "REAL",
            "status": "TEXT DEFAULT 'LOGGED'",
        })
        for k, v in DEFAULTS.items():
            c.execute("INSERT OR IGNORE INTO settings VALUES(?,?)", (k, v))


def get_settings():
    with conn() as c:
        raw = {r["key"]: r["value"] for r in c.execute("SELECT * FROM settings")}
    s = {}
    for k, v in raw.items():
        if k in STRING_SETTINGS:
            s[k] = v
        else:
            try:
                s[k] = float(v)
            except (TypeError, ValueError):
                s[k] = v
    for k, v in DEFAULTS.items():
        if k not in s:
            s[k] = v if k in STRING_SETTINGS else float(v)
    s["running"] = bool(int(float(s.get("running", 0))))
    return s


def set_setting(key, value):
    with conn() as c:
        c.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (key, str(value)))


def validate_settings(cfg):
    errors = []
    spot_cap = float(cfg.get("spot_capital", 0))
    fut_cap = float(cfg.get("futures_capital", 0))
    if spot_cap < 0 or fut_cap < 0:
        errors.append("Spot and Futures capital cannot be negative.")
    if spot_cap + fut_cap <= 0:
        errors.append("Total starting capital (Spot + Futures) must be greater than 0.")
    risk_pct = float(cfg.get("risk_pct", 0))
    if not (0.05 <= risk_pct <= 10.0):
        errors.append("Risk per trade must be between 0.05% and 10.0%.")
    daily_loss = float(cfg.get("daily_loss_pct", 0))
    if not (0.1 <= daily_loss <= 50.0):
        errors.append("Daily loss limit must be between 0.1% and 50.0%.")
    raw_fee = cfg.get("fee_pct", "")
    if raw_fee not in ("", None):
        fee_pct = float(raw_fee)
        if not (0.0 <= fee_pct <= 5.0):
            errors.append("Fee per side must be between 0.0% and 5.0%.")
    slip_pct = float(cfg.get("slippage_pct", 0))
    if not (0.0 <= slip_pct <= 5.0):
        errors.append("Slippage assumption must be between 0.0% and 5.0%.")
    fund_pct = float(cfg.get("funding_rate_pct", 0))
    if not (-1.0 <= fund_pct <= 1.0):
        errors.append("Funding rate assumption must be between -1.0% and 1.0%.")
    lev = float(cfg.get("max_leverage", 1))
    if not (1.0 <= lev <= 50.0):
        errors.append("Max leverage must be between 1x and 50x.")
    max_pos = int(float(cfg.get("max_open_positions", 1)))
    if not (1 <= max_pos <= 50):
        errors.append("Max open positions must be between 1 and 50.")
    max_exp = float(cfg.get("max_exposure_pct", 100))
    if not (10.0 <= max_exp <= 1000.0):
        errors.append("Max account exposure must be between 10% and 1000%.")
    stop_m = float(cfg.get("atr_stop_mult", 1.5))
    if not (0.2 <= stop_m <= 10.0):
        errors.append("ATR stop multiplier must be between 0.2 and 10.0.")
    trail_m = float(cfg.get("atr_trail_mult", 2.0))
    if not (0.2 <= trail_m <= 10.0):
        errors.append("ATR trailing multiplier must be between 0.2 and 10.0.")
    pair = str(cfg.get("pair", "")).strip()
    if not pair or "_" not in pair:
        errors.append("Trading pair must be a valid CoinDCX pair (e.g., B-BTC_USDT).")
    mtype = str(cfg.get("market_type", "")).lower()
    if mtype not in ("spot", "futures"):
        errors.append("Market type must be 'spot' or 'futures'.")
    refresh = int(float(cfg.get("refresh_interval", 30)))
    if not (5 <= refresh <= 3600):
        errors.append("Refresh interval must be between 5 and 3600 seconds.")
    return len(errors) == 0, errors


def reset_settings_to_defaults():
    with conn() as c:
        for k, v in DEFAULTS.items():
            c.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (k, v))


def get_trades(status=None, market_type=None, market=None, side=None, limit=None):
    query = "SELECT * FROM trades WHERE 1=1"
    params = []
    if status:
        query += " AND status=?"
        params.append(status)
    if market_type:
        query += " AND market_type=?"
        params.append(market_type)
    if market:
        query += " AND market=?"
        params.append(market)
    if side:
        query += " AND side=?"
        params.append(side)
    query += " ORDER BY id DESC"
    if limit:
        query += " LIMIT ?"
        params.append(int(limit))
    with conn() as c:
        return [dict(r) for r in c.execute(query, params)]


def get_trade_by_id(trade_id):
    with conn() as c:
        row = c.execute("SELECT * FROM trades WHERE id=?", (int(trade_id),)).fetchone()
        return dict(row) if row else None


def get_signals(limit=200, market=None, signal=None):
    query = "SELECT rowid AS id, * FROM signals WHERE 1=1"
    params = []
    if market:
        query += " AND market=?"
        params.append(market)
    if signal:
        query += " AND signal=?"
        params.append(signal)
    query += " ORDER BY ts DESC LIMIT ?"
    params.append(int(limit))
    with conn() as c:
        return [dict(r) for r in c.execute(query, params)]


def log_event(level, component, message):
    try:
        with conn() as c:
            c.execute(
                "INSERT INTO system_logs(ts, level, component, message) VALUES(?,?,?,?)",
                (time.time(), str(level).upper(), str(component), str(message)),
            )
    except Exception:
        pass


def get_logs(level=None, limit=300):
    query = "SELECT * FROM system_logs WHERE 1=1"
    params = []
    if level and level != "ALL":
        query += " AND level=?"
        params.append(level.upper())
    query += " ORDER BY id DESC LIMIT ?"
    params.append(int(limit))
    with conn() as c:
        return [dict(r) for r in c.execute(query, params)]


def set_state(key, value, conn=None):
    if conn is not None:
        conn.execute("INSERT OR REPLACE INTO system_state VALUES(?,?)", (str(key), str(value)))
        return
    try:
        with globals()["conn"]() as c:
            c.execute("INSERT OR REPLACE INTO system_state VALUES(?,?)", (str(key), str(value)))
    except Exception:
        pass


def get_state():
    try:
        with conn() as c:
            return {r["key"]: r["value"] for r in c.execute("SELECT * FROM system_state")}
    except sqlite3.OperationalError:
        return {}


def get_daily_snapshots(limit=90, raise_on_error=False):
    try:
        with conn() as c:
            rows = c.execute(
                "SELECT * FROM daily_capital_snapshots ORDER BY ist_date DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
            return [dict(r) for r in rows]
    except sqlite3.OperationalError:
        if raise_on_error:
            raise
        return []


def upsert_daily_snapshot(
    ist_date,
    starting_capital,
    realized_pnl,
    fees,
    slippage,
    funding,
    unrealized_pnl,
    closing_equity,
    finalized,
    updated_at,
    conn=None,
):
    sql = """INSERT OR REPLACE INTO daily_capital_snapshots(
                ist_date, starting_capital, realized_pnl, fees, slippage, funding,
                unrealized_pnl, closing_equity, finalized, updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?)"""
    params = (
        str(ist_date),
        float(starting_capital),
        float(realized_pnl),
        float(fees),
        float(slippage),
        float(funding),
        float(unrealized_pnl),
        float(closing_equity),
        int(finalized),
        float(updated_at),
    )
    if conn is not None:
        conn.execute(sql, params)
    else:
        with globals()["conn"]() as c:
            c.execute(sql, params)


def is_candle_processed(strategy_id, market, timeframe, candle_ts):
    try:
        with conn() as c:
            row = c.execute(
                """SELECT 1 FROM processed_candles
                   WHERE strategy_id=? AND market=? AND timeframe=? AND candle_ts=?""",
                (str(strategy_id), str(market), str(timeframe), float(candle_ts)),
            ).fetchone()
            return row is not None
    except sqlite3.OperationalError:
        return False


def record_processed_candle(strategy_id, market, timeframe, candle_ts, signal, status):
    now_ts = time.time()
    state_key = f"last_candle_id_{market}_{strategy_id}_{timeframe}"
    with conn() as c:
        c.execute(
            """INSERT OR IGNORE INTO processed_candles(
                strategy_id, market, timeframe, candle_ts, signal, status, processed_at
            ) VALUES(?,?,?,?,?,?,?)""",
            (str(strategy_id), str(market), str(timeframe), float(candle_ts), str(signal), str(status), now_ts),
        )
        c.execute("INSERT OR REPLACE INTO system_state VALUES(?,?)", (state_key, str(float(candle_ts))))
        c.execute("INSERT OR REPLACE INTO system_state VALUES(?,?)", ("last_processed_candle_ts", str(now_ts)))


def create_paper_order(
    order_id, strategy_id, market, market_type, side, requested_qty,
    signal_price, stop, take_profit, signal_ts, status, reject_reason=None, note="", conn=None,
):
    now_ts = time.time()
    sql = """INSERT INTO paper_orders(
                order_id, created_at, updated_at, strategy_id, market, market_type,
                side, requested_qty, executed_qty, signal_price, avg_fill_price,
                stop, take_profit, signal_ts, status, trade_id, reject_reason, note
            ) VALUES(?,?,?,?,?,?,?,?,0.0,?,NULL,?,?,?,?,NULL,?,?)"""
    params = (
        str(order_id), now_ts, now_ts, str(strategy_id), str(market), str(market_type),
        str(side), float(requested_qty), float(signal_price), float(stop),
        float(take_profit) if take_profit is not None else None,
        float(signal_ts) if signal_ts is not None else None,
        str(status), reject_reason, str(note or ""),
    )
    if conn is not None:
        conn.execute(sql, params)
    else:
        with globals()["conn"]() as c:
            c.execute(sql, params)


def get_paper_order(order_id):
    with conn() as c:
        row = c.execute("SELECT * FROM paper_orders WHERE order_id=?", (str(order_id),)).fetchone()
        return dict(row) if row else None


def get_paper_orders(limit=200):
    with conn() as c:
        rows = c.execute("SELECT * FROM paper_orders ORDER BY created_at DESC LIMIT ?", (int(limit),)).fetchall()
        return [dict(r) for r in rows]


def update_paper_order(order_id, conn=None, **fields):
    if not fields:
        return
    fields["updated_at"] = time.time()
    sets = ", ".join(f"{k}=?" for k in fields)
    vals = list(fields.values()) + [str(order_id)]
    sql = f"UPDATE paper_orders SET {sets} WHERE order_id=?"
    if conn is not None:
        conn.execute(sql, vals)
    else:
        with globals()["conn"]() as c:
            c.execute(sql, vals)


def record_paper_execution(exec_id, order_id, candle_ts, fill_qty, fill_price, fee, slippage, status, conn=None):
    now_ts = time.time()
    sql = """INSERT OR IGNORE INTO paper_executions(
                exec_id, order_id, executed_at, candle_ts, fill_qty, fill_price, fee, slippage, status
            ) VALUES(?,?,?,?,?,?,?,?,?)"""
    params = (
        str(exec_id), str(order_id), now_ts,
        float(candle_ts) if candle_ts is not None else None,
        float(fill_qty), float(fill_price), float(fee), float(slippage), str(status),
    )
    if conn is not None:
        conn.execute(sql, params)
    else:
        with globals()["conn"]() as c:
            c.execute(sql, params)


def get_paper_executions(order_id=None):
    with conn() as c:
        if order_id is not None:
            rows = c.execute("SELECT * FROM paper_executions WHERE order_id=? ORDER BY executed_at ASC", (str(order_id),)).fetchall()
        else:
            rows = c.execute("SELECT * FROM paper_executions ORDER BY executed_at DESC").fetchall()
        return [dict(r) for r in rows]
