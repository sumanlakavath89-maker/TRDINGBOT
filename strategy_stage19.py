"""Stage 19 — Corrected 4H Trend Filter + 15-Minute Support/Resistance Breakout Strategy.

Preserves strategy.py and strategy_15m_breakout.py untouched.
- 4H Trend Filter (completed 4H bars only, len >= 210):
  - BULLISH: h4_close > h4_ema50 and h4_close > h4_ema200 -> LONG only
  - BEARISH: h4_close < h4_ema50 and h4_close < h4_ema200 -> SHORT only
  - SIDEWAYS: otherwise -> NO_TRADE
- Corrected 15m Entries:
  - LONG: upward break/reclaim of support (close[i] > support >= close[i-1]) + volume > 1.5x SMA20
  - SHORT: downward break of structure (close[i] < resistance <= close[i-1]) + volume > 1.5x SMA20
"""
import pandas as pd
import strategy
import strategy_15m_breakout as s18


def prepare_4h_trends(h4_df):
    """Precompute completed 4H trend labels using strategy.py EMA50/EMA200 rules."""
    h4 = h4_df.copy()
    h4["ts_sec"] = h4["time"].astype(float) / 1000.0
    h4["ema50"] = strategy.ema(h4["close"], 50)
    h4["ema200"] = strategy.ema(h4["close"], 200)
    trends = []
    for idx in range(len(h4)):
        if idx < 209:
            trends.append("WARMUP")
            continue
        r = h4.iloc[idx]
        if r["close"] > r["ema50"] and r["close"] > r["ema200"]:
            trends.append("BULLISH")
        elif r["close"] < r["ema50"] and r["close"] < r["ema200"]:
            trends.append("BEARISH")
        else:
            trends.append("SIDEWAYS")
    h4["trend_4h"] = trends
    return h4


def get_completed_4h_trend(h4_prepared, bar_ts_15m):
    """Return 4H trend using ONLY 4H bars completed by 15m bar close (h4_open + 14400 <= bar_ts + 900)."""
    vis = h4_prepared[h4_prepared["ts_sec"] + 13500.0 <= float(bar_ts_15m)]
    if len(vis) < 210:
        return "WARMUP"
    return str(vis["trend_4h"].iloc[-1])


def evaluate_stage19_bar(df_feat, swing_lows, swing_highs, i, trend_4h, vol_mult=1.5):
    """Evaluate completed 15m bar i under Stage 19 4H trend filter and corrected LONG/SHORT rules.
    Returns: (signal, atr, note, rejection_reason)
    """
    if i < 30:
        return "NO_TRADE", None, "warmup", None

    row = df_feat.iloc[i]
    prev = df_feat.iloc[i - 1]
    a = row["atr14"]
    vol_sma = row["vol_sma20"]
    vol_ratio = row["vol_ratio"]
    if pd.isna(a) or a <= 0 or pd.isna(vol_sma) or vol_sma <= 0 or pd.isna(vol_ratio):
        return "NO_TRADE", None, "invalid_indicators", None

    close_i = float(row["close"])
    close_prev = float(prev["close"])

    # Detect corrected upward support reclaim (LONG candidate) and downward break (SHORT candidate)
    sup_horiz, sup_touches = s18._cluster_touches(swing_lows, i)
    sup_trend = s18._trendline_level(swing_lows, i, rising=True)
    long_cand = None
    if sup_horiz is not None and close_i > sup_horiz >= close_prev:
        long_cand = f"LONG_{sup_touches}E_horiz_support_reclaim(vol={vol_ratio:.2f}x)"
    elif sup_trend is not None and close_i > sup_trend >= close_prev:
        seq = f"{max(2, min(4, sup_touches))}E" if sup_touches >= 2 else "2E"
        long_cand = f"LONG_{seq}_trendline_support_reclaim(vol={vol_ratio:.2f}x)"

    res_horiz, res_touches = s18._cluster_touches(swing_highs, i)
    res_trend = s18._trendline_level(swing_highs, i, rising=False)
    short_cand = None
    if res_horiz is not None and close_i < res_horiz <= close_prev:
        short_cand = f"SHORT_{res_touches}E_horiz_down_break(vol={vol_ratio:.2f}x)"
    elif res_trend is not None and close_i < res_trend <= close_prev:
        seq = f"{max(2, min(4, res_touches))}E" if res_touches >= 2 else "2E"
        short_cand = f"SHORT_{seq}_trendline_down_break(vol={vol_ratio:.2f}x)"

    if trend_4h not in ("BULLISH", "BEARISH"):
        if long_cand or short_cand:
            return "NO_TRADE", float(a), f"blocked_4h_{trend_4h}", "4h_filter"
        return "NO_TRADE", float(a), f"4h_{trend_4h}", None

    if trend_4h == "BULLISH":
        if long_cand is None:
            if short_cand is not None:
                return "NO_TRADE", float(a), "short_blocked_by_bullish_4h", "4h_filter"
            return "NO_TRADE", float(a), "no_long_reclaim", None
        if float(vol_ratio) <= float(vol_mult):
            return "NO_TRADE", float(a), f"vol_rejected({vol_ratio:.2f}x)", "volume"
        return "LONG", float(a), long_cand, None

    # BEARISH 4H
    if short_cand is None:
        if long_cand is not None:
            return "NO_TRADE", float(a), "long_blocked_by_bearish_4h", "4h_filter"
        return "NO_TRADE", float(a), "no_short_break", None
    if float(vol_ratio) <= float(vol_mult):
        return "NO_TRADE", float(a), f"vol_rejected({vol_ratio:.2f}x)", "volume"
    return "SHORT", float(a), short_cand, None
