"""Stage 1 trend-following engine. Returns LONG / SHORT / NO_TRADE."""
import pandas as pd


def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def atr(df, n=14):
    pc = df.close.shift()
    tr = pd.concat([df.high - df.low, (df.high - pc).abs(), (df.low - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def adx(df, n=14):
    up, dn = df.high.diff(), -df.low.diff()
    plus = up.where((up > dn) & (up > 0), 0.0)
    minus = dn.where((dn > up) & (dn > 0), 0.0)
    a = atr(df, n)
    pdi = 100 * plus.ewm(alpha=1 / n, adjust=False).mean() / a.replace(0, float("nan"))
    mdi = 100 * minus.ewm(alpha=1 / n, adjust=False).mean() / a.replace(0, float("nan"))
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, float("nan"))
    return dx.ewm(alpha=1 / n, adjust=False).mean()


def evaluate(h4, h1, adx_min=20, vol_mult=1.2):
    """h4, h1: CLOSED candles only (open/high/low/close/volume). -> (signal, atr, reason)"""
    if len(h4) < 210 or len(h1) < 60:
        return "NO_TRADE", None, "not enough candles"

    c4 = h4.close
    e50_4, e200_4 = ema(c4, 50).iloc[-1], ema(c4, 200).iloc[-1]
    price4 = c4.iloc[-1]
    if price4 > e50_4 and price4 > e200_4:
        trend = "UP"
    elif price4 < e50_4 and price4 < e200_4:
        trend = "DOWN"
    else:
        return "NO_TRADE", None, "4H trend unclear"

    e20, e50 = ema(h1.close, 20), ema(h1.close, 50)
    a14, adx14 = atr(h1).iloc[-1], adx(h1).iloc[-1]
    if adx14 <= adx_min:
        return "NO_TRADE", a14, f"ADX {adx14:.1f} <= {adx_min}"

    last, prev = h1.iloc[-1], h1.iloc[-2]
    vol_ok = last.volume > vol_mult * h1.volume.iloc[-21:-1].mean()
    hh = h1.high.iloc[-21:-1].max()
    ll = h1.low.iloc[-21:-1].min()

    if trend == "UP" and e20.iloc[-1] > e50.iloc[-1]:
        pullback = h1.low.iloc[-4:].min() <= e20.iloc[-4:].max() and last.close > e20.iloc[-1] and last.close > prev.close
        breakout = last.close > hh and vol_ok
        if pullback or breakout:
            return "LONG", a14, "breakout+volume" if breakout else "pullback to EMA20"
    if trend == "DOWN" and e20.iloc[-1] < e50.iloc[-1]:
        pullback = h1.high.iloc[-4:].max() >= e20.iloc[-4:].min() and last.close < e20.iloc[-1] and last.close < prev.close
        breakdown = last.close < ll and vol_ok
        if pullback or breakdown:
            return "SHORT", a14, "breakdown+volume" if breakdown else "pullback to EMA20"
    return "NO_TRADE", a14, "no confirmed pullback/breakout"


def swing_stop_and_tp(h1, side, entry, atr_val, lookback=20, rr=2.0, buffer_atr_mult=0.2):
    """Compute swing-based initial SL (below swing low / above swing high) and fixed 1:2 TP."""
    entry = float(entry)
    a = float(atr_val) if (atr_val is not None and atr_val == atr_val and atr_val > 0) else entry * 0.005
    buf = max(a * float(buffer_atr_mult), entry * 0.0005)
    window = h1.iloc[-int(lookback):]
    if side == "LONG":
        swing_low = float(window["low"].min())
        stop = swing_low - buf
        if stop >= entry:
            stop = entry - max(a, entry * 0.002)
        risk_dist = entry - stop
        tp = entry + float(rr) * risk_dist
    else:
        swing_high = float(window["high"].max())
        stop = swing_high + buf
        if stop <= entry:
            stop = entry + max(a, entry * 0.002)
        risk_dist = stop - entry
        tp = entry - float(rr) * risk_dist
    return stop, tp, risk_dist
