"""Stage 4I Runner — Compare RSI(14) LONG Models A, B, C vs Stage 4F Baseline LONG."""
import json
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

import market_data
import backtester_macd_stage4f as s4f
import backtester_macd_stage4i as s4i

OUT_DIR = os.path.join("backtest_results", "macd_stage4i")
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
    base_tdf = base["trades_df"]
    base["wins"] = int((base_tdf["net_pnl"] > 0).sum()) if not base_tdf.empty else 0
    base["losses"] = int((base_tdf["net_pnl"] <= 0).sum()) if not base_tdf.empty else 0
    base["splits"] = _splits(base_tdf)
    base["avg_mfe_r"] = None
    base["avg_mae_r"] = None

    models = [
        ("A: RSI 50 Cross", "rsi50", "stage4i_a_rsi50.csv", "#3B82F6"),
        ("B: RSI 30 Recovery", "rsi30", "stage4i_b_rsi30.csv", "#F0B90B"),
        ("C: RSI 40-45 Pullback", "rsi45", "stage4i_c_rsi45.csv", "#10B981"),
    ]

    results = {"Stage 4F Baseline (MACD LONG)": base}
    fig, ax = plt.subplots(figsize=(11, 5))
    eq_b = base["equity_curve"]
    ax.plot(pd.to_datetime(eq_b["ts"], unit="s", utc=True), eq_b["equity"], label=f"4F Baseline ({base['net_pnl']:+.2f})", color="#EF4444")

    for label, mod, csv_name, col in models:
        r = s4i.run_stage4i_rsi_long(df15, h4_df, rsi_model=mod)
        r["trades_df"].to_csv(os.path.join(OUT_DIR, csv_name), index=False)
        r["splits"] = _splits(r["trades_df"])
        results[label] = r
        eq = r["equity_curve"]
        ax.plot(pd.to_datetime(eq["ts"], unit="s", utc=True), eq["equity"], label=f"{label} ({r['net_pnl']:+.2f})", color=col)

    ax.set_title("Stage 4I — RSI(14) LONG Replacement Models vs Stage 4F MACD LONG Baseline")
    ax.set_ylabel("Equity (USDT)")
    ax.grid(True, alpha=0.3)
    ax.legend()
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "stage4i_rsi_long.png"), dpi=150)
    plt.close(fig)

    summary = {k: {sk: sv for sk, sv in v.items() if sk not in ("trades_df", "equity_curve")} for k, v in results.items()}
    with open(os.path.join(OUT_DIR, "stage4i_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    for k, v in summary.items():
        print(
            f"{k}: trades={v['total_trades']} (W={v['wins']}, L={v['losses']}, wr={v['win_rate_pct']}%) "
            f"net={v['net_pnl']:+.2f} pf={v['profit_factor']} exp={v['expectancy']:+.2f} "
            f"dd={v['max_drawdown_pct']}% mfe={v['avg_mfe_r']} mae={v['avg_mae_r']} splits={v['splits']}"
        )


if __name__ == "__main__":
    main()
