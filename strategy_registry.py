"""Strategy Registry, Safe Strategy Switching, and Active Strategy Dispatch.
Maintains PAPER_ONLY = True and LIVE_EXECUTION_ENABLED = False.
"""
import json
import time
import numpy as np
import pandas as pd

import db
import market_data
import trading_config as tc
import strategy_macd_exp as smacd
import backtester_macd_stage3 as s3
import backtester_adx_long_exp as adx_exp

PAPER_ONLY = True
LIVE_EXECUTION_ENABLED = False

ACTIVE_STRATEGY_KEY = "active_strategy_id"
AUDIT_LOG_KEY = "strategy_audit_log_json"
DEFAULT_STRATEGY_ID = "s4_4h_ma"

STRATEGY_REGISTRY = {
    "s4_4h_ma": {
        "id": "s4_4h_ma",
        "name": "4H Moving Average Strategy",
        "short_label": "4H MA (S4)",
        "description": "Existing S4 trend-following strategy using 4H EMA50/EMA200 regime filter with 1H execution.",
        "timeframe": "4H + 1H",
        "long_model": "Model B (4H Fresh Trend <= 4% sep + 1H EMA20 Pullback)",
        "short_model": "Original S4.4 (Bearish 4H + 1H Volume Breakout)",
        "rr_ratio": 3.0,
        "breakeven_rule": "Disabled",
        "details": (
            "Uses the existing S4 implementation (`trading_config.evaluate_fixed_strategy` / `strategy.py`): "
            "4H EMA50/EMA200 directional filter, 1H ADX(14) > 20, Model B LONG (4H separation <= 4%, "
            "ADX momentum, EMA20 extension <= 1.5 ATR), Original S4.4 SHORT (20-bar breakdown with "
            "volume > 1.2x SMA20), swing-based SL, fixed 1:3 RR, 0.5% risk incl. charges."
        ),
    },
    "macd_15m": {
        "id": "macd_15m",
        "name": "15-Minute MACD Strategy",
        "short_label": "15M MACD (F2 + 4C)",
        "description": "15-minute BTC Futures MACD strategy combining F2 Breakout-Quality LONG and Stage 4C Exp D1 SHORT.",
        "timeframe": "15M + 4H",
        "long_model": "F2 Breakout-Quality (-DI(14) < 12 at breakout + Pullback Retest + ADX > 30)",
        "short_model": "MACD Stage 4C / Exp D1 (15M MACD Cross + Volume Breakout + Causal ATR Filter)",
        "rr_ratio": 2.0,
        "breakeven_rule": "+1.8R on LONG (F2); Disabled on SHORT (Stage 4C)",
        "details": (
            "Uses the exact Stage 4F-F2 LONG and Stage 4C Exp D1 SHORT implementations: "
            "4H EMA50/EMA200 direction filter, causal ATR(14)% > rolling 30-day 33rd percentile, "
            "06:30–23:30 IST trading window with 23:30 IST cutoff, F2 LONG (swing-high breakout with -DI < 12, "
            "pullback to resistance, bullish confirmation, ADX > 30, +DI > -DI, +1.8R BE), "
            "Stage 4C SHORT (15M MACD(12,26,9) bearish crossover + volume > 1.2x SMA20 + swing-low breakdown), "
            "fixed 1:2 RR, 0.5% risk incl. charges, 3% IST daily loss limit."
        ),
    },
}


def get_available_strategies() -> list[dict]:
    """API: Retrieve all available complete strategies."""
    active_id = get_active_strategy_id()
    out = []
    for sid, meta in STRATEGY_REGISTRY.items():
        out.append({**meta, "is_active": sid == active_id})
    return out


def get_active_strategy_id() -> str:
    raw = db.get_state().get(ACTIVE_STRATEGY_KEY)
    if raw in STRATEGY_REGISTRY:
        return str(raw)
    return DEFAULT_STRATEGY_ID


def get_active_strategy() -> dict:
    """API: Retrieve the currently selected complete strategy."""
    sid = get_active_strategy_id()
    return {**STRATEGY_REGISTRY[sid], "is_active": True}


def get_strategy_audit_log() -> list[dict]:
    raw = db.get_state().get(AUDIT_LOG_KEY)
    if not raw:
        return []
    try:
        data = json.loads(raw)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def switch_active_strategy(target_id: str, confirmed: bool) -> tuple[bool, str]:
    """API: Safely switch the active complete strategy with strict pre-checks and rollback."""
    assert PAPER_ONLY is True and LIVE_EXECUTION_ENABLED is False
    if target_id not in STRATEGY_REGISTRY:
        return False, f"Invalid strategy ID '{target_id}'. Allowed: {list(STRATEGY_REGISTRY.keys())}."
    if not confirmed:
        return False, "Explicit confirmation is required before switching the active strategy."

    s = db.get_settings()
    if s.get("running"):
        return False, "Cannot switch strategy while the Paper Bot is RUNNING. Stop the bot first."

    open_pos = db.get_trades(status="OPEN")
    if open_pos:
        return False, f"Cannot switch strategy while {len(open_pos)} open paper position(s) exist. Close all open positions first."

    prev_id = get_active_strategy_id()
    if prev_id == target_id:
        return True, f"'{STRATEGY_REGISTRY[target_id]['name']}' is already the active strategy."

    # Persist with rollback protection
    prev_raw = db.get_state().get(ACTIVE_STRATEGY_KEY)
    prev_audit_raw = db.get_state().get(AUDIT_LOG_KEY)
    try:
        db.set_state(ACTIVE_STRATEGY_KEY, target_id)
        if db.get_state().get(ACTIVE_STRATEGY_KEY) != target_id:
            raise RuntimeError("Failed to verify persisted active strategy in database.")
        audit = get_strategy_audit_log()
        audit.insert(0, {
            "ts": time.time(),
            "previous_strategy_id": prev_id,
            "previous_strategy_name": STRATEGY_REGISTRY[prev_id]["name"],
            "new_strategy_id": target_id,
            "new_strategy_name": STRATEGY_REGISTRY[target_id]["name"],
            "paper_only": PAPER_ONLY,
        })
        db.set_state(AUDIT_LOG_KEY, json.dumps(audit[:50]))
        db.log_event(
            "INFO",
            "strategy_management",
            f"Switched active strategy from '{prev_id}' to '{target_id}' (PAPER_ONLY=True).",
        )
        return True, f"Active strategy switched to '{STRATEGY_REGISTRY[target_id]['name']}'."
    except Exception as exc:
        # Rollback on failure
        try:
            db.set_state(ACTIVE_STRATEGY_KEY, prev_id if prev_raw is None else prev_raw)
            if prev_audit_raw is not None:
                db.set_state(AUDIT_LOG_KEY, prev_audit_raw)
        except Exception:
            pass
        try:
            db.log_event("ERROR", "strategy_management", f"Strategy switch to '{target_id}' failed and rolled back: {exc}")
        except Exception:
            pass
        return False, f"Strategy activation failed and rolled back to '{prev_id}': {exc}"


def _evaluate_macd_15m_strategy(h4_closed: pd.DataFrame, m15_closed: pd.DataFrame) -> dict:
    """Evaluate 15-Minute MACD Strategy (F2 LONG / Stage 4C SHORT) on closed 15M + 4H candles."""
    base_diag = {
        "strategy_id": "macd_15m",
        "trend_4h": "UNAVAILABLE",
        "ema_alignment": "UNAVAILABLE",
        "adx_val": None,
        "atr_val": None,
        "entry_ref": None,
        "stop_ref": None,
        "entry_cond": "NONE",
    }
    if h4_closed is None or m15_closed is None or len(h4_closed) < 205 or len(m15_closed) < 120:
        return {
            **base_diag,
            "signal": "NO_TRADE",
            "entry_cond": "INSUFFICIENT_DATA",
            "reason": "Insufficient closed candles for 15M MACD strategy (need >=205 4H and >=120 15M)",
        }

    h4_dir = str(smacd.classify_4h_direction(h4_closed).iloc[-1])
    ind = s3.compute_causal_atr_threshold(smacd.precompute_indicators(m15_closed), q=0.33)
    dmi = adx_exp.compute_adx_di(ind, 14)
    ind["adx14"] = dmi["adx14"]
    ind["plus_di"] = dmi["plus_di"]
    ind["minus_di"] = dmi["minus_di"]

    i = len(ind) - 1
    atr_v = float(ind["atr14"].iloc[i])
    atr_out = atr_v if np.isfinite(atr_v) else None
    adx_raw = float(ind["adx14"].iloc[i])
    adx_out = adx_raw if np.isfinite(adx_raw) else None
    ap = float(ind["atr_pct"].iloc[i])
    th = float(ind["atr_pct_thresh"].iloc[i])
    macd_v = float(ind["macd"].iloc[i])
    macd_s = float(ind["macd_signal"].iloc[i])
    close_v = float(ind["close"].iloc[i])
    macd_state = "BULL" if (np.isfinite(macd_v) and np.isfinite(macd_s) and macd_v > macd_s) else "BEAR"
    atr_state = f"ATR% {ap:.2f}%" if np.isfinite(ap) else "ATR% N/A"

    diag_ctx = {
        **base_diag,
        "trend_4h": h4_dir,
        "ema_alignment": f"MACD {macd_state} | {atr_state}",
        "adx_val": adx_out,
        "atr_val": atr_out,
        "entry_ref": close_v if np.isfinite(close_v) else None,
        "macd_val": macd_v if np.isfinite(macd_v) else None,
        "macd_signal": macd_s if np.isfinite(macd_s) else None,
        "atr_pct": ap if np.isfinite(ap) else None,
        "atr_pct_thresh": th if np.isfinite(th) else None,
    }

    if h4_dir == "SIDEWAYS":
        return {**diag_ctx, "signal": "NO_TRADE", "entry_cond": "SIDEWAYS_4H", "reason": "Sideways 4H regime (15M MACD: no trades)"}

    if not (np.isfinite(atr_v) and atr_v > 0 and np.isfinite(ap) and np.isfinite(th) and ap > th):
        return {**diag_ctx, "signal": "NO_TRADE", "entry_cond": "ATR_FILTER", "reason": "15M MACD filtered by causal ATR% threshold"}

    if h4_dir == "BEARISH":
        sig = smacd.evaluate_entry_at_bar(ind, i, h4_dir="BEARISH", use_4h_filter=True)
        if sig == "SHORT":
            return {
                **diag_ctx,
                "signal": "SHORT",
                "entry_cond": "STAGE4C_SHORT",
                "reason": "Stage 4C SHORT (15M MACD cross + vol + swing-low breakdown)",
            }
        return {**diag_ctx, "signal": "NO_TRADE", "entry_cond": "NONE", "reason": "No confirmed Stage 4C SHORT setup"}

    # F2 LONG: check if any bar in last 12 bars broke out with -DI < 12 and current bar confirms retest
    sh_series = ind["confirmed_swing_high"].astype(float).values
    closes = ind["close"].astype(float).values
    lows = ind["low"].astype(float).values
    opens = ind["open"].astype(float).values
    vols = ind["volume"].astype(float).values
    vsma = float(ind["vol_sma"].iloc[i])
    for b in range(max(35, i - 12), i):
        sh_b = float(sh_series[b])
        if np.isfinite(sh_b) and closes[b] > sh_b and closes[b - 1] <= sh_b and float(ind["minus_di"].iloc[b]) < 12.0:
            touched = bool(np.min(lows[b + 1 : i + 1]) <= sh_b + 0.25 * atr_v)
            bull_c = closes[i] > opens[i] and closes[i] > closes[i - 1] and closes[i] > sh_b
            macd_ok = float(ind["macd"].iloc[i]) > float(ind["macd_signal"].iloc[i])
            adx_ok = float(ind["adx14"].iloc[i]) > 30.0 and float(ind["plus_di"].iloc[i]) > float(ind["minus_di"].iloc[i])
            vol_ok = np.isfinite(vsma) and vsma > 0 and vols[i] > smacd.VOL_MULT * vsma
            if touched and bull_c and macd_ok and adx_ok and vol_ok:
                return {
                    **diag_ctx,
                    "signal": "LONG",
                    "entry_cond": "F2_LONG_RETEST",
                    "reason": "F2 Breakout-Quality LONG (-DI<12 BO + Retest + ADX>30)",
                }
            break

    return {**diag_ctx, "signal": "NO_TRADE", "entry_cond": "NONE", "reason": "No confirmed F2 LONG setup"}


def evaluate_active_strategy(h4_closed: pd.DataFrame, h1_closed: pd.DataFrame, m15_closed: pd.DataFrame | None = None, adx_min: float = 20.0, vol_mult: float = 1.2) -> dict:
    """Dispatch signal evaluation to the currently active complete strategy."""
    sid = get_active_strategy_id()
    if sid == "macd_15m":
        return _evaluate_macd_15m_strategy(h4_closed, m15_closed)

    base_diag = {
        "strategy_id": "s4_4h_ma",
        "trend_4h": "UNAVAILABLE",
        "ema_alignment": "UNAVAILABLE",
        "adx_val": None,
        "atr_val": None,
        "entry_ref": None,
        "stop_ref": None,
        "entry_cond": "NONE",
    }
    if h4_closed is None or h1_closed is None or len(h4_closed) < 205 or len(h1_closed) < 60:
        return {
            **base_diag,
            "signal": "NO_TRADE",
            "entry_cond": "INSUFFICIENT_DATA",
            "reason": "Insufficient closed candles for 4H Moving Average strategy (need >=205 4H and >=60 1H)",
        }

    res = tc.evaluate_fixed_strategy(h4_closed, h1_closed, adx_min=adx_min, vol_mult=vol_mult)
    try:
        ind_diag = market_data.analyze_signal(h4_closed, h1_closed, {"adx_min": adx_min, "vol_mult": vol_mult})
    except Exception:
        ind_diag = {}
    return {
        **base_diag,
        "trend_4h": ind_diag.get("trend_4h", "UNAVAILABLE"),
        "ema_alignment": ind_diag.get("ema_alignment", "UNAVAILABLE"),
        "adx_val": ind_diag.get("adx_val"),
        "entry_ref": ind_diag.get("entry_ref"),
        "stop_ref": ind_diag.get("stop_ref"),
        "entry_cond": ind_diag.get("entry_cond", "NONE"),
        **res,
        "strategy_id": "s4_4h_ma",
    }
