"""Stage 41 — Forensic Investigation of Original S4.4 LONG EMA20 Pullback (Read-Only)."""
import json
import os
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.abspath(__file__))
RERUN_CSV = os.path.join(REPO, "backtest_results", "s4_4_baseline_rerun", "s4_4_rerun_trades.csv")
OUT_DIR = os.path.join(REPO, "backtest_results", "stage41_long_ema20_investigation")
sys.path.insert(0, REPO)

import market_data
import strategy
import run_s4_4_regime_adaptive as s44


def calc_di(df: pd.DataFrame, n: int = 14) -> tuple[pd.Series, pd.Series]:
    up, dn = df["high"].diff(), -df["low"].diff()
    plus = up.where((up > dn) & (up > 0), 0.0)
    minus = dn.where((dn > up) & (dn > 0), 0.0)
    a = strategy.atr(df, n)
    pdi = 100.0 * plus.ewm(alpha=1 / n, adjust=False).mean() / a.replace(0, float("nan"))
    mdi = 100.0 * minus.ewm(alpha=1 / n, adjust=False).mean() / a.replace(0, float("nan"))
    return pdi, mdi


def max_consecutive_losses(pnls: pd.Series) -> int:
    cur, best = 0, 0
    for p in pnls:
        if p <= 0:
            cur += 1
            best = max(best, cur)
        else:
            cur = 0
    return best


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    all_tr = pd.read_csv(RERUN_CSV)
    d_long = all_tr[(all_tr["config"] == "D_Adaptive_Combined") & (all_tr["side"] == "LONG")].copy().reset_index(drop=True)
    b_long = all_tr[all_tr["config"] == "B_Bullish_LONG_Pullback"].copy().reset_index(drop=True)

    assert len(d_long) == 33, f"Expected 33 D LONG trades, got {len(d_long)}"
    assert len(b_long) == 36, f"Expected 36 B LONG trades, got {len(b_long)}"

    h1 = s44.load_btc_1h()
    h4 = market_data.resample_1h_to_4h(h1)
    h4["ts_sec"] = h4["time"].astype(float) / 1000.0

    # Causal 1H & 4H series
    e20_1h = strategy.ema(h1["close"], 20).to_numpy()
    e50_1h = strategy.ema(h1["close"], 50).to_numpy()
    atr_1h = strategy.atr(h1, 14).to_numpy()
    adx_1h = strategy.adx(h1, 14).to_numpy()
    pdi_1h, mdi_1h = calc_di(h1, 14)
    pdi_arr, mdi_arr = pdi_1h.to_numpy(), mdi_1h.to_numpy()

    e50_4h = strategy.ema(h4["close"], 50).to_numpy()
    e200_4h = strategy.ema(h4["close"], 200).to_numpy()
    c4_arr = h4["close"].to_numpy()
    h4_ts = h4["ts_sec"].to_numpy()
    h1_ts = h1["ts_sec"].to_numpy()

    ts_to_i = {pd.to_datetime(ts, unit="s", utc=True).strftime("%Y-%m-%d %H:%M"): idx for idx, ts in enumerate(h1_ts)}

    rows = []
    for idx, tr in d_long.iterrows():
        i = ts_to_i[tr["opened_at_utc"]]
        bts = float(h1_ts[i])
        # Last closed 4H bar strictly available at bts
        j4 = int(np.searchsorted(h4_ts + 10800.0, bts, side="right") - 1)
        # 4H bar at close
        close_ts = pd.Timestamp(tr["closed_at_utc"], tz="UTC").timestamp()
        j4_exit = int(np.searchsorted(h4_ts + 10800.0, close_ts, side="right") - 1)
        exit_regime = s44.h4_regime(float(c4_arr[j4_exit]), float(e50_4h[j4_exit]), float(e200_4h[j4_exit]))

        entry = float(tr["entry"])
        sl = float(tr["sl"])
        qty = float(tr["qty"])
        r_dist = abs(entry - sl)
        mae_r = float(tr["mae_r"])
        mfe_r = float(tr["mfe_r"])
        mae_px = mae_r * r_dist
        mfe_px = mfe_r * r_dist
        planned_risk = abs(float(tr["net_pnl"])) if False else (r_dist * qty + float(tr["fees"]) + float(tr["slippage"]))

        o, h, l, c, v = float(h1["open"].iloc[i]), float(h1["high"].iloc[i]), float(h1["low"].iloc[i]), float(h1["close"].iloc[i]), float(h1["volume"].iloc[i])
        rng = max(1e-9, h - l)
        a14 = float(atr_1h[i])
        e20v = float(e20_1h[i])
        e50v = float(e50_1h[i])
        vol_mean = float(h1["volume"].iloc[i - 20 : i].mean())
        min_low4 = float(h1["low"].iloc[i - 3 : i + 1].min())

        # 4H metrics
        e50_4 = float(e50_4h[j4])
        e200_4 = float(e200_4h[j4])
        e50_4_prev = float(e50_4h[j4 - 5])
        h4_sep_pct = (e50_4 - e200_4) / e200_4 * 100.0
        h4_slope_5b_pct = (e50_4 - e50_4_prev) / e50_4_prev * 100.0
        h4_px_above_e50_pct = (float(c4_arr[j4]) - e50_4) / e50_4 * 100.0

        adx_val = float(adx_1h[i])
        adx_slope = adx_val - float(adx_1h[i - 3])
        pdi = float(pdi_arr[i])
        mdi = float(mdi_arr[i])

        net_pnl = float(tr["pnl"]) if "pnl" in tr else float(tr["net_pnl"])
        is_win = net_pnl > 0
        if is_win:
            loss_cat = "winner_3r"
        elif mfe_r >= 1.5:
            loss_cat = "high_mfe_reversal_ge1_5r"
        elif mfe_r >= 1.0:
            loss_cat = "trend_reversal_ge1_0r"
        elif adx_val >= 25.0:
            loss_cat = "exhausted_trend_adx_ge25"
        elif mfe_r < 0.5:
            loss_cat = "immediate_failed_pullback_lt0_5r"
        else:
            loss_cat = "mid_move_reversal_0_5_1_0r"

        rows.append({
            "trade_id": tr["trade_id"],
            "opened_at_utc": tr["opened_at_utc"],
            "closed_at_utc": tr["closed_at_utc"],
            "month": tr["month"],
            "outcome": "WIN" if is_win else "LOSS",
            "entry": entry,
            "exit": float(tr["exit"]),
            "sl": sl,
            "tp": float(tr["tp"]),
            "sl_dist_pct": round(r_dist / entry * 100.0, 3),
            "qty": qty,
            "notional": float(tr["notional"]),
            "gross_pnl": float(tr["gross_pnl"]),
            "fees": float(tr["fees"]),
            "slippage": float(tr["slippage"]),
            "funding": float(tr["funding"]),
            "net_pnl": net_pnl,
            "realized_r": float(tr["realized_r"]),
            "hold_hrs": float(tr["hold_hrs"]),
            "mae_px": round(mae_px, 2),
            "mfe_px": round(mfe_px, 2),
            "mae_usdt": round(mae_px * qty, 2),
            "mfe_usdt": round(mfe_px * qty, 2),
            "mae_r": mae_r,
            "mfe_r": mfe_r,
            "ema20_dist_pct": round((entry - e20v) / e20v * 100.0, 3),
            "ema20_dist_atr": round((entry - e20v) / a14, 3) if a14 > 0 else 0.0,
            "pullback_depth_atr": round((e20v - min_low4) / a14, 3) if a14 > 0 else 0.0,
            "ema20_50_spread_1h_pct": round((e20v - e50v) / e50v * 100.0, 3),
            "candle_body_pct": round((c - o) / o * 100.0, 3),
            "candle_body_ratio": round(abs(c - o) / rng, 3),
            "upper_wick_ratio": round((h - max(o, c)) / rng, 3),
            "lower_wick_ratio": round((min(o, c) - l) / rng, 3),
            "candle_range_atr": round(rng / a14, 3) if a14 > 0 else 0.0,
            "vol_ratio_sma20": round(v / vol_mean, 3) if vol_mean > 0 else 0.0,
            "adx14": round(adx_val, 2),
            "adx_slope_3b": round(adx_slope, 2),
            "plus_di": round(pdi, 2),
            "minus_di": round(mdi, 2),
            "di_spread": round(pdi - mdi, 2),
            "h4_ema50_200_sep_pct": round(h4_sep_pct, 3),
            "h4_ema50_slope_5b_pct": round(h4_slope_5b_pct, 3),
            "h4_px_above_ema50_pct": round(h4_px_above_e50_pct, 3),
            "h4_exit_regime": exit_regime,
            "h4_left_bullish": bool(exit_regime != "Bullish"),
            "loss_category": loss_cat,
        })

    fdf = pd.DataFrame(rows)
    fdf.to_csv(os.path.join(OUT_DIR, "stage41_trade_forensics.csv"), index=False)

    # Specific deliverable CSVs
    fdf[["trade_id", "outcome", "entry", "sl", "tp", "sl_dist_pct", "net_pnl", "realized_r", "mae_px", "mfe_px", "mae_usdt", "mfe_usdt", "mae_r", "mfe_r", "hold_hrs"]].to_csv(
        os.path.join(OUT_DIR, "stage41_mae_mfe.csv"), index=False
    )

    eq_cols = ["ema20_dist_pct", "ema20_dist_atr", "pullback_depth_atr", "ema20_50_spread_1h_pct", "candle_body_pct", "candle_body_ratio", "upper_wick_ratio", "lower_wick_ratio", "candle_range_atr", "vol_ratio_sma20", "sl_dist_pct", "h4_ema50_200_sep_pct", "h4_ema50_slope_5b_pct", "h4_px_above_ema50_pct"]
    eq_df = fdf.groupby("outcome")[eq_cols].agg(["mean", "median"]).round(3)
    eq_df.to_csv(os.path.join(OUT_DIR, "stage41_entry_quality.csv"))

    def _adx_band(x):
        return "20-25" if x < 25 else ("25-30" if x < 30 else ("30-35" if x < 35 else "35+"))

    fdf["adx_band"] = fdf["adx14"].apply(_adx_band)
    adx_df = fdf.groupby("adx_band", as_index=False).agg(
        trades=("trade_id", "count"),
        wins=("outcome", lambda s: int((s == "WIN").sum())),
        net_pnl=("net_pnl", "sum"),
        avg_r=("realized_r", "mean"),
        avg_mfe_r=("mfe_r", "mean"),
        avg_di_spread=("di_spread", "mean"),
        avg_hold_hrs=("hold_hrs", "mean"),
    )
    adx_df["win_rate_pct"] = (adx_df["wins"] / adx_df["trades"] * 100.0).round(2)
    adx_df.to_csv(os.path.join(OUT_DIR, "stage41_adx_analysis.csv"), index=False)

    mo_df = fdf.groupby("month", as_index=False).agg(
        trades=("trade_id", "count"), wins=("outcome", lambda s: int((s == "WIN").sum())),
        gross_pnl=("gross_pnl", "sum"), fees=("fees", "sum"), slippage=("slippage", "sum"), funding=("funding", "sum"), net_pnl=("net_pnl", "sum")
    )
    mo_df.to_csv(os.path.join(OUT_DIR, "stage41_monthly.csv"), index=False)

    lp_df = fdf[fdf["outcome"] == "LOSS"].groupby("loss_category", as_index=False).agg(
        losses=("trade_id", "count"), gross_pnl=("gross_pnl", "sum"), funding=("funding", "sum"), net_pnl=("net_pnl", "sum"),
        avg_hold_hrs=("hold_hrs", "mean"), avg_mfe_r=("mfe_r", "mean"), avg_adx=("adx14", "mean")
    ).sort_values("net_pnl")
    lp_df.to_csv(os.path.join(OUT_DIR, "stage41_loss_patterns.csv"), index=False)

    # Compare D LONG (33) vs Standalone B LONG (36)
    d_set = set(d_long["opened_at_utc"])
    b_set = set(b_long["opened_at_utc"])
    only_in_b = b_long[b_long["opened_at_utc"].isin(b_set - d_set)][["trade_id", "opened_at_utc", "closed_at_utc", "net_pnl", "adx14", "hold_hrs"]]
    only_in_d = d_long[d_long["opened_at_utc"].isin(d_set - b_set)][["trade_id", "opened_at_utc", "closed_at_utc", "net_pnl", "adx14", "hold_hrs"]]

    # Charts
    fig, axes = plt.subplots(1, 3, figsize=(16, 4.8))
    wins_df = fdf[fdf["outcome"] == "WIN"]
    loss_df = fdf[fdf["outcome"] == "LOSS"]
    axes[0].scatter(loss_df["adx14"], loss_df["mfe_r"], color="#dc2626", alpha=0.8, label="Loss (n=24)")
    axes[0].scatter(wins_df["adx14"], wins_df["mfe_r"], color="#16a34a", alpha=0.85, label="Win (n=9)")
    axes[0].axvline(25.0, color="#64748b", linestyle="--", label="ADX=25")
    axes[0].set_title("ADX(14) vs. MFE(R) — S4.4 LONG (n=33)")
    axes[0].set_xlabel("ADX(14)")
    axes[0].set_ylabel("MFE (R)")
    axes[0].legend()
    axes[0].grid(alpha=0.3)

    adx_order = ["20-25", "25-30", "30-35", "35+"]
    adx_plot = adx_df.set_index("adx_band").reindex(adx_order).fillna(0)
    adx_plot["net_pnl"].plot(kind="bar", ax=axes[1], color=["#16a34a" if v > 0 else "#dc2626" for v in adx_plot["net_pnl"]])
    axes[1].axhline(0, color="#334155", linewidth=1.0)
    axes[1].set_title("S4.4 LONG Net PnL by ADX Band")
    axes[1].set_ylabel("Net PnL (USDT)")
    axes[1].set_xticklabels(adx_order, rotation=0)
    axes[1].grid(axis="y", alpha=0.3)

    lp_df.set_index("loss_category")["net_pnl"].abs().plot(kind="barh", ax=axes[2], color="#dc2626")
    axes[2].set_title("S4.4 LONG Net Loss by Category (USDT)")
    axes[2].set_xlabel("Absolute Net Loss (USDT)")
    axes[2].set_ylabel("")
    axes[2].grid(axis="x", alpha=0.3)
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "stage41_long_diagnostics.png"), dpi=140)
    plt.close()

    summary = {
        "d_long_trades": len(fdf),
        "wins": int((fdf["outcome"] == "WIN").sum()),
        "losses": int((fdf["outcome"] == "LOSS").sum()),
        "win_rate_pct": round(float((fdf["outcome"] == "WIN").mean() * 100.0), 2),
        "gross_pnl": round(float(fdf["gross_pnl"].sum()), 2),
        "fees": round(float(fdf["fees"].sum()), 2),
        "slippage": round(float(fdf["slippage"].sum()), 2),
        "funding": round(float(fdf["funding"].sum()), 2),
        "net_pnl": round(float(fdf["net_pnl"].sum()), 2),
        "max_consecutive_losses": max_consecutive_losses(fdf["net_pnl"]),
        "h4_left_bullish_on_losses": int(loss_df["h4_left_bullish"].sum()),
        "only_in_standalone_b_cnt": len(only_in_b),
        "only_in_standalone_b_net": round(float(only_in_b["net_pnl"].sum()), 2),
        "only_in_combined_d_cnt": len(only_in_d),
        "only_in_combined_d_net": round(float(only_in_d["net_pnl"].sum()), 2),
    }
    with open(os.path.join(OUT_DIR, "stage41_summary.json"), "w") as f:
        json.dump(summary, f, indent=2)

    print("=== STAGE 41 SUMMARY ===", summary)
    print("\n=== ADX BANDS ===")
    print(adx_df.round(2).to_string(index=False))
    print("\n=== LOSS PATTERNS ===")
    print(lp_df.round(2).to_string(index=False))
    print("\n=== WIN vs LOSS ENTRY QUALITY (MEANS) ===")
    print(fdf.groupby("outcome")[["ema20_dist_atr", "pullback_depth_atr", "candle_body_ratio", "vol_ratio_sma20", "sl_dist_pct", "adx14", "di_spread", "h4_ema50_200_sep_pct", "h4_ema50_slope_5b_pct", "hold_hrs", "mae_r", "mfe_r"]].mean().round(3).to_string())
    print("\n=== ONLY IN STANDALONE B (blocked in D) ===")
    print(only_in_b.to_string(index=False))
    print("\n=== ONLY IN COMBINED D (slot shifted by SHORTs) ===")
    print(only_in_d.to_string(index=False))


if __name__ == "__main__":
    main()
