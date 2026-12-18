"""Stage 4B Runner — Exp D1 Without Daily Limit vs Exp D1 With 5% IST Daily Loss Limit."""
import json
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

import market_data
import backtester_macd_stage4b as s4b

OUT_DIR = os.path.join("backtest_results", "macd_stage4b")
CACHE_15M = os.path.join("data_cache", "B-BTC_USDT_15m.csv")
CACHE_1H = os.path.join("data_cache", "B-BTC_USDT_1h.csv")

TRAIN_END = pd.Timestamp("2026-05-31 23:59:59+00:00").timestamp()
VAL_END = pd.Timestamp("2026-08-31 23:59:59+00:00").timestamp()


def _split_metrics(tdf: pd.DataFrame) -> dict:
    if tdf.empty:
        return {"Train": 0.0, "Validation": 0.0, "OOS": 0.0}
    return {
        "Train": round(float(tdf.loc[tdf["entry_ts"] <= TRAIN_END, "net_pnl"].sum()), 2),
        "Validation": round(float(tdf.loc[(tdf["entry_ts"] > TRAIN_END) & (tdf["entry_ts"] <= VAL_END), "net_pnl"].sum()), 2),
        "OOS": round(float(tdf.loc[tdf["entry_ts"] > VAL_END, "net_pnl"].sum()), 2),
    }


def _max_consec_losses(tdf: pd.DataFrame) -> int:
    m, c = 0, 0
    for v in tdf["net_pnl"].values if not tdf.empty else []:
        if v <= 0:
            c += 1
            m = max(m, c)
        else:
            c = 0
    return int(m)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    df15 = pd.read_csv(CACHE_15M)
    df1h = pd.read_csv(CACHE_1H)
    h4_df = market_data.resample_1h_to_4h(df1h)

    res_a = s4b.run_stage4b_backtest(df15, h4_df, daily_loss_pct=None)
    res_b = s4b.run_stage4b_backtest(df15, h4_df, daily_loss_pct=5.0)

    res_a["trades_df"].to_csv(os.path.join(OUT_DIR, "stage4b_a_nolimit.csv"), index=False)
    res_b["trades_df"].to_csv(os.path.join(OUT_DIR, "stage4b_b_5pct_limit.csv"), index=False)

    for r in (res_a, res_b):
        r["splits"] = _split_metrics(r["trades_df"])
        r["max_consec_losses"] = _max_consec_losses(r["trades_df"])

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11, 7), sharex=True)
    for label, r, col in [("A: No Daily Limit", res_a, "#10B981"), ("B: 5% IST Daily Limit", res_b, "#F0B90B")]:
        eq = r["equity_curve"]
        dts = pd.to_datetime(eq["ts"], unit="s", utc=True)
        ax1.plot(dts, eq["equity"], label=f"{label} ({r['net_pnl']:+.2f})", color=col)
        ax2.plot(dts, -eq["drawdown_pct"], label=f"{label} (Max {r['max_drawdown_pct']:.2f}%)", color=col)
    ax1.set_title("Stage 4B — Exp D1: No Daily Limit vs 5% IST Daily Loss Limit")
    ax1.set_ylabel("Equity (USDT)")
    ax1.grid(True, alpha=0.3)
    ax1.legend()
    ax2.set_ylabel("Drawdown (%)")
    ax2.grid(True, alpha=0.3)
    ax2.legend()
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "stage4b_equity_drawdown.png"), dpi=150)
    plt.close(fig)

    summary = {
        "A_no_limit": {k: v for k, v in res_a.items() if k not in ("trades_df", "equity_curve")},
        "B_5pct_ist_limit": {k: v for k, v in res_b.items() if k not in ("trades_df", "equity_curve")},
        "verdict": "NEEDS MORE DATA",
    }
    with open(os.path.join(OUT_DIR, "stage4b_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    for name, r in [("A (No Limit)", summary["A_no_limit"]), ("B (5% IST Limit)", summary["B_5pct_ist_limit"])]:
        print(
            f"{name}: trades={r['total_trades']} wr={r['win_rate_pct']}% gross={r['gross_pnl']:+.2f} "
            f"net={r['net_pnl']:+.2f} pf={r['profit_factor']} dd={r['max_drawdown_pct']}% "
            f"max_daily_loss={r['max_daily_loss_usdt']} breaches={r['daily_breaches']} "
            f"days_blocked={r['days_blocked']} closed_by_limit={r['closed_by_daily_limit']} "
            f"splits={r['splits']}"
        )


if __name__ == "__main__":
    main()
