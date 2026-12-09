"""Stage 6 — Read-Only MAE/MFE and Trade-Level Diagnostic Audit.
Reads existing Stage 5 trades and cached genuine CoinDCX 1H candles without modifying any rules or data.
"""
import datetime
import json
import os
import pandas as pd

import strategy

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STAGE5_DIR = os.path.join(BASE_DIR, "backtest_results", "stage5_20261208_040935")


def analyze_pair_account(pair, mtype, h1_df, trades_df, out_dir):
    h1 = h1_df.copy()
    h1["ts_sec"] = h1["time"].astype(float) / 1000.0
    ts_to_idx = {float(ts): idx for idx, ts in enumerate(h1["ts_sec"])}

    enriched_rows = []
    for tid, t in trades_df.iterrows():
        open_ts = float(t["opened_at"])
        close_ts = float(t["closed_at"])
        entry = float(t["entry"])
        exit_p = float(t["exit"])
        side = t["side"]
        open_idx = ts_to_idx[open_ts]

        # Reconstruct exact initial R at entry (read-only)
        h1_slice = h1.iloc[: open_idx + 1]
        a_series = strategy.atr(h1_slice, 14)
        atr_val = float(a_series.iloc[-1])
        init_stop, tp, r_dist = strategy.swing_stop_and_tp(h1_slice, side, entry, atr_val)

        # Scan bars strictly after entry up to exit bar inclusive
        bars = h1[(h1["ts_sec"] > open_ts) & (h1["ts_sec"] <= close_ts)]
        if bars.empty:
            max_fav_px = entry
            max_adv_px = entry
        elif side == "LONG":
            max_fav_px = float(bars["high"].max())
            max_adv_px = float(bars["low"].min())
        else:
            max_fav_px = float(bars["low"].min())
            max_adv_px = float(bars["high"].max())

        d = 1 if side == "LONG" else -1
        mfe_dist = max(0.0, (max_fav_px - entry) * d)
        mae_dist = max(0.0, (entry - max_adv_px) * d)
        mfe_r = mfe_dist / r_dist if r_dist > 0 else 0.0
        mae_r = mae_dist / r_dist if r_dist > 0 else 0.0
        mfe_pct = mfe_dist / entry * 100.0
        mae_pct = mae_dist / entry * 100.0
        hold_hrs = (close_ts - open_ts) / 3600.0
        net_r = float(t["pnl"]) / (r_dist * float(t["qty"])) if (r_dist * float(t["qty"])) > 0 else 0.0

        enriched_rows.append({
            "trade_no": tid + 1,
            "pair": pair,
            "market_type": mtype,
            "side": side,
            "opened_at": open_ts,
            "closed_at": close_ts,
            "hold_hrs": round(hold_hrs, 2),
            "entry": entry,
            "exit": exit_p,
            "initial_stop": round(init_stop, 4),
            "tp_target": round(tp, 4),
            "r_dist": round(r_dist, 4),
            "qty": float(t["qty"]),
            "reason": t["reason"],
            "mfe_r": round(mfe_r, 3),
            "mae_r": round(mae_r, 3),
            "mfe_pct": round(mfe_pct, 3),
            "mae_pct": round(mae_pct, 3),
            "reached_1_0r": mfe_r >= 1.0,
            "reached_1_5r": mfe_r >= 1.5,
            "reached_1_8r": mfe_r >= 1.8,
            "reached_2_0r": mfe_r >= 2.0,
            "gross_pnl": round(float(t["gross_pnl"]), 2),
            "fees": round(float(t["fees"]), 2),
            "slippage": round(float(t["slippage"]), 2),
            "funding": round(float(t["funding"]), 2),
            "net_pnl": round(float(t["pnl"]), 2),
            "net_r": round(net_r, 3),
        })

    df = pd.DataFrame(enriched_rows)
    df.to_csv(os.path.join(out_dir, f"{pair}_{mtype}_mae_mfe.csv"), index=False)

    losers = df[df["net_pnl"] <= 0]
    winners = df[df["net_pnl"] > 0]
    sl_losers = df[df["reason"] == "stop"]

    summary = {
        "pair": pair,
        "market_type": mtype,
        "total_trades": int(len(df)),
        "winners": int(len(winners)),
        "losers": int(len(losers)),
        "avg_mfe_r_all": round(float(df["mfe_r"].mean()), 3),
        "avg_mae_r_all": round(float(df["mae_r"].mean()), 3),
        "avg_mfe_pct_all": round(float(df["mfe_pct"].mean()), 3),
        "avg_mae_pct_all": round(float(df["mae_pct"].mean()), 3),
        "avg_mfe_r_losers": round(float(losers["mfe_r"].mean()), 3) if not losers.empty else None,
        "avg_mae_r_winners": round(float(winners["mae_r"].mean()), 3) if not winners.empty else None,
        "losers_mfe_lt_025r": int((losers["mfe_r"] < 0.25).sum()),
        "losers_reached_1_0r": int(losers["reached_1_0r"].sum()),
        "losers_reached_1_5r": int(losers["reached_1_5r"].sum()),
        "losers_reached_1_8r": int(losers["reached_1_8r"].sum()),
        "sl_exits_reached_1_0r": int(sl_losers["reached_1_0r"].sum()),
        "sl_exits_reached_1_5r": int(sl_losers["reached_1_5r"].sum()),
        "avg_hold_hrs_all": round(float(df["hold_hrs"].mean()), 2),
        "avg_hold_hrs_winners": round(float(winners["hold_hrs"].mean()), 2) if not winners.empty else None,
        "avg_hold_hrs_losers": round(float(losers["hold_hrs"].mean()), 2) if not losers.empty else None,
        "total_fees": round(float(df["fees"].sum()), 2),
        "total_slippage": round(float(df["slippage"].sum()), 2),
        "total_funding": round(float(df["funding"].sum()), 2),
        "net_pnl": round(float(df["net_pnl"].sum()), 2),
        "by_direction": {},
    }

    for side, g in df.groupby("side"):
        summary["by_direction"][side] = {
            "trades": int(len(g)),
            "win_rate": round(float((g["net_pnl"] > 0).mean() * 100.0), 2),
            "avg_mfe_r": round(float(g["mfe_r"].mean()), 3),
            "avg_mae_r": round(float(g["mae_r"].mean()), 3),
            "reached_1_0r": int(g["reached_1_0r"].sum()),
            "reached_1_5r": int(g["reached_1_5r"].sum()),
            "reached_1_8r": int(g["reached_1_8r"].sum()),
            "avg_hold_hrs": round(float(g["hold_hrs"].mean()), 2),
            "fees": round(float(g["fees"].sum()), 2),
            "slippage": round(float(g["slippage"].sum()), 2),
            "funding": round(float(g["funding"].sum()), 2),
            "net_pnl": round(float(g["net_pnl"].sum()), 2),
        }
    return summary


def main():
    run_ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_dir = os.path.join(BASE_DIR, "backtest_results", f"stage6_{run_ts}")
    os.makedirs(out_dir, exist_ok=False)

    results = []
    for pair in ("B-BTC_USDT", "B-ETH_USDT"):
        h1_df = pd.read_csv(os.path.join(BASE_DIR, "data_cache", f"{pair}_1h.csv"))
        for mtype in ("spot", "futures"):
            tdf = pd.read_csv(os.path.join(STAGE5_DIR, f"{pair}_{mtype}_trades.csv"))
            results.append(analyze_pair_account(pair, mtype, h1_df, tdf, out_dir))

    with open(os.path.join(out_dir, "stage6_summary.json"), "w", encoding="utf-8") as f:
        json.dump({"run_id": f"stage6_{run_ts}", "results": results}, f, indent=2)

    print(f"Stage 6 MAE/MFE saved to: {out_dir}")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
