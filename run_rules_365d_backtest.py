"""Run 365-day backtest on genuine CoinDCX data with all 7 mandatory trading & risk rules."""
import datetime
import json
import os
import pandas as pd

import db
import market_data
import backtester

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def main():
    db.init()
    s = db.get_settings()
    run_ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_dir = os.path.join(BASE_DIR, "backtest_results", f"rules_365d_{run_ts}")
    os.makedirs(out_dir, exist_ok=False)

    pairs = ["B-BTC_USDT", "B-ETH_USDT"]
    accounts = ["spot", "futures"]
    summary = []

    for pair in pairs:
        h1 = market_data.fetch_historical_candles(pair, interval="1h", days=365, use_cache=True)
        h4 = market_data.resample_1h_to_4h(h1)
        val_1h = market_data.validate_candle_series(h1, "1h")

        warmup_end_dt = h4["dt"].iloc[209] + pd.Timedelta(hours=4)
        active_h1 = h1[h1["dt"] >= warmup_end_dt].reset_index(drop=True)
        start_d = active_h1["dt"].iloc[0].strftime("%Y-%m-%d")
        end_d = active_h1["dt"].iloc[-1].strftime("%Y-%m-%d")

        for mtype in accounts:
            cap = float(s["spot_capital"] if mtype == "spot" else s["futures_capital"])
            res = backtester.run_backtest(
                pair=pair,
                market_type=mtype,
                start_date=start_d,
                end_date=end_d,
                initial_capital=cap,
                risk_pct=0.5,
                daily_loss_pct=5.0,
                leverage=1.0 if mtype == "spot" else float(s["max_leverage"]),
                fee_pct=float(s["fee_pct"]),
                slippage_pct=float(s["slippage_pct"]),
                funding_rate_pct=float(s["funding_rate_pct"]),
                adx_min=float(s["adx_min"]),
                vol_mult=float(s["vol_mult"]),
                h1_df=h1,
                h4_df=h4,
            )
            res["trades"].to_csv(os.path.join(out_dir, f"{pair}_{mtype}_trades.csv"), index=False)
            res["equity_curve"].to_csv(os.path.join(out_dir, f"{pair}_{mtype}_equity.csv"), index=False)

            row = {
                "pair": pair,
                "market_type": mtype,
                "data_coverage_1h": f"{val_1h['start_utc']} -> {val_1h['end_utc']} ({val_1h['total_rows']} bars, {val_1h['completeness_pct']}%)",
                "active_window": f"{start_d} -> {end_d}",
                "initial_capital": cap,
                "final_equity": round(res["final_equity"], 2),
                "total_trades": res["total_trades"],
                "win_rate": round(res["win_rate"], 2) if res["win_rate"] is not None else None,
                "gross_pnl": round(res["gross_pnl"], 2),
                "net_pnl": round(res["net_profit"], 2),
                "total_return_pct": round(res["total_return_pct"], 2),
                "profit_factor": round(res["profit_factor"], 3) if res["profit_factor"] not in (None, float("inf")) else res["profit_factor"],
                "max_drawdown": round(res["max_drawdown"], 2),
                "max_drawdown_pct": round(res["max_drawdown_pct"], 2),
                "daily_loss_breaches": res["daily_loss_breaches"],
                "sl_exits": res["sl_exits"],
                "tp_exits": res["tp_exits"],
                "breakeven_exits": res["breakeven_exits"],
                "daily_loss_exits": res["daily_loss_exits"],
                "total_fees": round(res["total_fees"], 2),
                "total_slippage": round(res["total_slippage"], 2),
                "total_funding": round(res["total_funding"], 2),
            }
            summary.append(row)

    with open(os.path.join(out_dir, "summary.json"), "w", encoding="utf-8") as f:
        json.dump({"run_id": f"rules_365d_{run_ts}", "results": summary}, f, indent=2, default=str)

    print(f"Saved 365-day backtest results to: {out_dir}")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
