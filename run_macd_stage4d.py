"""Stage 4D Runner — Isolated LONG + SHORT Exp D1 (3% IST Daily Loss Limit) vs Stage 4C SHORT-Only."""
import json
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

import market_data
import backtester_macd_stage4d as s4d

OUT_DIR = os.path.join("backtest_results", "macd_stage4d")
CACHE_15M = os.path.join("data_cache", "B-BTC_USDT_15m.csv")
CACHE_1H = os.path.join("data_cache", "B-BTC_USDT_1h.csv")

TRAIN_END = pd.Timestamp("2026-05-31 23:59:59+00:00").timestamp()
VAL_END = pd.Timestamp("2026-08-31 23:59:59+00:00").timestamp()


def _side_stats(sub: pd.DataFrame, initial_capital: float = 20000.0) -> dict:
    if sub.empty:
        return {
            "trades": 0, "wins": 0, "losses": 0, "win_rate_pct": 0.0,
            "gross_pnl": 0.0, "net_pnl": 0.0, "profit_factor": 0.0,
            "max_drawdown": 0.0, "max_drawdown_pct": 0.0,
            "avg_win": 0.0, "avg_loss": 0.0,
        }
    w = sub[sub["net_pnl"] > 0]
    l = sub[sub["net_pnl"] <= 0]
    pos = float(w["net_pnl"].sum())
    neg = abs(float(l["net_pnl"].sum()))
    pf = (pos / neg) if neg > 0 else 999.0

    # Side-level standalone drawdown curve from 20,000
    eq = initial_capital
    pk = eq
    mdd = 0.0
    mdd_pct = 0.0
    for v in sub["net_pnl"].values:
        eq += float(v)
        pk = max(pk, eq)
        dd = pk - eq
        mdd = max(mdd, dd)
        mdd_pct = max(mdd_pct, (dd / pk * 100.0) if pk > 0 else 0.0)

    return {
        "trades": int(len(sub)),
        "wins": int(len(w)),
        "losses": int(len(l)),
        "win_rate_pct": round(float(len(w) / len(sub) * 100.0), 2),
        "gross_pnl": round(float(sub["gross_pnl"].sum()), 2),
        "net_pnl": round(float(sub["net_pnl"].sum()), 2),
        "profit_factor": round(pf, 3),
        "max_drawdown": round(mdd, 2),
        "max_drawdown_pct": round(mdd_pct, 2),
        "avg_win": round(float(w["net_pnl"].mean()), 2) if len(w) else 0.0,
        "avg_loss": round(float(l["net_pnl"].mean()), 2) if len(l) else 0.0,
    }


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    df15 = pd.read_csv(CACHE_15M)
    df1h = pd.read_csv(CACHE_1H)
    h4_df = market_data.resample_1h_to_4h(df1h)

    res_both = s4d.run_stage4d_backtest(df15, h4_df, allow_long=True, allow_short=True, daily_loss_pct=3.0)
    res_long_only = s4d.run_stage4d_backtest(df15, h4_df, allow_long=True, allow_short=False, daily_loss_pct=3.0)
    res_short_4c = s4d.run_stage4d_backtest(df15, h4_df, allow_long=False, allow_short=True, daily_loss_pct=3.0)

    tdf_both = res_both["trades_df"]
    tdf_both.to_csv(os.path.join(OUT_DIR, "stage4d_long_short_trades.csv"), index=False)
    res_long_only["trades_df"].to_csv(os.path.join(OUT_DIR, "stage4d_long_only_trades.csv"), index=False)

    combined_long = _side_stats(tdf_both[tdf_both["side"] == "LONG"])
    combined_short = _side_stats(tdf_both[tdf_both["side"] == "SHORT"])
    standalone_long = _side_stats(res_long_only["trades_df"])
    stage4c_short = _side_stats(res_short_4c["trades_df"])

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11, 7), sharex=True)
    for label, r, col in [
        ("Stage 4D: LONG + SHORT (3% IST)", res_both, "#3B82F6"),
        ("Stage 4C: SHORT-Only (3% IST)", res_short_4c, "#10B981"),
        ("Standalone: LONG-Only (3% IST)", res_long_only, "#EF4444"),
    ]:
        eq = r["equity_curve"]
        dts = pd.to_datetime(eq["ts"], unit="s", utc=True)
        ax1.plot(dts, eq["equity"], label=f"{label} ({r['net_pnl']:+.2f})", color=col)
        ax2.plot(dts, -eq["drawdown_pct"], label=f"{label} (Max {r['max_drawdown_pct']:.2f}%)", color=col)
    ax1.set_title("Stage 4D — LONG + SHORT vs Stage 4C SHORT-Only (3% IST Daily Loss Limit)")
    ax1.set_ylabel("Equity (USDT)")
    ax1.grid(True, alpha=0.3)
    ax1.legend()
    ax2.set_ylabel("Drawdown (%)")
    ax2.grid(True, alpha=0.3)
    ax2.legend()
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "stage4d_equity_drawdown.png"), dpi=150)
    plt.close(fig)

    summary = {
        "combined_long_short": {k: v for k, v in res_both.items() if k not in ("trades_df", "equity_curve")},
        "combined_long_breakdown": combined_long,
        "combined_short_breakdown": combined_short,
        "standalone_long_only": standalone_long,
        "stage4c_short_only": {k: v for k, v in res_short_4c.items() if k not in ("trades_df", "equity_curve")},
        "stage4c_short_breakdown": stage4c_short,
    }
    with open(os.path.join(OUT_DIR, "stage4d_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    print("COMBINED LONG+SHORT:", {k: summary["combined_long_short"][k] for k in ("total_trades", "win_rate_pct", "gross_pnl", "net_pnl", "profit_factor", "max_drawdown", "max_drawdown_pct", "daily_breaches", "max_daily_loss_usdt")})
    print("COMBINED LONG:", combined_long)
    print("COMBINED SHORT:", combined_short)
    print("STANDALONE LONG:", standalone_long)
    print("STAGE 4C SHORT-ONLY:", stage4c_short)


if __name__ == "__main__":
    main()
