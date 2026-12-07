"""Reproducible Stage 3 baseline backtest runner.
Uses genuine CoinDCX historical candles and unmodified strategy.py parameters.
Saves timestamped results under backtest_results/ without overwriting prior runs.
"""
import datetime
import json
import os
import pandas as pd

import db
import backtester
import market_data


def _verify_accounting_and_candles(res):
    checks = {
        "incomplete_candles_excluded": bool(res.get("incomplete_candles_excluded")),
        "accounting_consistent": True,
        "duplicate_trade_timestamps": False,
    }
    tdf = res["trades"]
    if not tdf.empty:
        # Check net_pnl = gross_pnl - fees - slippage - funding for every trade
        recalc = tdf["gross_pnl"] - tdf["fees"] - tdf["slippage"] - tdf["funding"]
        max_diff = float((tdf["pnl"] - recalc).abs().max())
        eq_diff = abs((res["initial_capital"] + float(tdf["pnl"].sum())) - res["final_equity"])
        checks["accounting_consistent"] = (max_diff < 1e-6) and (eq_diff < 1e-6)
        checks["duplicate_trade_timestamps"] = bool(tdf["opened_at"].duplicated().any())
    return checks


def main():
    db.init()
    s = db.get_settings()
    run_ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backtest_results", f"baseline_{run_ts}")
    os.makedirs(out_dir, exist_ok=False)

    # Discover exact available genuine CoinDCX candle range
    pairs = ["B-BTC_USDT", "B-ETH_USDT"]
    account_types = ["spot", "futures"]
    summary_rows = []

    for pair in pairs:
        h1_all = market_data.candles(pair, "1h", limit=1000)
        start_date = h1_all["dt"].iloc[0].strftime("%Y-%m-%d")
        end_date = h1_all["dt"].iloc[-1].strftime("%Y-%m-%d")

        for mtype in account_types:
            cap = float(s["spot_capital"] if mtype == "spot" else s["futures_capital"])
            res = backtester.run_backtest(
                pair=pair,
                market_type=mtype,
                start_date=start_date,
                end_date=end_date,
                initial_capital=cap,
                risk_pct=float(s["risk_pct"]),
                leverage=1.0 if mtype == "spot" else float(s["max_leverage"]),
                fee_pct=float(s["fee_pct"]),
                slippage_pct=float(s["slippage_pct"]),
                funding_rate_pct=float(s["funding_rate_pct"]),
                atr_stop_mult=float(s["atr_stop_mult"]),
                atr_trail_mult=float(s["atr_trail_mult"]),
                adx_min=float(s["adx_min"]),
                vol_mult=float(s["vol_mult"]),
            )
            if not res["ok"]:
                summary_rows.append({"pair": pair, "market_type": mtype, "ok": False, "error": res["error"]})
                continue

            checks = _verify_accounting_and_candles(res)
            trades_path = os.path.join(out_dir, f"{pair}_{mtype}_trades.csv")
            eq_path = os.path.join(out_dir, f"{pair}_{mtype}_equity.csv")
            res["trades"].to_csv(trades_path, index=False)
            res["equity_curve"].to_csv(eq_path, index=False)

            row = {
                "pair": pair,
                "market_type": mtype,
                "ok": True,
                "data_start": str(res["data_start"]),
                "data_end": str(res["data_end"]),
                "h1_candles": res["h1_count"],
                "h4_candles": res["h4_count"],
                "initial_capital": res["initial_capital"],
                "final_equity": res["final_equity"],
                "net_profit": res["net_profit"],
                "total_return_pct": res["total_return_pct"],
                "total_trades": res["total_trades"],
                "win_rate": res["win_rate"],
                "profit_factor": res["profit_factor"],
                "expectancy": res["expectancy"],
                "max_drawdown": res["max_drawdown"],
                "max_drawdown_pct": res["max_drawdown_pct"],
                "avg_win": res["avg_win"],
                "avg_loss": res["avg_loss"],
                "avg_rr": res["avg_rr"],
                **checks,
            }
            summary_rows.append(row)

    summary_path = os.path.join(out_dir, "summary.json")
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump({"run_id": f"baseline_{run_ts}", "settings": s, "results": summary_rows}, f, indent=2, default=str)

    print(f"Saved baseline results to: {out_dir}")
    for r in summary_rows:
        print(json.dumps(r, default=str))


if __name__ == "__main__":
    main()
