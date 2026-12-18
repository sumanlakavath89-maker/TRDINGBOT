"""Experimental MACD (12, 26, 9) Strategy — Completely Isolated from S4 / Model B / S4.4."""
import numpy as np
import pandas as pd

MACD_FAST = 12
MACD_SLOW = 26
MACD_SIGNAL = 9
VOL_LOOKBACK = 20
VOL_MULT = 1.2
SWING_LEFT = 2
SWING_RIGHT = 2
ATR_PERIOD = 14
ATR_BUFFER_MULT = 0.2
RR_RATIO = 2.0


def ema(series: pd.Series, period: int) -> pd.Series:
    return series.astype(float).ewm(span=int(period), adjust=False).mean()


def atr(df: pd.DataFrame, period: int = ATR_PERIOD) -> pd.Series:
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    prev_close = df["close"].astype(float).shift(1)
    tr = pd.concat(
        [(high - low).abs(), (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1.0 / int(period), adjust=False).mean()


def compute_macd(
    close: pd.Series,
    fast: int = MACD_FAST,
    slow: int = MACD_SLOW,
    signal: int = MACD_SIGNAL,
) -> pd.DataFrame:
    macd_line = ema(close, fast) - ema(close, slow)
    signal_line = ema(macd_line, signal)
    hist = macd_line - signal_line
    bull_cross = (macd_line > signal_line) & (macd_line.shift(1) <= signal_line.shift(1))
    bear_cross = (macd_line < signal_line) & (macd_line.shift(1) >= signal_line.shift(1))
    return pd.DataFrame(
        {
            "macd": macd_line,
            "macd_signal": signal_line,
            "macd_hist": hist,
            "bull_cross": bull_cross.fillna(False),
            "bear_cross": bear_cross.fillna(False),
        },
        index=close.index,
    )


def precompute_indicators(
    df: pd.DataFrame,
    fast: int = MACD_FAST,
    slow: int = MACD_SLOW,
    signal: int = MACD_SIGNAL,
    vol_lookback: int = VOL_LOOKBACK,
    swing_left: int = SWING_LEFT,
    swing_right: int = SWING_RIGHT,
) -> pd.DataFrame:
    """Attach MACD, volume SMA, ATR, and strictly causal confirmed swing highs/lows."""
    out = df.copy().reset_index(drop=True)
    m = compute_macd(out["close"], fast=fast, slow=slow, signal=signal)
    out["macd"] = m["macd"]
    out["macd_signal"] = m["macd_signal"]
    out["macd_hist"] = m["macd_hist"]
    out["bull_cross"] = m["bull_cross"]
    out["bear_cross"] = m["bear_cross"]

    out["vol_sma"] = out["volume"].astype(float).shift(1).rolling(int(vol_lookback)).mean()
    out["atr14"] = atr(out, ATR_PERIOD)

    # Strictly causal confirmed swing highs/lows: pivot at k is confirmed only at k + swing_right
    highs = out["high"].astype(float).values
    lows = out["low"].astype(float).values
    n = len(out)
    last_sh = np.full(n, np.nan)
    last_sl = np.full(n, np.nan)
    cur_sh = np.nan
    cur_sl = np.nan

    for i in range(n):
        k = i - swing_right
        if k >= swing_left:
            win_h = highs[k - swing_left : k + swing_right + 1]
            win_l = lows[k - swing_left : k + swing_right + 1]
            if highs[k] == np.max(win_h):
                cur_sh = float(highs[k])
            if lows[k] == np.min(win_l):
                cur_sl = float(lows[k])
        last_sh[i] = cur_sh
        last_sl[i] = cur_sl

    out["confirmed_swing_high"] = last_sh
    out["confirmed_swing_low"] = last_sl
    return out


def classify_4h_direction(h4_df: pd.DataFrame) -> pd.Series:
    """Classify completed 4H bars into Bullish / Bearish / Sideways using EMA50 & EMA200."""
    c4 = h4_df["close"].astype(float)
    e50 = ema(c4, 50)
    e200 = ema(c4, 200)
    dirs = []
    for idx in range(len(h4_df)):
        if idx < 199:
            dirs.append("SIDEWAYS")
            continue
        p = float(c4.iloc[idx])
        s50 = float(e50.iloc[idx])
        s200 = float(e200.iloc[idx])
        if p > s50 and p > s200 and s50 > s200:
            dirs.append("BULLISH")
        elif p < s50 and p < s200 and s50 < s200:
            dirs.append("BEARISH")
        else:
            dirs.append("SIDEWAYS")
    return pd.Series(dirs, index=h4_df.index)


def evaluate_entry_at_bar(
    ind_df: pd.DataFrame,
    idx: int,
    h4_dir: str | None = None,
    use_4h_filter: bool = False,
    vol_mult: float = VOL_MULT,
) -> str:
    """Evaluate confirmed LONG / SHORT / NO_TRADE at closed bar index `idx`."""
    if idx < max(MACD_SLOW + MACD_SIGNAL, VOL_LOOKBACK + 1):
        return "NO_TRADE"

    row = ind_df.iloc[idx]
    vol_sma = float(row["vol_sma"]) if pd.notna(row["vol_sma"]) else np.nan
    sh = float(row["confirmed_swing_high"]) if pd.notna(row["confirmed_swing_high"]) else np.nan
    sl = float(row["confirmed_swing_low"]) if pd.notna(row["confirmed_swing_low"]) else np.nan
    atr_v = float(row["atr14"]) if pd.notna(row["atr14"]) else np.nan

    if not (np.isfinite(vol_sma) and vol_sma > 0 and np.isfinite(sh) and np.isfinite(sl) and np.isfinite(atr_v) and atr_v > 0):
        return "NO_TRADE"

    vol_ok = float(row["volume"]) > float(vol_mult) * vol_sma
    if not vol_ok:
        return "NO_TRADE"

    close_px = float(row["close"])
    bull_ok = bool(row["bull_cross"]) and close_px > sh
    bear_ok = bool(row["bear_cross"]) and close_px < sl

    if use_4h_filter:
        if h4_dir == "BULLISH" and bull_ok:
            return "LONG"
        if h4_dir == "BEARISH" and bear_ok:
            return "SHORT"
        return "NO_TRADE"

    if bull_ok:
        return "LONG"
    if bear_ok:
        return "SHORT"
    return "NO_TRADE"
