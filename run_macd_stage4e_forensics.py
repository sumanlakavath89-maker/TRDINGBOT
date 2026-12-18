"""Stage 4E — Strictly Read-Only Forensic Analysis of the 38 LONG Trades from Stage 4D."""
import json
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

import market_data
import strategy_macd_exp as smacd
import backtester_macd_exp as bmacd
import backtester_macd_stage3 as s3

OUT_DIR = os.path.join("backtest_results", "macd_stage4e")
TRADES_CSV = os.path.join("backtest_results", "macd_stage4d", "stage4d_long_short_trades.csv")
SUMMARY_JSON = os.path.join("backtest_results", "macd_stage4d", "stage4d_summary.json")
CACHE_15M = os.path.join("data_cache", "B-BTC_USDT_15m.csv")
CACHE_1H = os.path.join("data_cache", "B-BTC_USDT_1h.csv")


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    all_tdf = pd.read_csv(TRADES_CSV)
    with open(SUMMARY_JSON, "r", encoding="utf-8") as f:
        s4d_summary = json.load(f)

    long_df = all_tdf[all_tdf["side"] == "LONG"].copy().reset_index(drop=True)
    assert len(long_df) == 38, f"Expected 38 LONG trades, got {len(long_df)}"

    # Reconcile CSV vs Stage 4D summary
    assert abs(float(long_df["net_pnl"].sum()) - float(s4d_summary["combined_long_breakdown"]["net_pnl"])) < 0.05

    df15 = pd.read_csv(CACHE_15M)
    df1h = pd.read_csv(CACHE_1H)
    h4_df = market_data.resample_1h_to_4h(df1h)

    ind15 = s3.compute_causal_atr_threshold(smacd.precompute_indicators(df15), q=0.33)
    ts15 = bmacd._to_sec(ind15["time"])
    highs15 = ind15["high"].astype(float).values
    lows15 = ind15["low"].astype(float).values
    closes15 = ind15["close"].astype(float).values
    ema20_15 = smacd.ema(ind15["close"], 20).values
    ema50_15 = smacd.ema(ind15["close"], 50).values

    # 4H indicators (strictly causal)
    h4_c = h4_df["close"].astype(float)
    h4_e50 = smacd.ema(h4_c, 50).values
    h4_e200 = smacd.ema(h4_c, 200).values
    h4_sep_arr = np.where(h4_e200 > 0, (h4_e50 - h4_e200) / h4_e200 * 100.0, 0.0)
    h4_close_ts = bmacd._to_sec(h4_df["time"]) + 14400.0

    rows = []
    for _, tr in long_df.iterrows():
        entry_ts = float(tr["entry_ts"])
        exit_ts = float(tr["exit_ts"])
        sig_idx = int(np.searchsorted(ts15, entry_ts - 900.0, side="left"))
        ent_idx = int(np.searchsorted(ts15, entry_ts, side="left"))
        ex_idx = int(np.searchsorted(ts15, exit_ts, side="left"))

        # Latest completed 4H bar at signal close (entry_ts)
        h4_idx = int(np.searchsorted(h4_close_ts, entry_ts, side="right")) - 1
        h4_sep = float(h4_sep_arr[h4_idx]) if h4_idx >= 0 else np.nan
        h4_ext_e50 = ((float(h4_c.iloc[h4_idx]) - float(h4_e50[h4_idx])) / float(h4_e50[h4_idx]) * 100.0) if h4_idx >= 0 else np.nan

        entry_px = float(tr["entry_price"])
        sl = float(tr["stop_loss"])
        r_dist = max(1e-9, entry_px - sl)
        sl_dist_pct = r_dist / entry_px * 100.0

        # MAE & MFE across [ent_idx .. ex_idx]
        w_end = min(len(highs15), max(ent_idx + 1, ex_idx + 1))
        max_h = float(np.max(highs15[ent_idx:w_end]))
        min_l = float(np.min(lows15[ent_idx:w_end]))
        mfe_r = (max_h - entry_px) / r_dist
        mae_r = (entry_px - min_l) / r_dist

        # Prior 24h (96 bars) run-up & resistance proximity
        pre_start = max(0, sig_idx - 96)
        pre_low = float(np.min(lows15[pre_start:sig_idx + 1]))
        pre_high_24h = float(np.max(highs15[pre_start:sig_idx])) if sig_idx > pre_start else entry_px
        runup_24h_pct = (entry_px - pre_low) / pre_low * 100.0 if pre_low > 0 else 0.0
        dist_24h_high_pct = (pre_high_24h - entry_px) / entry_px * 100.0

        # Failed breakout check: closed back below confirmed_swing_high within 2 bars after entry
        sh = float(ind15["confirmed_swing_high"].iloc[sig_idx])
        chk_end = min(len(closes15), ent_idx + 2)
        failed_bo = bool(np.any(closes15[ent_idx:chk_end] < sh))

        # IST hour & session
        dt_ist = pd.to_datetime(entry_ts, unit="s", utc=True).tz_convert(s3.IST)
        dt_utc = pd.to_datetime(entry_ts, unit="s", utc=True)
        h_utc = int(dt_utc.hour)
        sess = "Asia(00-08)" if h_utc < 8 else ("Europe(08-16)" if h_utc < 16 else "US(16-24)")

        atr_pct = float(ind15["atr_pct"].iloc[sig_idx])
        atr_th = float(ind15["atr_pct_thresh"].iloc[sig_idx])
        vol_ratio = float(ind15["volume"].iloc[sig_idx]) / float(ind15["vol_sma"].iloc[sig_idx])
        macd_hist_pct = float(ind15["macd_hist"].iloc[sig_idx]) / entry_px * 100.0
        ema20_ext_atr = (float(closes15[sig_idx]) - float(ema20_15[sig_idx])) / float(ind15["atr14"].iloc[sig_idx])

        rows.append({
            **tr.to_dict(),
            "is_win": bool(float(tr["net_pnl"]) > 0),
            "h4_sep_pct": round(h4_sep, 3),
            "h4_ext_e50_pct": round(h4_ext_e50, 3),
            "sl_dist_pct": round(sl_dist_pct, 3),
            "mfe_r": round(mfe_r, 3),
            "mae_r": round(mae_r, 3),
            "atr_pct": round(atr_pct, 4),
            "atr_above_thresh_ratio": round(atr_pct / atr_th, 3) if atr_th > 0 else np.nan,
            "vol_ratio": round(vol_ratio, 3),
            "macd_hist_pct": round(macd_hist_pct, 4),
            "ema20_ext_atr": round(ema20_ext_atr, 3),
            "runup_24h_pct": round(runup_24h_pct, 3),
            "dist_24h_high_pct": round(dist_24h_high_pct, 3),
            "failed_bo_2bars": failed_bo,
            "session_utc": sess,
            "entry_hour_ist": int(dt_ist.hour),
            "weekday": dt_utc.day_name(),
            "month": dt_utc.strftime("%Y-%m"),
        })

    fdf = pd.DataFrame(rows)
    fdf.to_csv(os.path.join(OUT_DIR, "stage4e_long_forensics.csv"), index=False)

    w = fdf[fdf["is_win"]]
    l = fdf[~fdf["is_win"]]

    # Compare winners vs losers across key variables
    comp_vars = [
        "h4_sep_pct", "h4_ext_e50_pct", "sl_dist_pct", "mfe_r", "mae_r",
        "atr_pct", "vol_ratio", "macd_hist_pct", "ema20_ext_atr", "runup_24h_pct", "holding_hours",
    ]
    comp_rows = []
    for col in comp_vars:
        wv = w[col].dropna().values
        lv = l[col].dropna().values
        _, p_u = stats.mannwhitneyu(wv, lv, alternative="two-sided") if (len(wv) > 1 and len(lv) > 1) else (0.0, 1.0)
        comp_rows.append({
            "variable": col,
            "winners_mean": round(float(np.mean(wv)), 3),
            "winners_median": round(float(np.median(wv)), 3),
            "losers_mean": round(float(np.mean(lv)), 3),
            "losers_median": round(float(np.median(lv)), 3),
            "mw_p_val": round(float(p_u), 4),
        })

    # Top 5 loss drivers (non-exclusive, reported honestly)
    drivers = [
        ("Failed Breakout Within 2 Bars (close < swing_high)", fdf["failed_bo_2bars"]),
        ("Late / Extended Entry (15M > 1.5 ATR above EMA20 OR 24h run-up > 3%)", (fdf["ema20_ext_atr"] > 1.5) | (fdf["runup_24h_pct"] > 3.0)),
        ("Weak/Choppy 4H Bullish Trend (4H EMA50-EMA200 sep < 2.0%)", fdf["h4_sep_pct"] < 2.0),
        ("Stop-Loss Hit (adverse reversal before 2R / cutoff)", fdf["exit_reason"] == "stop_loss"),
        ("US / Late Europe Session Entries (12:00–23:30 IST / >=08:00 UTC)", fdf["session_utc"] != "Asia(00-08)"),
    ]
    driver_rows = []
    for name, mask in drivers:
        l_sub = fdf[(~fdf["is_win"]) & mask]
        w_sub = fdf[fdf["is_win"] & mask]
        driver_rows.append({
            "driver": name,
            "losing_count": int(len(l_sub)),
            "pct_of_27_losers": round(float(len(l_sub) / 27.0 * 100.0), 1),
            "losing_net_pnl": round(float(l_sub["net_pnl"].sum()), 2),
            "winning_count_same_cond": int(len(w_sub)),
            "pct_of_11_winners": round(float(len(w_sub) / 11.0 * 100.0), 1),
            "sample_trade_ids": [int(x) for x in l_sub["trade_id"].head(5).tolist()],
        })
    driver_rows.sort(key=lambda r: r["losing_net_pnl"])

    # Chart
    fig, axes = plt.subplots(1, 3, figsize=(14, 4.5))
    axes[0].scatter(w["mae_r"], w["mfe_r"], color="#10B981", label="Winners (n=11)", alpha=0.85)
    axes[0].scatter(l["mae_r"], l["mfe_r"], color="#EF4444", label="Losers (n=27)", alpha=0.75)
    axes[0].set_title("LONG MAE vs MFE (in R)")
    axes[0].set_xlabel("MAE (R)")
    axes[0].set_ylabel("MFE (R)")
    axes[0].grid(True, alpha=0.3)
    axes[0].legend()

    ex_counts = fdf.groupby(["exit_reason", "is_win"]).size().unstack(fill_value=0)
    ex_counts.plot(kind="bar", ax=axes[1], color=["#EF4444", "#10B981"])
    axes[1].set_title("LONG Exits: Losers vs Winners")
    axes[1].set_ylabel("Trade Count")
    axes[1].tick_params(axis="x", rotation=20)

    sess_pnl = fdf.groupby("session_utc")["net_pnl"].sum()
    sess_pnl.plot(kind="bar", ax=axes[2], color=["#10B981" if v > 0 else "#EF4444" for v in sess_pnl.values])
    axes[2].set_title("LONG Net P&L by UTC Session")
    axes[2].set_ylabel("Net P&L (USDT)")
    axes[2].tick_params(axis="x", rotation=20)

    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "stage4e_long_forensics.png"), dpi=150)
    plt.close(fig)

    summary = {
        "total_long": int(len(fdf)),
        "winners": int(len(w)),
        "losers": int(len(l)),
        "win_rate_pct": round(float(len(w) / len(fdf) * 100.0), 2),
        "net_pnl": round(float(fdf["net_pnl"].sum()), 2),
        "winner_vs_loser_comparison": comp_rows,
        "top_5_loss_drivers": driver_rows,
        "session_breakdown": fdf.groupby("session_utc", as_index=False).agg(trades=("trade_id", "count"), wins=("is_win", "sum"), net_pnl=("net_pnl", "sum")).to_dict("records"),
        "exit_breakdown": fdf.groupby("exit_reason", as_index=False).agg(trades=("trade_id", "count"), wins=("is_win", "sum"), net_pnl=("net_pnl", "sum")).to_dict("records"),
        "monthly_breakdown": fdf.groupby("month", as_index=False).agg(trades=("trade_id", "count"), wins=("is_win", "sum"), net_pnl=("net_pnl", "sum")).to_dict("records"),
    }
    with open(os.path.join(OUT_DIR, "stage4e_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
