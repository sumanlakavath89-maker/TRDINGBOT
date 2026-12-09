"""Audit script for rules_365d_20261208_040123 across all 8 checks."""
import json
import os
import pandas as pd
import market_data
import accounting

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RUN_DIR = os.path.join(BASE_DIR, "backtest_results", "rules_365d_20261208_040123")


def main():
    for pair in ("B-BTC_USDT", "B-ETH_USDT"):
        h1 = pd.read_csv(os.path.join(BASE_DIR, "data_cache", f"{pair}_1h.csv"))
        h1["dt"] = pd.to_datetime(h1["time"].astype(float) / 1000.0, unit="s", utc=True)
        h4 = market_data.resample_1h_to_4h(h1)
        val_1h = market_data.validate_candle_series(h1, "1h")
        val_4h = market_data.validate_candle_series(h4, "4h")

        # Check 1: Warmup date
        warmup_end = h4["dt"].iloc[209] + pd.Timedelta(hours=4)
        print(f"=== {pair} | 1H={val_1h['total_rows']} ({val_1h['completeness_pct']}%), 4H={val_4h['total_rows']} ({val_4h['completeness_pct']}%), 4H_210_ready={warmup_end} ===")

        h1_ts = h1.set_index(h1["time"].astype(float) / 1000.0)

        for mtype in ("spot", "futures"):
            tpath = os.path.join(RUN_DIR, f"{pair}_{mtype}_trades.csv")
            epath = os.path.join(RUN_DIR, f"{pair}_{mtype}_equity.csv")
            tdf = pd.read_csv(tpath)
            edf = pd.read_csv(epath)

            # Check 7: Independent P&L, fees, slippage, funding reconciliation
            d = tdf["side"].map({"LONG": 1, "SHORT": -1})
            recalc_gross = (tdf["exit"] - tdf["entry"]) * tdf["qty"] * d
            recalc_fees = (tdf["entry"] + tdf["exit"]) * tdf["qty"] * (0.05 / 100.0)
            recalc_slip = (tdf["entry"] + tdf["exit"]) * tdf["qty"] * (0.05 / 100.0)
            if mtype == "futures":
                recalc_fund = tdf["entry"] * tdf["qty"] * (0.01 / 100.0) * ((tdf["closed_at"] - tdf["opened_at"]) / 28800.0)
            else:
                recalc_fund = 0.0
            recalc_net = recalc_gross - recalc_fees - recalc_slip - recalc_fund

            max_gross_err = float((tdf["gross_pnl"] - recalc_gross).abs().max())
            max_fee_err = float((tdf["fees"] - recalc_fees).abs().max())
            max_slip_err = float((tdf["slippage"] - recalc_slip).abs().max())
            max_fund_err = float((tdf["funding"] - recalc_fund).abs().max())
            max_net_err = float((tdf["pnl"] - recalc_net).abs().max())

            # Check 3: Max daily loss from equity curve
            edf["day"] = pd.to_datetime(edf["ts"], unit="s", utc=True).dt.strftime("%Y-%m-%d")
            day_open_eq = edf.groupby("day")["equity"].first()
            day_min_eq = edf.groupby("day")["equity"].min()
            max_daily_dd_pct = float(((day_min_eq - day_open_eq) / day_open_eq * 100.0).min())

            # Check 4: Worst single-trade loss vs 0.5%
            worst_trade_pct = float((tdf["pnl"] / 5000.0 * 100.0).min())

            # Check 5 & 6: Exit breakdown & gap-through count
            exits = tdf["reason"].value_counts().to_dict()
            gaps = 0
            for _, r in tdf.iterrows():
                if r["reason"] in ("stop", "breakeven") and float(r["closed_at"]) in h1_ts.index:
                    bar = h1_ts.loc[float(r["closed_at"])]
                    if r["side"] == "LONG" and float(bar["open"]) == float(r["exit"]):
                        gaps += 1
                    elif r["side"] == "SHORT" and float(bar["open"]) == float(r["exit"]):
                        gaps += 1

            print(
                f"  {mtype}: trades={len(tdf)}, exits={exits}, gap_fills={gaps}, "
                f"max_daily_dd={max_daily_dd_pct:.2f}%, worst_trade={worst_trade_pct:.2f}%, "
                f"errs(gross={max_gross_err:.1e}, fee={max_fee_err:.1e}, slip={max_slip_err:.1e}, fund={max_fund_err:.1e}, net={max_net_err:.1e})"
            )


if __name__ == "__main__":
    main()
