"""Runner for Isolated ADX(14) LONG Entry Experiment (20, 25, 30) vs Baseline LONG."""
import json
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

import market_data
import backtester_macd_stage4f as s4f
import backtester_adx_long_exp as adx_exp

OUT_DIR = os.path.join("backtest_results", "adx_long_exp")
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

    results = {"Baseline LONG (4F-A)": base}
    fig, ax = plt.subplots(figsize=(11, 5))
    ax.plot(pd.to_datetime(base["equity_curve"]["ts"], unit="s", utc=True), base["equity_curve"]["equity"], label=f"Baseline LONG ({base['net_pnl']:+.2f})", color="#EF4444")

    for thresh, col in [(20.0, "#3B82F6"), (25.0, "#F0B90B"), (30.0, "#10B981")]:
        label = f"ADX > {int(thresh)} (+DI>-DI, +1.8R BE)"
        r = adx_exp.run_adx_long_backtest(df15, h4_df, adx_min=thresh, be_r=1.8)
        r["trades_df"].to_csv(os.path.join(OUT_DIR, f"adx_{int(thresh)}_long.csv"), index=False)
        r["splits"] = _splits(r["trades_df"])
        results[label] = r
        eq = r["equity_curve"]
        ax.plot(pd.to_datetime(eq["ts"], unit="s", utc=True), eq["equity"], label=f"{label} ({r['net_pnl']:+.2f})", color=col)

    ax.set_title("ADX(14) LONG Entry Experiment (20 / 25 / 30, +DI > -DI, +1.8R BE) vs Baseline LONG")
    ax.set_ylabel("Equity (USDT)")
    ax.grid(True, alpha=0.3)
    ax.legend()
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "adx_long_exp.png"), dpi=150)
    plt.close(fig)

    summary = {k: {sk: sv for sk, sv in v.items() if sk not in ("trades_df", "equity_curve")} for k, v in results.items()}
    with open(os.path.join(OUT_DIR, "adx_long_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    for k, v in summary.items():
        print(
            f"{k}: trades={v['total_trades']} (W={v['wins']}, L={v['losses']}, wr={v['win_rate_pct']}%) "
            f"net={v['net_pnl']:+.2f} pf={v['profit_factor']} exp={v['expectancy']:+.2f} "
            f"dd={v['max_drawdown_pct']}% exits={v['exit_breakdown']} splits={v['splits']}"
        )


if __name__ == "__main__":
    main()
