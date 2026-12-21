"""Trading Configuration, Fixed Strategy Lock (Model B LONG + Original S4.4 SHORT), and Paper Bot Controls."""
import hashlib
import hmac
import json
import math
import os
import time
import requests
from dotenv import load_dotenv

load_dotenv(override=False)

import db
import market_data
import strategy

PAPER_ONLY = True
LIVE_EXECUTION_ENABLED = False

FIXED_LONG_STRATEGY = "Model B"
FIXED_SHORT_STRATEGY = "Original S4.4"
ALLOWED_LONG_STRATEGIES = {FIXED_LONG_STRATEGY}
ALLOWED_SHORT_STRATEGIES = {FIXED_SHORT_STRATEGY}

ACTIVE_STRATEGY_INFO = [
    {"name": "S4 — Model B LONG + Original S4.4 SHORT", "file": "strategy.py", "status": "ACTIVE (Locked)"},
]

TRADING_CONFIG_DEFAULTS = {
    "paper_capital": 10000.0,
    "risk_pct": 0.5,
    "rr_ratio": 3.0,
    "daily_loss_pct": 5.0,
    "max_total_loss_pct": 10.0,
    "market_type": "futures",
    "execution_mode": "Paper Trading",
    "long_strategy": FIXED_LONG_STRATEGY,
    "short_strategy": FIXED_SHORT_STRATEGY,
    "breakeven_enabled": False,
    "pair": "B-BTC_USDT",
    "fee_pct": 0.059,
    "slippage_pct": 0.05,
    "funding_rate_pct": 0.01,
    "max_leverage": 3.0,
}

STATE_KEY = "trading_config_json"


def get_trading_config() -> dict:
    raw = db.get_state().get(STATE_KEY)
    cfg = dict(TRADING_CONFIG_DEFAULTS)
    if raw:
        try:
            loaded = json.loads(raw)
            if isinstance(loaded, dict):
                cfg.update(loaded)
        except Exception:
            pass
    # Always enforce fixed strategy & paper-only lock
    cfg["long_strategy"] = FIXED_LONG_STRATEGY
    cfg["short_strategy"] = FIXED_SHORT_STRATEGY
    cfg["execution_mode"] = "Paper Trading"
    cfg["breakeven_enabled"] = False
    return cfg


def validate_strategy_selection(long_strategy: str, short_strategy: str) -> tuple[bool, list[str]]:
    errs = []
    if long_strategy not in ALLOWED_LONG_STRATEGIES:
        errs.append(f"Unsupported LONG strategy '{long_strategy}'. Only '{FIXED_LONG_STRATEGY}' is permitted.")
    if short_strategy not in ALLOWED_SHORT_STRATEGIES:
        errs.append(f"Unsupported SHORT strategy '{short_strategy}'. Only '{FIXED_SHORT_STRATEGY}' is permitted.")
    return len(errs) == 0, errs


def validate_trading_config(cfg: dict) -> tuple[bool, list[str]]:
    errs = []
    cap = float(cfg.get("paper_capital", 0.0))
    if cap <= 0 or cap > 10_000_000.0:
        errs.append("Starting paper capital must be between 1 and 10,000,000 USDT.")

    risk_pct = float(cfg.get("risk_pct", 0.0))
    if not (0.05 <= risk_pct <= 5.0):
        errs.append("Risk per trade must be between 0.05% and 5.0%.")

    rr = float(cfg.get("rr_ratio", 0.0))
    if not (1.0 <= rr <= 10.0):
        errs.append("Risk-to-reward ratio must be between 1:1 (1.0) and 1:10 (10.0).")

    daily_loss = float(cfg.get("daily_loss_pct", 0.0))
    if not (0.5 <= daily_loss <= 25.0):
        errs.append("Daily maximum loss must be between 0.5% and 25.0%.")

    max_total_loss = float(cfg.get("max_total_loss_pct", 10.0))
    if not (1.0 <= max_total_loss <= 50.0):
        errs.append("Maximum total account loss must be between 1.0% and 50.0%.")
    elif max_total_loss < daily_loss:
        errs.append("Maximum total account loss cannot be less than daily maximum loss.")

    mtype = str(cfg.get("market_type", "")).lower()
    if mtype != "futures":
        errs.append("Market must be 'futures' for the fixed Model B + Original S4.4 strategy.")

    if str(cfg.get("execution_mode", "")) != "Paper Trading":
        errs.append("Execution mode must be 'Paper Trading' (PAPER_ONLY=True).")

    if bool(cfg.get("breakeven_enabled", False)) is not False:
        errs.append("Breakeven must remain Disabled for the fixed 1:3 RR strategy.")

    ok_s, s_errs = validate_strategy_selection(
        str(cfg.get("long_strategy", "")), str(cfg.get("short_strategy", ""))
    )
    errs.extend(s_errs)
    return len(errs) == 0, errs


def save_trading_config(cfg: dict) -> tuple[bool, list[str]]:
    """Validate and persist configuration to DB WITHOUT starting the bot or resetting compounded history."""
    ok, errs = validate_trading_config(cfg)
    if not ok:
        return False, errs

    has_history = bool(db.get_trades()) or any(
        int(r.get("finalized") or 0) == 1 for r in db.get_daily_snapshots(limit=10)
    )
    persisted_cfg = dict(cfg)
    if has_history:
        # Never reset initial capital baseline when existing trades/compounded history exist
        s_cur = db.get_settings()
        orig_fut = float(s_cur.get("futures_capital") or 0.0)
        if orig_fut > 0:
            persisted_cfg["paper_capital"] = orig_fut

    db.set_state(STATE_KEY, json.dumps(persisted_cfg))
    if not has_history:
        db.set_setting("futures_capital", float(persisted_cfg["paper_capital"]))
        db.set_setting("spot_capital", 0.0)
        db.set_setting("capital", float(persisted_cfg["paper_capital"]))
    db.set_setting("rr_ratio", float(persisted_cfg["rr_ratio"]))
    db.set_setting("risk_pct", float(persisted_cfg["risk_pct"]))
    db.set_setting("daily_loss_pct", float(persisted_cfg["daily_loss_pct"]))
    db.set_setting("max_total_loss_pct", float(persisted_cfg.get("max_total_loss_pct", 10.0)))
    db.set_setting("market_type", "futures")
    db.set_setting("pair", str(persisted_cfg.get("pair", "B-BTC_USDT")))
    db.set_setting("fee_pct", float(persisted_cfg.get("fee_pct", 0.059)))
    db.set_setting("slippage_pct", float(persisted_cfg.get("slippage_pct", 0.05)))
    db.set_setting("funding_rate_pct", float(persisted_cfg.get("funding_rate_pct", 0.01)))
    db.set_setting("max_leverage", float(persisted_cfg.get("max_leverage", 3.0)))
    # Saving configuration MUST NOT auto-start the bot
    db.log_event(
        "INFO",
        "trading_config",
        f"Saved paper trading config (capital={persisted_cfg['paper_capital']}, rr=1:{persisted_cfg['rr_ratio']}, "
        f"daily_loss={persisted_cfg['daily_loss_pct']}%, max_total_loss={persisted_cfg.get('max_total_loss_pct', 10.0)}%, "
        f"risk={persisted_cfg['risk_pct']}%). Bot unchanged.",
    )
    return True, []


def calculate_planned_risk_and_sizing(cfg: dict, entry_price: float, stop_price: float, expected_funding_intervals: int = 1) -> dict:
    """Size quantity from entry, stop distance, fees, slippage, and funding so total risk <= planned risk."""
    cap = float(cfg.get("paper_capital", 10000.0))
    risk_pct = min(float(cfg.get("risk_pct", 0.5)), 0.5)
    daily_loss_pct = float(cfg.get("daily_loss_pct", 5.0))
    planned_risk = max(0.0, cap * risk_pct / 100.0)
    daily_loss_limit = max(0.0, cap * daily_loss_pct / 100.0)

    if (
        cap <= 0
        or entry_price is None
        or stop_price is None
        or not (math.isfinite(float(entry_price)) and math.isfinite(float(stop_price)))
    ):
        return {"ok": False, "error": "Capital, entry price, and stop-loss must be valid finite numbers.", "planned_risk_usdt": planned_risk, "daily_loss_limit_usdt": daily_loss_limit, "qty": 0.0}

    entry_f = float(entry_price)
    stop_f = float(stop_price)
    stop_dist = abs(entry_f - stop_f)
    if entry_f <= 0 or stop_f <= 0 or stop_dist <= 0:
        return {"ok": False, "error": "Entry price, stop price, and stop distance must be positive.", "planned_risk_usdt": planned_risk, "daily_loss_limit_usdt": daily_loss_limit, "qty": 0.0}
    if stop_dist / entry_f > 0.50:
        return {"ok": False, "error": "Stop distance exceeds 50% of entry price; trade rejected.", "planned_risk_usdt": planned_risk, "daily_loss_limit_usdt": daily_loss_limit, "qty": 0.0}

    fee_rate = max(0.0, float(cfg.get("fee_pct", 0.059))) / 100.0
    slip_rate = max(0.0, float(cfg.get("slippage_pct", 0.05))) / 100.0
    fund_rate = max(0.0, float(cfg.get("funding_rate_pct", 0.01)) / 100.0) * max(0, int(expected_funding_intervals))
    charge_rate = fee_rate + slip_rate

    loss_per_unit = stop_dist + (entry_f + stop_f) * charge_rate + entry_f * fund_rate
    lev = min(max(1.0, float(cfg.get("max_leverage", 3.0))), 3.0)
    raw_qty = planned_risk / loss_per_unit if loss_per_unit > 0 else 0.0
    max_qty_lev = (cap * lev) / entry_f
    qty = min(raw_qty, max_qty_lev)

    min_qty = float(cfg.get("min_qty", 1e-5))
    min_notional = float(cfg.get("min_notional_usdt", 1.0))
    notional = qty * entry_f
    if qty < min_qty or notional < min_notional:
        return {
            "ok": False,
            "error": f"Position size below minimum precision/notional (qty={qty:.8f}, notional={notional:.4f} USDT).",
            "planned_risk_usdt": round(planned_risk, 2),
            "daily_loss_limit_usdt": round(daily_loss_limit, 2),
            "qty": 0.0,
            "notional_usdt": round(notional, 4),
        }

    est_fees = (entry_f + stop_f) * qty * fee_rate
    est_slip = (entry_f + stop_f) * qty * slip_rate
    est_funding = notional * fund_rate
    total_est_risk = stop_dist * qty + est_fees + est_slip + est_funding

    return {
        "ok": total_est_risk <= planned_risk + 1e-6 and qty > 0,
        "planned_risk_usdt": round(planned_risk, 2),
        "daily_loss_limit_usdt": round(daily_loss_limit, 2),
        "qty": qty,
        "notional_usdt": round(notional, 2),
        "required_margin_usdt": round(notional / lev, 2),
        "stop_dist": round(stop_dist, 2),
        "est_fees_usdt": round(est_fees, 2),
        "est_slippage_usdt": round(est_slip, 2),
        "est_funding_usdt": round(est_funding, 2),
        "total_estimated_risk_usdt": round(total_est_risk, 2),
    }


def credentials_configured() -> dict:
    """Detect whether CoinDCX API key & secret are configured without exposing values."""
    load_dotenv(override=False)
    key_present = bool(os.getenv("COINDCX_API_KEY", "").strip())
    sec_present = bool(os.getenv("COINDCX_API_SECRET", "").strip())
    return {
        "api_key_configured": key_present,
        "api_secret_configured": sec_present,
        "both_configured": key_present and sec_present,
    }


def check_coindcx_connection(pair: str = "B-BTC_USDT") -> dict:
    """Validate public CoinDCX market-data connectivity & env var credential presence without exposing secrets."""
    cred = credentials_configured()
    try:
        df = market_data.candles(pair, "1h", limit=50)
        stale, age_sec = market_data.is_data_stale(df, "1h")
        last_close = float(df["close"].iloc[-1]) if not df.empty else None
        return {
            "market_data_ok": not df.empty and not stale,
            "stale": stale,
            "age_sec": age_sec,
            "last_close": last_close,
            "env_credentials_configured": cred["both_configured"],
            "paper_only": PAPER_ONLY,
            "live_execution_enabled": LIVE_EXECUTION_ENABLED,
            "error": None,
        }
    except Exception as exc:
        return {
            "market_data_ok": False,
            "stale": True,
            "age_sec": None,
            "last_close": None,
            "env_credentials_configured": cred["both_configured"],
            "paper_only": PAPER_ONLY,
            "live_execution_enabled": LIVE_EXECUTION_ENABLED,
            "error": str(exc),
        }


_READONLY_AUTH_ENDPOINTS = {
    "/exchange/v1/users/info",
    "/exchange/v1/users/balances",
}


def _signed_coindcx_post(endpoint_path: str, timeout: int = 10) -> dict:
    """Execute a read-only HMAC-SHA256 signed POST request to CoinDCX.
    Never places/modifies/cancels orders and never exposes keys, secrets, or signatures.
    """
    assert PAPER_ONLY is True and LIVE_EXECUTION_ENABLED is False
    if endpoint_path not in _READONLY_AUTH_ENDPOINTS:
        raise ValueError(f"Endpoint '{endpoint_path}' is not an allowed read-only account endpoint.")

    load_dotenv(override=False)
    key = os.getenv("COINDCX_API_KEY", "").strip()
    secret = os.getenv("COINDCX_API_SECRET", "").strip()
    endpoint_label = f"POST {endpoint_path}"

    if not key or not secret:
        return {
            "ok": False,
            "configured": False,
            "status": "NOT_CONFIGURED",
            "endpoint": endpoint_label,
            "data": None,
            "paper_only": PAPER_ONLY,
            "live_execution_enabled": LIVE_EXECUTION_ENABLED,
            "error": "COINDCX_API_KEY and COINDCX_API_SECRET are not configured.",
        }

    sig = ""
    try:
        body = {"timestamp": int(time.time() * 1000)}
        payload = json.dumps(body, separators=(",", ":"))
        sig = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
        headers = {
            "Content-Type": "application/json",
            "X-AUTH-APIKEY": key,
            "X-AUTH-SIGNATURE": sig,
        }
        resp = requests.post(f"https://api.coindcx.com{endpoint_path}", data=payload, headers=headers, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
        return {
            "ok": True,
            "configured": True,
            "status": "CONNECTED",
            "endpoint": endpoint_label,
            "data": data,
            "paper_only": PAPER_ONLY,
            "live_execution_enabled": LIVE_EXECUTION_ENABLED,
            "error": None,
        }
    except Exception as exc:
        err_msg = str(exc)
        for sensitive in (key, secret, sig):
            if sensitive:
                err_msg = err_msg.replace(sensitive, "***")
        return {
            "ok": False,
            "configured": True,
            "status": "AUTH_ERROR",
            "endpoint": endpoint_label,
            "data": None,
            "paper_only": PAPER_ONLY,
            "live_execution_enabled": LIVE_EXECUTION_ENABLED,
            "error": err_msg,
        }


def check_coindcx_authenticated_connection(timeout: int = 10) -> dict:
    """Verify read-only CoinDCX authenticated account connectivity using POST /exchange/v1/users/info."""
    res = _signed_coindcx_post("/exchange/v1/users/info", timeout=timeout)
    if not res["ok"]:
        return {
            "configured": res["configured"],
            "authenticated_ok": False,
            "status": res["status"],
            "endpoint": res["endpoint"],
            "paper_only": PAPER_ONLY,
            "live_execution_enabled": LIVE_EXECUTION_ENABLED,
            "error": res["error"],
        }
    data = res["data"]
    is_dict = isinstance(data, dict)
    return {
        "configured": True,
        "authenticated_ok": is_dict,
        "status": "CONNECTED" if is_dict else "MALFORMED_RESPONSE",
        "endpoint": res["endpoint"],
        "paper_only": PAPER_ONLY,
        "live_execution_enabled": LIVE_EXECUTION_ENABLED,
        "error": None if is_dict else "Unexpected non-JSON-object response.",
    }


def fetch_coindcx_balances(timeout: int = 10, include_zero: bool = False) -> dict:
    """Retrieve read-only CoinDCX account balances via POST /exchange/v1/users/balances.
    Does not store balances in bot.db and keeps actual balances separate from paper-trading capital.
    """
    res = _signed_coindcx_post("/exchange/v1/users/balances", timeout=timeout)
    if not res["ok"]:
        return {
            "ok": False,
            "configured": res["configured"],
            "status": res["status"],
            "endpoint": res["endpoint"],
            "source": "CoinDCX Read-Only Account API",
            "balances": [],
            "total_assets": 0,
            "non_zero_assets": 0,
            "paper_only": PAPER_ONLY,
            "live_execution_enabled": LIVE_EXECUTION_ENABLED,
            "error": res["error"],
        }

    raw = res["data"]
    if not isinstance(raw, list):
        return {
            "ok": False,
            "configured": True,
            "status": "MALFORMED_RESPONSE",
            "endpoint": res["endpoint"],
            "source": "CoinDCX Read-Only Account API",
            "balances": [],
            "total_assets": 0,
            "non_zero_assets": 0,
            "paper_only": PAPER_ONLY,
            "live_execution_enabled": LIVE_EXECUTION_ENABLED,
            "error": "Expected a JSON list of balances from CoinDCX.",
        }

    if len(raw) == 0:
        return {
            "ok": True,
            "configured": True,
            "status": "EMPTY_RESPONSE",
            "endpoint": res["endpoint"],
            "source": "CoinDCX Read-Only Account API",
            "balances": [],
            "total_assets": 0,
            "non_zero_assets": 0,
            "paper_only": PAPER_ONLY,
            "live_execution_enabled": LIVE_EXECUTION_ENABLED,
            "error": None,
        }

    parsed = []
    non_zero = 0
    for item in raw:
        if not isinstance(item, dict):
            return {
                "ok": False,
                "configured": True,
                "status": "MALFORMED_RESPONSE",
                "endpoint": res["endpoint"],
                "source": "CoinDCX Read-Only Account API",
                "balances": [],
                "total_assets": 0,
                "non_zero_assets": 0,
                "paper_only": PAPER_ONLY,
                "live_execution_enabled": LIVE_EXECUTION_ENABLED,
                "error": "Malformed balance entry in CoinDCX response.",
            }
        currency = str(item.get("currency", "")).strip()
        if not currency:
            continue
        try:
            avail = float(item.get("balance", 0.0) or 0.0)
            locked = float(item.get("locked_balance", 0.0) or 0.0)
        except (TypeError, ValueError):
            return {
                "ok": False,
                "configured": True,
                "status": "MALFORMED_RESPONSE",
                "endpoint": res["endpoint"],
                "source": "CoinDCX Read-Only Account API",
                "balances": [],
                "total_assets": 0,
                "non_zero_assets": 0,
                "paper_only": PAPER_ONLY,
                "live_execution_enabled": LIVE_EXECUTION_ENABLED,
                "error": f"Non-numeric balance field for currency '{currency}'.",
            }
        total = avail + locked
        if total > 0:
            non_zero += 1
        if include_zero or total > 0:
            parsed.append({
                "asset": currency,
                "currency": currency,
                "available_balance": avail,
                "locked_balance": locked,
                "total_balance": total,
            })

    parsed.sort(key=lambda r: (-r["total_balance"], r["currency"]))
    return {
        "ok": True,
        "configured": True,
        "status": "CONNECTED",
        "endpoint": res["endpoint"],
        "source": "CoinDCX Read-Only Account API",
        "balances": parsed,
        "total_assets": len(raw),
        "non_zero_assets": non_zero,
        "paper_only": PAPER_ONLY,
        "live_execution_enabled": LIVE_EXECUTION_ENABLED,
        "error": None,
    }


def start_paper_bot(cfg: dict, confirmed: bool, market_connected: bool) -> tuple[bool, str]:
    assert PAPER_ONLY is True and LIVE_EXECUTION_ENABLED is False
    if not confirmed:
        return False, "Explicit user confirmation is required before starting the Paper Bot."
    ok, errs = validate_trading_config(cfg)
    if not ok:
        return False, "; ".join(errs)
    if not market_connected:
        return False, "Cannot start Paper Bot: CoinDCX market-data connection is unavailable or stale."
    save_trading_config(cfg)
    db.set_setting("running", 1)
    db.log_event("INFO", "trading_config", "Paper Bot started after explicit user confirmation (PAPER_ONLY=True).")
    return True, "Paper Bot started in PAPER TRADING mode."


def stop_paper_bot() -> tuple[bool, str]:
    db.set_setting("running", 0)
    db.log_event("WARNING", "trading_config", "Paper Bot stopped by user (historical trades and capital preserved).")
    return True, "Paper Bot stopped. Historical records and paper account balance preserved."


def evaluate_fixed_strategy(h4_closed, h1_closed, adx_min: float = 20.0, vol_mult: float = 1.2) -> dict:
    """Evaluate ONLY Model B LONG and Original S4.4 SHORT on closed 4H/1H candles."""
    if len(h4_closed) < 210 or len(h1_closed) < 60:
        return {"signal": "NO_TRADE", "atr_val": None, "reason": "Insufficient closed candles for Model B / S4.4"}

    c4 = h4_closed["close"]
    e50_4 = float(strategy.ema(c4, 50).iloc[-1])
    e200_4 = float(strategy.ema(c4, 200).iloc[-1])
    p4 = float(c4.iloc[-1])
    h4_sep_pct = (e50_4 - e200_4) / e200_4 * 100.0 if e200_4 > 0 else 0.0

    if p4 > e50_4 and p4 > e200_4 and e50_4 > e200_4:
        regime = "Bullish"
    elif p4 < e50_4 and p4 < e200_4 and e50_4 < e200_4:
        regime = "Bearish"
    else:
        return {"signal": "NO_TRADE", "atr_val": None, "reason": "Sideways 4H regime (no trades)"}

    e20 = strategy.ema(h1_closed["close"], 20)
    e50 = strategy.ema(h1_closed["close"], 50)
    a14 = float(strategy.atr(h1_closed, 14).iloc[-1])
    adx_s = strategy.adx(h1_closed, 14)
    adx_now = float(adx_s.iloc[-1])
    adx_slope = adx_now - float(adx_s.iloc[-4])
    if not (adx_now > adx_min):
        return {"signal": "NO_TRADE", "atr_val": a14, "reason": f"ADX {adx_now:.1f} <= {adx_min}"}

    last, prev = h1_closed.iloc[-1], h1_closed.iloc[-2]
    if regime == "Bullish" and float(e20.iloc[-1]) > float(e50.iloc[-1]):
        if h4_sep_pct > 4.0:
            return {"signal": "NO_TRADE", "atr_val": a14, "reason": f"Model B rejected: 4H sep {h4_sep_pct:.2f}% > 4.0%"}
        pullback = float(h1_closed["low"].iloc[-4:].min()) <= float(e20.iloc[-4:].max()) and float(last["close"]) > float(e20.iloc[-1]) and float(last["close"]) > float(prev["close"])
        if pullback:
            adx_mom = (adx_now < 25.0) or (adx_slope > 0.0)
            ext_atr = (float(last["close"]) - float(e20.iloc[-1])) / a14 if a14 > 0 else 99.0
            if adx_mom and ext_atr <= 1.5:
                return {"signal": "LONG", "atr_val": a14, "reason": "Model B LONG (Fresh Bullish 4H + EMA20 pullback)"}
            return {"signal": "NO_TRADE", "atr_val": a14, "reason": "Model B LONG filter blocked (ADX momentum or >1.5 ATR ext)"}

    if regime == "Bearish" and float(e20.iloc[-1]) < float(e50.iloc[-1]):
        vol_ok = float(last["volume"]) > vol_mult * float(h1_closed["volume"].iloc[-21:-1].mean())
        ll = float(h1_closed["low"].iloc[-21:-1].min())
        if float(last["close"]) < ll and vol_ok:
            return {"signal": "SHORT", "atr_val": a14, "reason": "Original S4.4 SHORT (Bearish 4H + volume breakout)"}

    return {"signal": "NO_TRADE", "atr_val": a14, "reason": "No confirmed Model B LONG or S4.4 SHORT setup"}
