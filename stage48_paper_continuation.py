"""Stage 48 — Continue Forward Paper Trading Validation (Model B LONG + Original SHORT, PAPER ONLY)."""
import argparse
import json
import os
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

REPO = os.path.dirname(os.path.abspath(__file__))
S47_DIR = os.path.join(REPO, "backtest_results", "stage47_forward_paper_validation")
OUT_DIR = os.path.join(REPO, "backtest_results", "stage48_forward_paper_continuation")
LATEST_CSV = os.path.join(OUT_DIR, "stage48_latest_1h.csv")
STATE_JSON = os.path.join(OUT_DIR, "stage48_paper_state.json")
sys.path.insert(0, REPO)

import market_data
import run_s4_4_regime_adaptive as s44
import stage47_paper_validator as s47

PAPER_ONLY = True


def load_continuous_forward_candles(fetch_live: bool = False) -> tuple[pd.DataFrame, dict]:
    hist = s44.load_btc_1h()[["time", "open", "high", "low", "close", "volume"]]
    s47_raw = pd.read_csv(os.path.join(S47_DIR, "stage47_forward_raw_1h.csv"))[["time", "open", "high", "low", "close", "volume"]]
    parts = [hist, s47_raw]
    if fetch_live:
        live = market_data.candles("B-BTC_USDT", "1h", limit=300).iloc[:-1]
        live.to_csv(LATEST_CSV, index=False)
    if os.path.exists(LATEST_CSV):
        parts.append(pd.read_csv(LATEST_CSV)[["time", "open", "high", "low", "close", "volume"]])

    comb = pd.concat(parts, ignore_index=True)
    raw_count = len(comb)
    comb = comb.drop_duplicates(subset=["time"]).sort_values("time").reset_index(drop=True)
    comb["ts_sec"] = comb["time"].astype(float) / 1000.0
    comb["dt"] = pd.to_datetime(comb["ts_sec"], unit="s", utc=True)
    val = market_data.validate_candle_series(comb, interval="1h")
    return comb, {"raw_rows_before_dedup": raw_count, "deduped_rows": len(comb), "validation": val}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true", help="Fetch latest closed 1H candles from CoinDCX.")
    args = parser.parse_args()

    assert PAPER_ONLY is True, "Stage 48 must remain strictly PAPER_ONLY"
    os.makedirs(OUT_DIR, exist_ok=True)

    with open(os.path.join(S47_DIR, "stage47_paper_state.json")) as f:
        s47_state = json.load(f)

    h1, dq = load_continuous_forward_candles(fetch_live=args.fetch)
    new_bars_after_s47 = int((h1["ts_sec"] > float(s47_state["last_processed_ts"])).sum())

    # Continuous forward run preserving Stage 47 start, capital, position, and trade history
    res = s47.run_forward_paper(h1, forward_start_ts=s47.FORWARD_START_TS, initial_capital=s47.INIT_CAP)
    tdf, sdf, eqdf = res["trades_df"], res["signals_df"], res["eq_df"]

    tdf.to_csv(os.path.join(OUT_DIR, "stage48_trades.csv"), index=False)
    sdf.to_csv(os.path.join(OUT_DIR, "stage48_signals.csv"), index=False)
    eqdf.groupby("day", as_index=False).agg(equity_end=("equity", "last"), max_dd_pct=("dd_pct", "max")).to_csv(os.path.join(OUT_DIR, "stage48_daily.csv"), index=False)
    eqdf.groupby("week", as_index=False).agg(equity_end=("equity", "last"), max_dd_pct=("dd_pct", "max")).to_csv(os.path.join(OUT_DIR, "stage48_weekly.csv"), index=False)
    eqdf.groupby("month", as_index=False).agg(equity_end=("equity", "last"), max_dd_pct=("dd_pct", "max")).to_csv(os.path.join(OUT_DIR, "stage48_monthly.csv"), index=False)

    # LONG vs SHORT stats
    dir_rows = []
    for side in ["LONG", "SHORT"]:
        sub = tdf[tdf["side"] == side] if len(tdf) else pd.DataFrame()
        w = sub[sub["net_pnl"] > 0] if len(sub) else sub
        l = sub[sub["net_pnl"] <= 0] if len(sub) else sub
        ws = float(w["net_pnl"].sum()) if len(w) else 0.0
        ls = abs(float(l["net_pnl"].sum())) if len(l) else 0.0
        dir_rows.append({
            "side": side,
            "closed_trades": len(sub),
            "win_rate_pct": round(len(w) / len(sub) * 100.0, 2) if len(sub) else 0.0,
            "net_pnl": round(float(sub["net_pnl"].sum()), 2) if len(sub) else 0.0,
            "profit_factor": round(ws / ls, 3) if ls > 0 else (99.0 if ws > 0 else 0.0),
        })

    cost_row = {
        "cost_status": "ESTIMATED",
        "closed_trades": len(tdf),
        "base_fee_est": round(float(tdf["base_fee_est"].sum()), 2) if len(tdf) else 0.0,
        "gst_18pct_est": round(float(tdf["gst_18pct_est"].sum()), 2) if len(tdf) else 0.0,
        "slippage_est": round(float(tdf["slippage_est"].sum()), 2) if len(tdf) else 0.0,
        "funding_est": round(float(tdf["funding_est"].sum()), 2) if len(tdf) else 0.0,
        "net_pnl": round(float(tdf["net_pnl"].sum()), 2) if len(tdf) else 0.0,
    }
    pd.DataFrame([cost_row]).to_csv(os.path.join(OUT_DIR, "stage48_costs.csv"), index=False)

    # Chart
    fig, axes = plt.subplots(2, 1, figsize=(10.5, 6.2), sharex=True)
    dt = pd.to_datetime(eqdf["ts"], unit="s", utc=True)
    axes[0].plot(dt, eqdf["equity"], color="#0f172a", linewidth=1.7, label=f"Stage 48 Continuous MTM (Eq {eqdf['equity'].iloc[-1]:.2f})")
    axes[0].axhline(s47.INIT_CAP, color="#64748b", linestyle="--", linewidth=0.9)
    axes[0].set_title("Stage 48: Continuous Forward Paper Trading (Model B LONG + Original SHORT)")
    axes[0].set_ylabel("Equity (USDT)")
    axes[0].legend()
    axes[0].grid(alpha=0.3)
    axes[1].plot(dt, -eqdf["dd_pct"], color="#dc2626", linewidth=1.3)
    axes[1].set_ylabel("Drawdown (%)")
    axes[1].grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "stage48_equity_and_drawdown.png"), dpi=140)
    plt.close()

    days_elapsed = round((eqdf["ts"].iloc[-1] - eqdf["ts"].iloc[0]) / 86400.0, 2) if len(eqdf) else 0.0
    summary = {
        "paper_only": PAPER_ONLY,
        "inherited_s47_last_ts": s47_state["last_processed_ts"],
        "new_closed_bars_after_s47": new_bars_after_s47,
        "forward_start_utc": eqdf["dt_utc"].iloc[0] if len(eqdf) else None,
        "forward_end_utc": eqdf["dt_utc"].iloc[-1] if len(eqdf) else None,
        "calendar_days_observed": days_elapsed,
        "target_days": 60,
        "closed_trades": len(tdf),
        "target_trades": 30,
        "direction_summary": dir_rows,
        "mtm_final_equity": float(eqdf["equity"].iloc[-1]) if len(eqdf) else s47.INIT_CAP,
        "max_dd_pct": res["max_dd_pct"],
        "open_position": res["open_pos"],
        "signal_counts": sdf["status"].value_counts().to_dict() if len(sdf) else {},
        "data_integrity": dq,
        "costs": cost_row,
        "classification": "B. Needs more observation" if (days_elapsed < 60 or len(tdf) < 30) else "Ready for final evaluation",
    }
    with open(os.path.join(OUT_DIR, "stage48_summary.json"), "w") as f:
        json.dump(summary, f, indent=2)
    with open(STATE_JSON, "w") as f:
        json.dump({"last_processed_ts": res["last_processed_ts"], "paper_only": PAPER_ONLY, "closed_trades": len(tdf)}, f, indent=2)

    print("=== STAGE 48 CONTINUATION SUMMARY ===")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
