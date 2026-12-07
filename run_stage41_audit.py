"""Stage 4.1 — Independent Backtest Integrity Audit Script."""
import json
import os
import pandas as pd
import db
import market_data
import backtester

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STAGE4_DIR = os.path.join(BASE_DIR, "backtest_results", "stage4_20261207_162608")


def audit_task1_pnl_reconciliation():
    print("=== TASK 1: P&L RECONCILIATION (IS + VAL + OOS vs FULL) ===")
    with open(os.path.join(STAGE4_DIR, "stage4_summary.json")) as f:
        s4 = json.load(f)

    splits = s4["split_results"]
    for pair in ("B-BTC_USDT", "B-ETH_USDT"):
        for mtype in ("spot", "futures"):
            rows = {r["window"]: r for r in splits if r["pair"] == pair and r["market_type"] == mtype}
            is_net = rows["IS (50%)"]["net_profit"]
            val_net = rows["VAL (25%)"]["net_profit"]
            oos_net = rows["OOS (25%)"]["net_profit"]
            full_net = rows["FULL_POST_WARMUP"]["net_profit"]
            is_tr = rows["IS (50%)"]["total_trades"]
            val_tr = rows["VAL (25%)"]["total_trades"]
            oos_tr = rows["OOS (25%)"]["total_trades"]
            full_tr = rows["FULL_POST_WARMUP"]["total_trades"]

            # Check full_trades.csv for end_of_backtest or boundary trades
            full_csv = os.path.join(STAGE4_DIR, f"{pair}_{mtype}_full_trades.csv")
            tdf = pd.read_csv(full_csv)
            d = tdf["side"].map({"LONG": 1, "SHORT": -1})
            recalc_net = (tdf["exit"] - tdf["entry"]) * tdf["qty"] * d - tdf["fees"] - tdf["slippage"] - tdf["funding"]
            max_err = float((tdf["pnl"] - recalc_net).abs().max())
            eob_cnt = int((tdf["reason"] == "end_of_backtest").sum())

            print(
                f"{pair} {mtype}: IS({is_tr})={is_net:+.2f} + VAL({val_tr})={val_net:+.2f} + OOS({oos_tr})={oos_net:+.2f} "
                f"= {is_net+val_net+oos_net:+.2f} (trades={is_tr+val_tr+oos_tr}) | "
                f"FULL({full_tr})={full_net:+.2f} | diff={full_net - (is_net+val_net+oos_net):+.2f} | "
                f"trade_recalc_max_err={max_err:.2e} | full_eob_closes={eob_cnt}"
            )


def audit_task2_4h_completion():
    print("\n=== TASK 2: 4H CANDLE COMPLETION & PARTIAL BUCKETS ===")
    for pair in ("B-BTC_USDT", "B-ETH_USDT"):
        h1 = pd.read_csv(os.path.join(BASE_DIR, "data_cache", f"{pair}_1h.csv"))
        h1["dt"] = pd.to_datetime(h1["time"] / 1000.0, unit="s", utc=True)
        counts = h1.set_index("dt").resample("4h", origin="epoch")["close"].count()
        partial = counts[counts < 4]
        print(f"{pair}: total 4H buckets={len(counts)}, partial (<4 1H bars)={len(partial)}")
        if not partial.empty:
            print("  Partial buckets:", partial.to_dict())


def audit_task3_execution_integrity():
    print("\n=== TASK 3: EXECUTION INTEGRITY (SAME-BAR REENTRY, OVERLAPS, GAPS) ===")
    for pair in ("B-BTC_USDT", "B-ETH_USDT"):
        h1 = pd.read_csv(os.path.join(BASE_DIR, "data_cache", f"{pair}_1h.csv"))
        h1_map = h1.set_index(h1["time"] / 1000.0)[["open", "high", "low", "close"]].to_dict("index")
        for mtype in ("spot", "futures"):
            tdf = pd.read_csv(os.path.join(STAGE4_DIR, f"{pair}_{mtype}_full_trades.csv"))
            same_bar = int((tdf["opened_at"].iloc[1:].values == tdf["closed_at"].iloc[:-1].values).sum())
            overlap = int((tdf["opened_at"].iloc[1:].values < tdf["closed_at"].iloc[:-1].values).sum())
            gap_through = 0
            for _, row in tdf.iterrows():
                if row["reason"] != "stop":
                    continue
                bar = h1_map.get(float(row["closed_at"]))
                if bar:
                    if row["side"] == "LONG" and bar["open"] < row["exit"]:
                        gap_through += 1
                    elif row["side"] == "SHORT" and bar["open"] > row["exit"]:
                        gap_through += 1
            print(f"{pair} {mtype}: trades={len(tdf)}, same_bar_reentries={same_bar}, overlaps={overlap}, gap_through_stops={gap_through}")


def audit_task4_reproduce():
    print("\n=== TASK 4: INDEPENDENT REPRODUCTION ON CACHED DATA ===")
    db.init()
    s = db.get_settings()
    with open(os.path.join(STAGE4_DIR, "stage4_summary.json")) as f:
        s4 = json.load(f)
    saved_full = {
        (r["pair"], r["market_type"]): r
        for r in s4["split_results"]
        if r["window"] == "FULL_POST_WARMUP"
    }
    for pair in ("B-BTC_USDT", "B-ETH_USDT"):
        h1 = pd.read_csv(os.path.join(BASE_DIR, "data_cache", f"{pair}_1h.csv"))
        h1["dt"] = pd.to_datetime(h1["time"] / 1000.0, unit="s", utc=True)
        h4 = market_data.resample_1h_to_4h(h1)
        for mtype in ("spot", "futures"):
            ref = saved_full[(pair, mtype)]
            cap = float(s["spot_capital"] if mtype == "spot" else s["futures_capital"])
            res = backtester.run_backtest(
                pair=pair, market_type=mtype,
                start_date=ref["start_date"], end_date=ref["end_date"],
                initial_capital=cap, risk_pct=float(s["risk_pct"]),
                leverage=1.0 if mtype == "spot" else float(s["max_leverage"]),
                fee_pct=float(s["fee_pct"]), slippage_pct=float(s["slippage_pct"]),
                funding_rate_pct=float(s["funding_rate_pct"]),
                atr_stop_mult=float(s["atr_stop_mult"]), atr_trail_mult=float(s["atr_trail_mult"]),
                adx_min=float(s["adx_min"]), vol_mult=float(s["vol_mult"]),
                h1_df=h1, h4_df=h4,
            )
            print(
                f"{pair} {mtype}: saved_net={ref['net_profit']} vs repro_net={round(res['net_profit'],2)} | "
                f"saved_trades={ref['total_trades']} vs repro_trades={res['total_trades']}"
            )


if __name__ == "__main__":
    audit_task1_pnl_reconciliation()
    audit_task2_4h_completion()
    audit_task3_execution_integrity()
    audit_task4_reproduce()
