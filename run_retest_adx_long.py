"""Runner for Isolated Breakout -> Pullback Retest -> Confirmation LONG Experiment."""
import json
import os
import pandas as pd

import market_data
import backtester_retest_adx_long as rtx

OUT_DIR = os.path.join("backtest_results", "retest_adx_long_exp")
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

    r_no_ext = rtx.run_retest_adx_long_backtest(df15, h4_df, adx_min=30.0, max_ema20_ext_atr=None)
    r_ext15 = rtx.run_retest_adx_long_backtest(df15, h4_df, adx_min=30.0, max_ema20_ext_atr=1.5)

    r_no_ext["trades_df"].to_csv(os.path.join(OUT_DIR, "retest_adx30_no_ext.csv"), index=False)
    r_ext15["trades_df"].to_csv(os.path.join(OUT_DIR, "retest_adx30_ext15.csv"), index=False)

    summary = {}
    for name, r in [("Retest + ADX>30 (No EMA20 Cap)", r_no_ext), ("Retest + ADX>30 (EMA20<=1.5 ATR)", r_ext15)]:
        r["splits"] = _splits(r["trades_df"])
        summary[name] = {k: v for k, v in r.items() if k not in ("trades_df", "equity_curve")}
        v = summary[name]
        print(
            f"{name}: trades={v['total_trades']} (W={v['wins']}, L={v['losses']}, wr={v['win_rate_pct']}%) "
            f"net={v['net_pnl']:+.2f} pf={v['profit_factor']} exp={v['expectancy']:+.2f} "
            f"dd={v['max_drawdown_pct']}% exits={v['exit_breakdown']} splits={v['splits']}"
        )

    with open(os.path.join(OUT_DIR, "retest_adx_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)


if __name__ == "__main__":
    main()
