"""Runner for Isolated LONG Breakout-Quality Experiment (Individual & Combined Filters)."""
import json
import os
import pandas as pd

import market_data
import backtester_breakout_quality_long as bq

OUT_DIR = os.path.join("backtest_results", "breakout_quality_long_exp")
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

    cfgs = [
        ("Control: 21-Trade Retest Baseline", False, False, False, 1.2, "bq_control_21.csv"),
        ("F1: Breakout ADX > 30 (+DI>-DI)", True, False, False, 1.2, "bq_f1_bo_adx30.csv"),
        ("F2: Breakout -DI < 12", False, True, False, 1.2, "bq_f2_bo_mdi12.csv"),
        ("F3: Breakout MACD Cross + Vol > 1.2x", False, False, True, 1.2, "bq_f3_bo_macd_vol.csv"),
        ("F4: Retest Vol > 1.5x SMA20", False, False, False, 1.5, "bq_f4_rt_vol15.csv"),
        ("Combined: All 7 Conditions", True, True, True, 1.5, "bq_combined_all7.csv"),
    ]

    summary = {}
    for label, f1, f2, f3, rt_v, csv_name in cfgs:
        r = bq.run_breakout_quality_long(
            df15, h4_df,
            require_bo_adx30=f1,
            require_bo_mdi_lt12=f2,
            require_bo_macd_and_vol12=f3,
            retest_vol_mult=rt_v,
        )
        r["trades_df"].to_csv(os.path.join(OUT_DIR, csv_name), index=False)
        r["splits"] = _splits(r["trades_df"])
        summary[label] = {k: v for k, v in r.items() if k not in ("trades_df", "equity_curve")}
        v = summary[label]
        print(
            f"{label}: trades={v['total_trades']} (W={v['wins']}, L={v['losses']}, wr={v['win_rate_pct']}%) "
            f"net={v['net_pnl']:+.2f} pf={v['profit_factor']} exp={v['expectancy']:+.2f} "
            f"dd={v['max_drawdown_pct']}% splits={v['splits']}"
        )

    with open(os.path.join(OUT_DIR, "breakout_quality_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)


if __name__ == "__main__":
    main()
