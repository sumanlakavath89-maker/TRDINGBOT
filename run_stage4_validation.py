"""Stage 4 — Historical Data Expansion (365d), IS/VAL/OOS & Walk-Forward Validation."""
import datetime
import json
import os
import pandas as pd

import db
import market_data
import backtester


def _summarize_res(res):
    if not res.get("ok"):
        return {"ok": False, "error": res.get("error")}
    tdf = res["trades"]
    long_cnt = int((tdf["side"] == "LONG").sum()) if not tdf.empty else 0
    short_cnt = int((tdf["side"] == "SHORT").sum()) if not tdf.empty else 0
    total_fees = float(tdf["fees"].sum()) if not tdf.empty else 0.0
    total_slip = float(tdf["slippage"].sum()) if not tdf.empty else 0.0
    total_fund = float(tdf["funding"].sum()) if not tdf.empty else 0.0
    return {
        "ok": True,
        "total_trades": res["total_trades"],
        "long_trades": long_cnt,
        "short_trades": short_cnt,
        "net_profit": round(float(res["net_profit"]), 2),
        "total_return_pct": round(float(res["total_return_pct"]), 2),
        "win_rate": round(float(res["win_rate"]), 2) if res["win_rate"] is not None else None,
        "profit_factor": round(float(res["profit_factor"]), 3) if res["profit_factor"] not in (None, float("inf")) else res["profit_factor"],
        "expectancy": round(float(res["expectancy"]), 2) if res["expectancy"] is not None else None,
        "max_drawdown": round(float(res["max_drawdown"]), 2),
        "max_drawdown_pct": round(float(res["max_drawdown_pct"]), 2),
        "avg_win": round(float(res["avg_win"]), 2) if res["avg_win"] is not None else None,
        "avg_loss": round(float(res["avg_loss"]), 2) if res["avg_loss"] is not None else None,
        "avg_rr": round(float(res["avg_rr"]), 2) if res["avg_rr"] is not None else None,
        "total_fees": round(total_fees, 2),
        "total_slippage": round(total_slip, 2),
        "total_funding": round(total_fund, 2),
    }


def main():
    db.init()
    s = db.get_settings()
    run_ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backtest_results", f"stage4_{run_ts}")
    os.makedirs(out_dir, exist_ok=False)

    pairs = ["B-BTC_USDT", "B-ETH_USDT"]
    account_types = ["spot", "futures"]
    days = 365

    data_quality = {}
    split_results = []
    walk_forward_results = []
    cost_sensitivity = []

    for pair in pairs:
        h1 = market_data.fetch_historical_candles(pair, interval="1h", days=days, use_cache=True)
        h4 = market_data.resample_1h_to_4h(h1)

        data_quality[pair] = {
            "1h": market_data.validate_candle_series(h1, "1h"),
            "4h": market_data.validate_candle_series(h4, "4h"),
        }

        # Chronological split after 35-day (210 x 4h) warmup
        warmup_end_dt = h4["dt"].iloc[209] + pd.Timedelta(hours=4)
        active_h1 = h1[h1["dt"] >= warmup_end_dt].reset_index(drop=True)
        n = len(active_h1)
        is_end_idx = int(n * 0.50)
        val_end_idx = int(n * 0.75)

        is_start = active_h1["dt"].iloc[0].strftime("%Y-%m-%d")
        is_end = active_h1["dt"].iloc[is_end_idx].strftime("%Y-%m-%d")
        val_start = (active_h1["dt"].iloc[is_end_idx] + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        val_end = active_h1["dt"].iloc[val_end_idx].strftime("%Y-%m-%d")
        oos_start = (active_h1["dt"].iloc[val_end_idx] + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        oos_end = active_h1["dt"].iloc[-1].strftime("%Y-%m-%d")
        full_end = oos_end

        split_windows = [
            ("IS (50%)", is_start, is_end),
            ("VAL (25%)", val_start, val_end),
            ("OOS (25%)", oos_start, oos_end),
            ("FULL_POST_WARMUP", is_start, full_end),
        ]

        # Rolling 30-day walk-forward windows
        wf_windows = []
        cur_dt = pd.Timestamp(is_start, tz="UTC")
        end_dt_ts = pd.Timestamp(full_end, tz="UTC")
        idx_w = 1
        while cur_dt < end_dt_ts:
            nxt_dt = min(cur_dt + pd.Timedelta(days=29), end_dt_ts)
            wf_windows.append((f"WF_{idx_w}", cur_dt.strftime("%Y-%m-%d"), nxt_dt.strftime("%Y-%m-%d")))
            cur_dt = nxt_dt + pd.Timedelta(days=1)
            idx_w += 1

        for mtype in account_types:
            cap = float(s["spot_capital"] if mtype == "spot" else s["futures_capital"])
            common_kw = dict(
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

            # 1. IS / VAL / OOS / FULL
            wf_split = backtester.run_walk_forward(pair, mtype, h1, h4, split_windows, **common_kw)
            for item in wf_split:
                summary = _summarize_res(item)
                split_results.append({
                    "pair": pair,
                    "market_type": mtype,
                    "window": item["window"],
                    "start_date": item["start_date"],
                    "end_date": item["end_date"],
                    **summary,
                })
                if item["window"] == "OOS (25%)" and item.get("ok"):
                    item["trades"].to_csv(os.path.join(out_dir, f"{pair}_{mtype}_oos_trades.csv"), index=False)
                if item["window"] == "FULL_POST_WARMUP" and item.get("ok"):
                    item["trades"].to_csv(os.path.join(out_dir, f"{pair}_{mtype}_full_trades.csv"), index=False)

            # 2. Rolling 30-day Walk-Forward
            wf_rolling = backtester.run_walk_forward(pair, mtype, h1, h4, wf_windows, **common_kw)
            for item in wf_rolling:
                walk_forward_results.append({
                    "pair": pair,
                    "market_type": mtype,
                    "window": item["window"],
                    "start_date": item["start_date"],
                    "end_date": item["end_date"],
                    **_summarize_res(item),
                })

            # 3. Cost sensitivity (1.0x, 1.5x, 2.0x) on FULL_POST_WARMUP and OOS (25%)
            for mult in (1.0, 1.5, 2.0):
                for lbl, sd, ed in [("FULL_POST_WARMUP", is_start, full_end), ("OOS (25%)", oos_start, oos_end)]:
                    kw = {
                        **common_kw,
                        "fee_pct": float(s["fee_pct"]) * mult,
                        "slippage_pct": float(s["slippage_pct"]) * mult,
                    }
                    res = backtester.run_backtest(pair, mtype, sd, ed, h1_df=h1, h4_df=h4, **kw)
                    cost_sensitivity.append({
                        "pair": pair,
                        "market_type": mtype,
                        "window": lbl,
                        "cost_mult": mult,
                        **_summarize_res(res),
                    })

    report = {
        "run_id": f"stage4_{run_ts}",
        "data_quality": data_quality,
        "split_results": split_results,
        "walk_forward_results": walk_forward_results,
        "cost_sensitivity": cost_sensitivity,
    }
    with open(os.path.join(out_dir, "stage4_summary.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, default=str)

    print(f"Stage 4 results saved to: {out_dir}")
    print("DATA_QUALITY:", json.dumps(data_quality, indent=2))
    print("SPLIT_RESULTS:", json.dumps(split_results, indent=2))
    print("COST_SENSITIVITY:", json.dumps(cost_sensitivity, indent=2))


if __name__ == "__main__":
    main()
