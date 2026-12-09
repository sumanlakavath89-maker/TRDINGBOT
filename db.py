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


def set_state(key, value):
    try:
        with conn() as c:
            c.execute("INSERT OR REPLACE INTO system_state VALUES(?,?)", (str(key), str(value)))
    except Exception:
        pass


def get_state():
    try:
        with conn() as c:
            return {r["key"]: r["value"] for r in c.execute("SELECT * FROM system_state")}
    except sqlite3.OperationalError:
        return {}
