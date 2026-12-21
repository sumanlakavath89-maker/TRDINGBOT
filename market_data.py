"""CoinDCX public market-data integration and indicator diagnostics.
Never generates synthetic prices or fallback candles.
"""
import os
import time
import pandas as pd
import requests
import db
import strategy

CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data_cache")

URL = "https://public.coindcx.com/market_data/candles"

INTERVAL_SECONDS = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "30m": 1800,
    "1h": 3600,
    "2h": 7200,
    "4h": 14400,
    "8h": 28800,
    "1d": 86400,
}

SUPPORTED_PAIRS = [
    "B-BTC_USDT",
    "B-ETH_USDT",
    "B-SOL_USDT",
    "B-BNB_USDT",
    "B-XRP_USDT",
    "B-ADA_USDT",
    "B-DOGE_USDT",
    "B-AVAX_USDT",
]


def _to_seconds(ts):
    ts = float(ts)
    return ts / 1000.0 if ts > 1e12 else ts


def candles(pair, interval, limit=300):
    """Fetch genuine OHLCV candles from CoinDCX public API.
    Note: CoinDCX /market_data/candles does not support '4h' directly (returns 422),
    so '4h' is constructed by resampling genuine '1h' OHLCV candles.
    """
    if interval == "4h":
        h1_limit = min(max(int(limit) * 4, 1000), 1000)
        h1_df = candles(pair, "1h", limit=h1_limit)
        if h1_df.empty:
            return h1_df
        res = (
            h1_df.set_index("dt")
            .resample("4h", origin="epoch")
            .agg({
                "open": "first",
                "high": "max",
                "low": "min",
                "close": "last",
                "volume": "sum",
            })
            .dropna(subset=["open", "high", "low", "close"])
            .reset_index()
        )
        res["time"] = (res["dt"].dt.as_unit("s").astype("int64") * 1000).astype(float)
        cols = ["time", "open", "high", "low", "close", "volume", "dt"]
        return res[cols].tail(int(limit)).reset_index(drop=True)

    try:
        r = requests.get(
            URL,
            params={"pair": pair, "interval": interval, "limit": min(int(limit), 1000)},
            timeout=15,
        )
        r.raise_for_status()
        data = r.json()
        if not isinstance(data, list) or not data:
            raise ValueError(f"Empty or invalid candle response for {pair} {interval}")
        df = pd.DataFrame(data)
        need = {"time", "open", "high", "low", "close", "volume"}
        if not need.issubset(df.columns):
            raise ValueError(f"Missing candle fields: {need - set(df.columns)}")
        for col in ("open", "high", "low", "close", "volume"):
            df[col] = df[col].astype(float)
        df["time"] = df["time"].astype(float)
        df = df.sort_values("time").drop_duplicates(subset=["time"], keep="last").reset_index(drop=True)
        df["dt"] = pd.to_datetime(df["time"].apply(_to_seconds), unit="s", utc=True)
        db.set_state("last_candle_fetch_ts", str(time.time()))
        db.set_state("last_candle_fetch_ok", "1")
        db.set_state("last_candle_error", "")
        return df
    except Exception as e:
        err = f"{pair} {interval}: {e}"
        db.set_state("last_candle_fetch_ok", "0")
        db.set_state("last_candle_error", err)
        prev_fails = int(float(db.get_state().get("api_failure_count", 0)))
        db.set_state("api_failure_count", str(prev_fails + 1))
        db.log_event("ERROR", "market_data", f"Candle fetch failed ({err})")
        raise


def get_latest_price(pair):
    """Return (price, candle_ts_sec, error) from genuine CoinDCX candles."""
    try:
        df = candles(pair, "1m", limit=2)
        last = df.iloc[-1]
        return float(last["close"]), _to_seconds(last["time"]), None
    except Exception as e:
        return None, None, str(e)


def get_prices_for_pairs(pairs):
    """Fetch latest genuine prices for a list of pairs. Missing pairs map to None."""
    prices = {}
    errors = {}
    for p in dict.fromkeys(pairs):
        price, _, err = get_latest_price(p)
        if price is not None:
            prices[p] = price
        else:
            errors[p] = err
    return prices, errors


def is_data_stale(df, interval="1h", max_age_mult=2.5):
    """Check whether candle data is empty or older than max_age_mult * interval."""
    if df is None or df.empty:
        return True, None
    last_ts = _to_seconds(df["time"].iloc[-1])
    interval_sec = INTERVAL_SECONDS.get(interval, 3600)
    age_sec = time.time() - last_ts
    return age_sec > interval_sec * max_age_mult, age_sec


def add_indicators(df):
    """Attach EMA 20, EMA 50, EMA 200, ATR 14, ADX 14 to a candle DataFrame."""
    out = df.copy()
    out["ema20"] = strategy.ema(out["close"], 20)
    out["ema50"] = strategy.ema(out["close"], 50)
    out["ema200"] = strategy.ema(out["close"], 200)
    out["atr14"] = strategy.atr(out, 14)
    out["adx14"] = strategy.adx(out, 14)
    return out


def analyze_signal(h4_closed, h1_closed, s):
    """Run strategy.evaluate on closed candles and extract full diagnostic fields."""
    adx_min = float(s.get("adx_min", 20))
    vol_mult = float(s.get("vol_mult", 1.2))
    sig, a, reason = strategy.evaluate(h4_closed, h1_closed, adx_min=adx_min, vol_mult=vol_mult)

    trend_4h = "UNKNOWN"
    ema_alignment = "UNKNOWN"
    entry_cond = reason
    adx_val = None
    atr_val = float(a) if (a is not None and a == a) else None
    entry_ref = float(h1_closed["close"].iloc[-1]) if not h1_closed.empty else None
    stop_ref = None

    if len(h4_closed) >= 200:
        c4 = h4_closed["close"]
        e50_4 = strategy.ema(c4, 50).iloc[-1]
        e200_4 = strategy.ema(c4, 200).iloc[-1]
        p4 = c4.iloc[-1]
        if p4 > e50_4 and p4 > e200_4:
            trend_4h = "UP"
        elif p4 < e50_4 and p4 < e200_4:
            trend_4h = "DOWN"
        else:
            trend_4h = "NEUTRAL"

    if len(h1_closed) >= 50:
        e20_1 = strategy.ema(h1_closed["close"], 20).iloc[-1]
        e50_1 = strategy.ema(h1_closed["close"], 50).iloc[-1]
        adx_series = strategy.adx(h1_closed, 14)
        adx_last = adx_series.iloc[-1]
        adx_val = float(adx_last) if adx_last == adx_last else None
        if e20_1 > e50_1:
            ema_alignment = "BULLISH (EMA20 > EMA50)"
        elif e20_1 < e50_1:
            ema_alignment = "BEARISH (EMA20 < EMA50)"
        else:
            ema_alignment = "FLAT"

    if sig in ("LONG", "SHORT") and atr_val and atr_val > 0 and entry_ref:
        stop_dist = atr_val * float(s.get("atr_stop_mult", 1.5))
        stop_ref = entry_ref - stop_dist if sig == "LONG" else entry_ref + stop_dist

    return {
        "signal": sig,
        "reason": reason,
        "trend_4h": trend_4h,
        "entry_cond": entry_cond,
        "ema_alignment": ema_alignment,
        "adx_val": adx_val,
        "atr_val": atr_val,
        "entry_ref": entry_ref,
        "stop_ref": stop_ref,
    }


def resample_1h_to_4h(h1_df):
    """Resample genuine 1H OHLCV candles into 4H OHLCV bars with valid ms timestamps."""
    if h1_df is None or h1_df.empty:
        return h1_df
    df = h1_df.copy()
    if "dt" not in df.columns:
        df["dt"] = pd.to_datetime(df["time"].apply(_to_seconds), unit="s", utc=True)
    grouped = df.set_index("dt").resample("4h", origin="epoch")
    res = grouped.agg({
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last",
        "volume": "sum",
    })
    counts = grouped["close"].count()
    res = res[counts == 4].dropna(subset=["open", "high", "low", "close"]).reset_index()
    res["time"] = (res["dt"].dt.as_unit("s").astype("int64") * 1000).astype(float)
    return res[["time", "open", "high", "low", "close", "volume", "dt"]].reset_index(drop=True)


def validate_candle_series(df, interval="1h"):
    """Validate timestamp continuity, duplicates, and OHLCV integrity."""
    if df is None or df.empty:
        return {"ok": False, "total_rows": 0, "error": "Empty candle DataFrame"}

    step_sec = INTERVAL_SECONDS.get(interval, 3600)
    ts_sec = df["time"].apply(_to_seconds)
    diffs = ts_sec.diff().dropna()
    dup_count = int(ts_sec.duplicated().sum())
    missing_gaps = diffs[diffs > step_sec * 1.01]
    gap_count = int(len(missing_gaps))
    missing_bars = int(sum(round(g / step_sec) - 1 for g in missing_gaps))
    invalid_ohlc = int(
        (
            (df["high"] < df["low"])
            | (df["close"] <= 0)
            | (df["volume"] < 0)
            | df[["open", "high", "low", "close", "volume"]].isna().any(axis=1)
        ).sum()
    )
    span_sec = float(ts_sec.iloc[-1] - ts_sec.iloc[0])
    expected_bars = int(round(span_sec / step_sec)) + 1 if span_sec >= 0 else len(df)
    completeness_pct = (len(df) / expected_bars * 100.0) if expected_bars > 0 else 100.0

    return {
        "ok": invalid_ohlc == 0 and dup_count == 0,
        "interval": interval,
        "total_rows": int(len(df)),
        "expected_bars": expected_bars,
        "completeness_pct": round(completeness_pct, 2),
        "start_utc": str(pd.to_datetime(ts_sec.iloc[0], unit="s", utc=True)),
        "end_utc": str(pd.to_datetime(ts_sec.iloc[-1], unit="s", utc=True)),
        "monotonic_increasing": bool(ts_sec.is_monotonic_increasing),
        "duplicate_timestamps": dup_count,
        "gap_count": gap_count,
        "missing_bars": missing_bars,
        "invalid_ohlc": invalid_ohlc,
    }


def fetch_historical_candles(pair, interval="1h", days=365, use_cache=True, cache_dir=None):
    """Paginate CoinDCX /market_data/candles using startTime+endTime and cache locally.
    For '4h', builds from genuine paginated '1h' candles. Never fabricates data.
    """
    if interval == "4h":
        h1_df = fetch_historical_candles(pair, interval="1h", days=days, use_cache=use_cache, cache_dir=cache_dir)
        return resample_1h_to_4h(h1_df)

    if interval not in ("1h", "15m"):
        return candles(pair, interval, limit=1000)

    step_ms = INTERVAL_SECONDS[interval] * 1000
    cdir = cache_dir or CACHE_DIR
    os.makedirs(cdir, exist_ok=True)
    cache_path = os.path.join(cdir, f"{pair}_{interval}.csv")

    end_ms = int(time.time() * 1000)
    start_ms = end_ms - int(days) * 86400 * 1000

    cached_df = None
    if use_cache and os.path.exists(cache_path):
        try:
            cached_df = pd.read_csv(cache_path)
            if not cached_df.empty and float(cached_df["time"].min()) <= start_ms + step_ms:
                if float(cached_df["time"].max()) >= end_ms - 2 * step_ms:
                    cached_df["dt"] = pd.to_datetime(cached_df["time"].apply(_to_seconds), unit="s", utc=True)
                    return cached_df[cached_df["time"] >= start_ms].sort_values("time").reset_index(drop=True)
        except Exception:
            cached_df = None

    chunks = []
    chunk_ms = 999 * step_ms
    cur_end = end_ms
    while cur_end > start_ms:
        cur_start = max(start_ms, cur_end - chunk_ms)
        r = requests.get(
            URL,
            params={"pair": pair, "interval": interval, "limit": 1000, "startTime": cur_start, "endTime": cur_end},
            timeout=20,
        )
        r.raise_for_status()
        data = r.json()
        if not isinstance(data, list) or not data:
            break
        df_chunk = pd.DataFrame(data)
        for col in ("time", "open", "high", "low", "close", "volume"):
            df_chunk[col] = df_chunk[col].astype(float)
        chunks.append(df_chunk[["time", "open", "high", "low", "close", "volume"]])
        earliest_in_chunk = int(df_chunk["time"].min())
        if earliest_in_chunk <= cur_start or len(df_chunk) < 10:
            cur_end = cur_start - 1
        else:
            cur_end = earliest_in_chunk - 1
        time.sleep(0.15)

    if not chunks:
        if cached_df is not None and not cached_df.empty:
            cached_df["dt"] = pd.to_datetime(cached_df["time"].apply(_to_seconds), unit="s", utc=True)
            return cached_df.sort_values("time").reset_index(drop=True)
        raise ValueError(f"No historical candles returned by CoinDCX for {pair} 1h")

    combined = pd.concat(chunks, ignore_index=True)
    if cached_df is not None and not cached_df.empty:
        combined = pd.concat([cached_df[["time", "open", "high", "low", "close", "volume"]], combined], ignore_index=True)

    combined = combined.drop_duplicates(subset=["time"]).sort_values("time").reset_index(drop=True)
    combined.to_csv(cache_path, index=False)
    combined["dt"] = pd.to_datetime(combined["time"].apply(_to_seconds), unit="s", utc=True)
    return combined[combined["time"] >= start_ms].reset_index(drop=True)
