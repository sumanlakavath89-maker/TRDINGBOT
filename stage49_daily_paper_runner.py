"""Stage 49 — Automated Daily Paper Trading & Forward Validation (Model B LONG + Original SHORT, PAPER ONLY)."""
import argparse
import json
import os
import sys
from datetime import datetime, timezone
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

REPO = os.path.dirname(os.path.abspath(__file__))
S47_DIR = os.path.join(REPO, "backtest_results", "stage47_forward_paper_validation")
S48_DIR = os.path.join(REPO, "backtest_results", "stage48_forward_paper_continuation")
OUT_DIR = os.path.join(REPO, "backtest_results", "stage49_automated_daily_paper")
CANDLE_CSV = os.path.join(OUT_DIR, "stage49_candles_1h.csv")
STATE_JSON = os.path.join(OUT_DIR, "stage49_paper_state.json")
LOG_JSONL = os.path.join(OUT_DIR, "stage49_execution_log.jsonl")
ALERTS_CSV = os.path.join(OUT_DIR, "stage49_alerts.csv")
sys.path.insert(0, REPO)

import market_data
import run_s4_4_regime_adaptive as s44
import stage47_paper_validator as s47

PAPER_ONLY = True


def log_event(event: dict) -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    event_out = {"logged_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"), **event}
    with open(LOG_JSONL, "a", encoding="utf-8") as f:
        f.write(json.dumps(event_out) + "\n")


def record_alerts(alerts: list[dict]) -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    df_new = pd.DataFrame(alerts)
    if os.path.exists(ALERTS_CSV):
        df_old = pd.read_csv(ALERTS_CSV)
        df_all = pd.concat([df_old, df_new], ignore_index=True)
    else:
        df_all = df_new
    df_all.to_csv(ALERTS_CSV, index=False)


def bootstrap_candles() -> pd.DataFrame:
    if os.path.exists(CANDLE_CSV):
        return pd.read_csv(CANDLE_CSV)[["time", "open", "high", "low", "close", "volume"]]
    hist = s44.load_btc_1h()[["time", "open", "high", "low", "close", "volume"]]
    s47_raw = pd.read_csv(os.path.join(S47_DIR, "stage47_forward_raw_1h.csv"))[["time", "open", "high", "low", "close", "volume"]]
    s48_raw = pd.read_csv(os.path.join(S48_DIR, "stage48_latest_1h.csv"))[["time", "open", "high", "low", "close", "volume"]]
    comb = pd.concat([hist, s47_raw, s48_raw], ignore_index=True)
    return comb.drop_duplicates(subset=["time"]).sort_values("time").reset_index(drop=True)


def run_daily_cycle(fetch_live: bool = False, candles_override: pd.DataFrame | None = None) -> dict:
    assert PAPER_ONLY is True, "Stage 49 must remain strictly PAPER_ONLY"
    os.makedirs(OUT_DIR, exist_ok=True)

    # Preserve Stage 48 state on first run
    if os.path.exists(STATE_JSON):
        with open(STATE_JSON) as f:
            prev_state = json.load(f)
    else:
        with open(os.path.join(S48_DIR, "stage48_paper_state.json")) as f:
            prev_state = json.load(f)

    prev_last_ts = float(prev_state["last_processed_ts"])
    base_df = bootstrap_candles() if candles_override is None else candles_override.copy()
    alerts = []

    if fetch_live:
        try:
            live = market_data.candles("B-BTC_USDT", "1h", limit=300).iloc[:-1]
            raw_combined = pd.concat([base_df, live[["time", "open", "high", "low", "close", "volume"]]], ignore_index=True)
        except Exception as exc:
            msg = f"CoinDCX API fetch failed: {exc}"
            alerts.append({"ts_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"), "alert_type": "ALERT_API_FAILURE", "detail": msg})
            record_alerts(alerts)
            log_event({"status": "ERROR_API_FAILURE", "detail": msg, "preserved_last_ts": prev_last_ts})
            return {"status": "ERROR_API_FAILURE", "alerts": alerts, "preserved_last_ts": prev_last_ts}
    else:
        raw_combined = base_df.copy()

    # Check duplicates before dedup
    dup_in_feed = int(raw_combined["time"].duplicated().sum())
    if dup_in_feed > 0 and os.path.exists(CANDLE_CSV):
        # Overlap with cached feed is normal on incremental fetch; alert only if duplicate timestamps exist within live alone
        pass

    comb = raw_combined.drop_duplicates(subset=["time"]).sort_values("time").reset_index(drop=True)
    comb.to_csv(CANDLE_CSV, index=False)
    comb["ts_sec"] = comb["time"].astype(float) / 1000.0
    comb["dt"] = pd.to_datetime(comb["ts_sec"], unit="s", utc=True)

    val = market_data.validate_candle_series(comb, interval="1h")
    if val["gap_count"] > 0 or val["missing_bars"] > 0:
        alerts.append({"ts_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"), "alert_type": "ALERT_MISSING_CANDLES", "detail": f"gaps={val['gap_count']}, missing={val['missing_bars']}"})
    if val["duplicate_timestamps"] > 0:
        alerts.append({"ts_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"), "alert_type": "ALERT_DUPLICATE_CANDLES", "detail": f"dups={val['duplicate_timestamps']}"})

    latest_ts = float(comb["ts_sec"].iloc[-1])
    is_first_init = not os.path.exists(STATE_JSON)
    if not is_first_init and latest_ts <= prev_last_ts:
        if alerts:
            record_alerts(alerts)
        log_event({"status": "SKIPPED_NO_NEW_CANDLES", "last_processed_ts": prev_last_ts, "latest_feed_ts": latest_ts})
        return {"status": "SKIPPED_NO_NEW_CANDLES", "last_processed_ts": prev_last_ts, "alerts": alerts}

    # Run full causal forward paper simulation from Stage 47 start
    res = s47.run_forward_paper(comb, forward_start_ts=s47.FORWARD_START_TS, initial_capital=s47.INIT_CAP)
    if res["daily_breaches"] > 0:
        alerts.append({"ts_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"), "alert_type": "ALERT_DAILY_LOSS_LIMIT", "detail": f"breaches={res['daily_breaches']}"})
    if alerts:
        record_alerts(alerts)

    tdf, sdf, eqdf = res["trades_df"], res["signals_df"], res["eq_df"]
    tdf.to_csv(os.path.join(OUT_DIR, "stage49_trades.csv"), index=False)
    sdf.to_csv(os.path.join(OUT_DIR, "stage49_signals.csv"), index=False)
    eqdf.groupby("day", as_index=False).agg(equity_end=("equity", "last"), max_dd_pct=("dd_pct", "max")).to_csv(os.path.join(OUT_DIR, "stage49_daily.csv"), index=False)
    eqdf.groupby("week", as_index=False).agg(equity_end=("equity", "last"), max_dd_pct=("dd_pct", "max")).to_csv(os.path.join(OUT_DIR, "stage49_weekly.csv"), index=False)
    eqdf.groupby("month", as_index=False).agg(equity_end=("equity", "last"), max_dd_pct=("dd_pct", "max")).to_csv(os.path.join(OUT_DIR, "stage49_monthly.csv"), index=False)

    cost_row = {
        "cost_status": "ESTIMATED",
        "closed_trades": len(tdf),
        "base_fee_est": round(float(tdf["base_fee_est"].sum()), 2) if len(tdf) else 0.0,
        "gst_18pct_est": round(float(tdf["gst_18pct_est"].sum()), 2) if len(tdf) else 0.0,
        "slippage_est": round(float(tdf["slippage_est"].sum()), 2) if len(tdf) else 0.0,
        "funding_est": round(float(tdf["funding_est"].sum()), 2) if len(tdf) else 0.0,
        "net_pnl": round(float(tdf["net_pnl"].sum()), 2) if len(tdf) else 0.0,
    }
    pd.DataFrame([cost_row]).to_csv(os.path.join(OUT_DIR, "stage49_costs.csv"), index=False)

    fig, axes = plt.subplots(2, 1, figsize=(10.5, 6.2), sharex=True)
    dt = pd.to_datetime(eqdf["ts"], unit="s", utc=True)
    axes[0].plot(dt, eqdf["equity"], color="#0f172a", linewidth=1.7, label=f"Stage 49 Daily Paper MTM (Eq {eqdf['equity'].iloc[-1]:.2f})")
    axes[0].axhline(s47.INIT_CAP, color="#64748b", linestyle="--", linewidth=0.9)
    axes[0].set_title("Stage 49: Automated Daily Paper Trading (Model B LONG + Original SHORT)")
    axes[0].set_ylabel("Equity (USDT)")
    axes[0].legend()
    axes[0].grid(alpha=0.3)
    axes[1].plot(dt, -eqdf["dd_pct"], color="#dc2626", linewidth=1.3)
    axes[1].set_ylabel("Drawdown (%)")
    axes[1].grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "stage49_equity_and_drawdown.png"), dpi=140)
    plt.close()

    days_elapsed = round((eqdf["ts"].iloc[-1] - eqdf["ts"].iloc[0]) / 86400.0, 2) if len(eqdf) else 0.0
    summary = {
        "paper_only": PAPER_ONLY,
        "schedule_ist": "00:15 IST daily",
        "forward_start_utc": eqdf["dt_utc"].iloc[0] if len(eqdf) else None,
        "forward_end_utc": eqdf["dt_utc"].iloc[-1] if len(eqdf) else None,
        "calendar_days_observed": days_elapsed,
        "target_days": 60,
        "closed_trades": len(tdf),
        "target_trades": 30,
        "mtm_final_equity": float(eqdf["equity"].iloc[-1]) if len(eqdf) else s47.INIT_CAP,
        "max_dd_pct": res["max_dd_pct"],
        "open_position": res["open_pos"],
        "signal_counts": sdf["status"].value_counts().to_dict() if len(sdf) else {},
        "data_integrity": val,
        "alerts_count": len(alerts),
        "costs": cost_row,
        "classification": "B. Needs more observation" if (days_elapsed < 60 or len(tdf) < 30) else "Ready for final evaluation",
    }
    with open(os.path.join(OUT_DIR, "stage49_summary.json"), "w") as f:
        json.dump(summary, f, indent=2)
    with open(STATE_JSON, "w") as f:
        json.dump({"last_processed_ts": res["last_processed_ts"], "paper_only": PAPER_ONLY, "closed_trades": len(tdf)}, f, indent=2)

    log_event({"status": "PROCESSED_OK", "last_processed_ts": res["last_processed_ts"], "mtm_equity": summary["mtm_final_equity"], "closed_trades": len(tdf)})
    return {"status": "PROCESSED_OK", "summary": summary, "alerts": alerts}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true", help="Fetch latest closed 1H candles from CoinDCX.")
    args = parser.parse_args()
    out = run_daily_cycle(fetch_live=args.fetch)
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
