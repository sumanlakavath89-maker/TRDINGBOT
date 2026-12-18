"""Runner for Isolated MACD + ADX(14) LONG Experiment (20, 25, 30) vs MACD-Only & ADX-Only Baselines."""
import json
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

import market_data
import backtester_macd_stage4f as s4f
import backtester_macd_adx_long_exp as macd_adx

OUT_DIR = os.path.join("backtest_results", "macd_adx_long_exp")
ADX_ONLY_JSON = os.path.join("backtest_results", "adx_long_exp", "adx_long_summary.json")
CACHE_15M = os.path.join("data_cache", "B-BTC_USDT_15m.csv")
CACHE_1H = os.path.join("data_cache", "B-BTC_USDT_1h.csv")

TRAIN_END = pd.Timestamp("2026-05-31 23:59:59+00:00").timestamp()
VAL_END = pd.Timestamp("2026-08-31 23:59:59+00:00").timestamp()


def _splits(tdf: pd.DataFrame) -> dict:
    if tdf.empty:
        return {"Train": 0.0, "Validation": 0.0, "OOS": 0.0}
    return {
        "Train": round(float(tdf.loc[tdf["entry_ts"] <= TRAIN_END, "net_pnl"].sum()), 2),
        "Validation": round(float(tdf.loc[(tdf["entry_ts"] > TRAIN_END) & (tdf["entry_ts"] <= VAL_END), "net_pnl"].sum()), 2),
        "OOS": round(float(tdf.loc[tdf["entry_ts"] > VAL_END, "net_pnl"].sum()), 2),
    }


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    df15 = pd.read_csv(CACHE_15M)
    df1h = pd.read_csv(CACHE_1H)
    h4_df = market_data.resample_1h_to_4h(df1h)

    base = s4f.run_stage4f_long_backtest(df15, h4_df, use_ema20_ext_filter=False, use_two_bar_bo=False)
    base["wins"] = int((base["trades_df"]["net_pnl"] > 0).sum())
    base["losses"] = int((base["trades_df"]["net_pnl"] <= 0).sum())
    base["splits"] = _splits(base["trades_df"])

    with open(ADX_ONLY_JSON, "r", encoding="utf-8") as f:
        adx_only = json.load(f)

    results = {"MACD-Only Baseline (4F-A)": base}
    fig, ax = plt.subplots(figsize=(11, 5))
    ax.plot(pd.to_datetime(base["equity_curve"]["ts"], unit="s", utc=True), base["equity_curve"]["equity"], label=f"MACD-Only ({base['net_pnl']:+.2f})", color="#EF4444")

    for thresh, col in [(20.0, "#3B82F6"), (25.0, "#F0B90B"), (30.0, "#10B981")]:
        label = f"MACD + ADX > {int(thresh)} (+DI>-DI)"
        r = macd_adx.run_macd_adx_long_backtest(df15, h4_df, adx_min=thresh, require_bullish_candle=False, be_r=1.8)
        r["trades_df"].to_csv(os.path.join(OUT_DIR, f"macd_adx_{int(thresh)}_long.csv"), index=False)
        r["splits"] = _splits(r["trades_df"])
        results[label] = r
        eq = r["equity_curve"]
        ax.plot(pd.to_datetime(eq["ts"], unit="s", utc=True), eq["equity"], label=f"{label} ({r['net_pnl']:+.2f})", color=col)

    r_all = macd_adx.run_macd_adx_long_backtest(df15, h4_df, adx_min=30.0, require_bullish_candle=True, be_r=1.8)
    r_all["trades_df"].to_csv(os.path.join(OUT_DIR, "macd_adx_30_bullcandle_long.csv"), index=False)
    r_all["splits"] = _splits(r_all["trades_df"])
    results["All-Confirmations (ADX>30 + BullCandle)"] = r_all
    eq_all = r_all["equity_curve"]
    ax.plot(pd.to_datetime(eq_all["ts"], unit="s", utc=True), eq_all["equity"], label=f"All-Confirm ({r_all['net_pnl']:+.2f})", color="#8B5CF6", linestyle="--")

    r_ext = macd_adx.run_macd_adx_long_backtest(df15, h4_df, adx_min=30.0, require_bullish_candle=True, max_ema20_ext_atr=1.5, be_r=1.8)
    r_ext["trades_df"].to_csv(os.path.join(OUT_DIR, "macd_adx_30_ema20ext15_long.csv"), index=False)
    r_ext["splits"] = _splits(r_ext["trades_df"])
    results["All-Confirm + EMA20 Ext <= 1.5 ATR"] = r_ext

    ax.set_title("MACD + ADX(14) LONG Experiment vs MACD-Only Baseline")
    ax.set_ylabel("Equity (USDT)")
    ax.grid(True, alpha=0.3)
    ax.legend()
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "macd_adx_long_exp.png"), dpi=150)
    plt.close(fig)

    summary = {
        "macd_adx_results": {k: {sk: sv for sk, sv in v.items() if sk not in ("trades_df", "equity_curve")} for k, v in results.items()},
        "adx_only_baselines": adx_only,
    }
    with open(os.path.join(OUT_DIR, "macd_adx_long_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    for k, v in summary["macd_adx_results"].items():
        print(
            f"{k}: trades={v['total_trades']} (W={v['wins']}, L={v['losses']}, wr={v['win_rate_pct']}%) "
            f"net={v['net_pnl']:+.2f} pf={v['profit_factor']} exp={v['expectancy']:+.2f} "
            f"dd={v['max_drawdown_pct']}% exits={v['exit_breakdown']} splits={v['splits']}"
        )


if __name__ == "__main__":
    main()
