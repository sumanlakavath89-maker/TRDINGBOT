"""Stage 18 — Separate 15-Minute Support/Resistance Breakout Strategy (1E-4E Sequence).

Preserves original strategy.py untouched.
- Confirmed swing highs/lows (left=3, right=3, visible only after k + 3 <= i -> zero look-ahead).
- Horizontal S/R zones (1E-4E sequential touches) + rising/falling trendline S/R.
- LONG: downside break (close < support) with volume > vol_mult * SMA20(prev 20 completed bars).
- SHORT: upside break (close > resistance) with volume > vol_mult * SMA20(prev 20 completed bars).
- Risk/Exit helpers: swing SL, fixed 1:2 TP, +1.8R breakeven.
"""
import numpy as np
import pandas as pd
import strategy


def prepare_15m_features(df, swing_left=3, swing_right=3):
    """Precompute ATR14, previous-20-bar volume SMA, and confirmed swing points (zero look-ahead)."""
    out = df.copy()
    out["atr14"] = strategy.atr(out, 14)
    out["vol_sma20"] = out["volume"].shift(1).rolling(20, min_periods=20).mean()
    out["vol_ratio"] = out["volume"] / out["vol_sma20"].replace(0, np.nan)

    highs = out["high"].values
    lows = out["low"].values
    n = len(out)
    swing_lows = []   # (confirm_idx, pivot_idx, price)
    swing_highs = []  # (confirm_idx, pivot_idx, price)

    for k in range(swing_left, n - swing_right):
        win_l = lows[k - swing_left : k + swing_right + 1]
        if lows[k] == np.min(win_l) and np.sum(win_l == lows[k]) == 1:
            swing_lows.append((k + swing_right, k, float(lows[k])))
        win_h = highs[k - swing_left : k + swing_right + 1]
        if highs[k] == np.max(win_h) and np.sum(win_h == highs[k]) == 1:
            swing_highs.append((k + swing_right, k, float(highs[k])))

    return out, swing_lows, swing_highs


def _cluster_touches(swings, bar_idx, lookback_bars=192, tol_pct=0.0035):
    """Find horizontal S/R level from recent confirmed swings and count sequential 1E-4E touches."""
    recent = [s for s in swings if (bar_idx - lookback_bars) <= s[1] and s[0] <= bar_idx]
    if not recent:
        return None, 0
    # Anchor on the most recent confirmed swing's zone
    anchor_px = recent[-1][2]
    touches = [s for s in recent if abs(s[2] - anchor_px) / anchor_px <= tol_pct]
    level = sum(t[2] for t in touches) / len(touches)
    touch_count = min(len(touches), 4)
    return level, touch_count


def _trendline_level(swings, bar_idx, rising=True, lookback_bars=192):
    """Project rising support (low2 > low1) or falling resistance (high2 < high1) to bar_idx."""
    recent = [s for s in swings if (bar_idx - lookback_bars) <= s[1] and s[0] <= bar_idx]
    if len(recent) < 2:
        return None
    (_, idx1, px1), (_, idx2, px2) = recent[-2], recent[-1]
    if idx2 <= idx1:
        return None
    if rising and px2 <= px1:
        return None
    if (not rising) and px2 >= px1:
        return None
    slope = (px2 - px1) / float(idx2 - idx1)
    return px2 + slope * float(bar_idx - idx2)


def evaluate_bar(df, swing_lows, swing_highs, i, vol_mult=1.5):
    """Evaluate completed 15m bar i using ONLY information available at bar i."""
    if i < 30:
        return "NO_TRADE", None, "warmup", None

    row = df.iloc[i]
    prev = df.iloc[i - 1]
    a = row["atr14"]
    vol_sma = row["vol_sma20"]
    vol_ratio = row["vol_ratio"]
    if pd.isna(a) or a <= 0 or pd.isna(vol_sma) or vol_sma <= 0 or pd.isna(vol_ratio):
        return "NO_TRADE", None, "invalid_indicators", None

    if float(vol_ratio) <= float(vol_mult):
        return "NO_TRADE", float(a), f"vol_ratio {vol_ratio:.2f} <= {vol_mult}", None

    close_i = float(row["close"])
    close_prev = float(prev["close"])

    # LONG: downside break of bullish support structure (horizontal 1E-4E or rising trendline)
    sup_horiz, sup_touches = _cluster_touches(swing_lows, i)
    sup_trend = _trendline_level(swing_lows, i, rising=True)

    long_candidates = []
    if sup_horiz is not None and close_i < sup_horiz <= close_prev:
        seq = f"{sup_touches}E"
        long_candidates.append((sup_horiz, f"LONG_{seq}_horiz_support_break(vol={vol_ratio:.2f}x)"))
    if sup_trend is not None and close_i < sup_trend <= close_prev:
        seq = f"{max(2, min(4, sup_touches))}E" if sup_touches >= 2 else "2E"
        long_candidates.append((sup_trend, f"LONG_{seq}_trendline_support_break(vol={vol_ratio:.2f}x)"))

    # SHORT: upside break of bearish resistance structure (horizontal 1E-4E or falling trendline)
    res_horiz, res_touches = _cluster_touches(swing_highs, i)
    res_trend = _trendline_level(swing_highs, i, rising=False)

    short_candidates = []
    if res_horiz is not None and close_i > res_horiz >= close_prev:
        seq = f"{res_touches}E"
        short_candidates.append((res_horiz, f"SHORT_{seq}_horiz_resistance_break(vol={vol_ratio:.2f}x)"))
    if res_trend is not None and close_i > res_trend >= close_prev:
        seq = f"{max(2, min(4, res_touches))}E" if res_touches >= 2 else "2E"
        short_candidates.append((res_trend, f"SHORT_{seq}_trendline_resistance_break(vol={vol_ratio:.2f}x)"))

    meta = {
        "breakout_volume": float(row["volume"]),
        "avg_ref_volume": float(vol_sma),
        "volume_ratio": float(vol_ratio),
    }
    if long_candidates and not short_candidates:
        return "LONG", float(a), long_candidates[0][1], meta
    if short_candidates and not long_candidates:
        return "SHORT", float(a), short_candidates[0][1], meta
    return "NO_TRADE", float(a), "no_structural_break", meta
