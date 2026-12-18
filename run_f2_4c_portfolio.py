"""Runner for Isolated Combined Portfolio: F2 Breakout-Quality LONG + Stage 4C SHORT."""
import json
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

import market_data
import backtester_f2_4c_portfolio as port

OUT_DIR = os.path.join("backtest_results", "f2_4c_portfolio")
CACHE_15M = os.path.join("data_cache", "B-BTC_USDT_15m.csv")
CACHE_1H = os.path.join("data_cache", "B-BTC_USDT_1h.csv")

TRAIN_END = pd.Timestamp("2026-05-31 23:59:59+00:00").timestamp()
VAL_END = pd.Timestamp("2026-08-31 23:59:59+00:00").timestamp()


def _detail(tdf: pd.DataFrame, start_cap: float = 20000.0) -> dict:
    if tdf.empty:
        return {"trades": 0, "wins": 0, "losses": 0, "wr": 0.0, "gross": 0.0, "net": 0.0, "pf": 0.0, "exp": 0.0, "dd_pct": 0.0, "cl": 0, "fees": 0.0, "slip": 0.0, "fund": 0.0, "Train": 0.0, "Val": 0.0, "OOS": 0.0}
    w = tdf[tdf["net_pnl"] > 0]
    l = tdf[tdf["net_pnl"] <= 0]
    pos = float(w["net_pnl"].sum())
    neg = abs(float(l["net_pnl"].sum()))
    pf = round(pos / neg, 3) if neg > 0 else 999.0
    eq, pk, mdd_pct = start_cap, start_cap, 0.0
    cl, cur_cl = 0, 0
    for v in tdf["net_pnl"].values:
        eq += float(v)
        pk = max(pk, eq)
        mdd_pct = max(mdd_pct, (pk - eq) / pk * 100.0 if pk > 0 else 0.0)
        if v <= 0:
            cur_cl += 1
            cl = max(cl, cur_cl)
        else:
            cur_cl = 0
    return {
        "trades": int(len(tdf)),
        "wins": int(len(w)),
        "losses": int(len(l)),
        "wr": round(float(len(w) / len(tdf) * 100.0), 2),
        "gross": round(float(tdf["gross_pnl"].sum()), 2),
        "net": round(float(tdf["net_pnl"].sum()), 2),
        "pf": pf,
        "exp": round(float(tdf["net_pnl"].mean()), 2),
        "dd_pct": round(mdd_pct, 2),
        "cl": int(cl),
        "fees": round(float(tdf["fees"].sum()), 2),
        "slip": round(float(tdf["slippage"].sum()), 2),
        "fund": round(float(tdf["funding"].sum()), 2),
        "Train": round(float(tdf.loc[tdf["entry_ts"] <= TRAIN_END, "net_pnl"].sum()), 2),
        "Val": round(float(tdf.loc[(tdf["entry_ts"] > TRAIN_END) & (tdf["entry_ts"] <= VAL_END), "net_pnl"].sum()), 2),
        "OOS": round(float(tdf.loc[tdf["entry_ts"] > VAL_END, "net_pnl"].sum()), 2),
    }


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    df15 = pd.read_csv(CACHE_15M)
    df1h = pd.read_csv(CACHE_1H)
    h4_df = market_data.resample_1h_to_4h(df1h)

    res_port = port.run_f2_4c_portfolio(df15, h4_df, enable_long=True, enable_short=True)
    res_l = port.run_f2_4c_portfolio(df15, h4_df, enable_long=True, enable_short=False)
    res_s = port.run_f2_4c_portfolio(df15, h4_df, enable_long=False, enable_short=True)

    tdf = res_port["trades_df"]
    tdf.to_csv(os.path.join(OUT_DIR, "f2_4c_portfolio_trades.csv"), index=False)

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11, 7), sharex=True)
    for label, r, col in [
        ("Combined (F2 LONG + 4C SHORT)", res_port, "#3B82F6"),
        ("4C SHORT-Only", res_s, "#10B981"),
        ("F2 LONG-Only", res_l, "#F0B90B"),
    ]:
        eq = r["equity_curve"]
        dts = pd.to_datetime(eq["ts"], unit="s", utc=True)
        ax1.plot(dts, eq["equity"], label=f"{label} ({r['net_pnl']:+.2f})", color=col)
        ax2.plot(dts, -eq["drawdown_pct"], label=f"{label} (Max {r['max_drawdown_pct']:.2f}%)", color=col)
    ax1.set_title("Combined Portfolio: F2 Breakout-Quality LONG + Stage 4C SHORT (3% IST Limit)")
    ax1.set_ylabel("Equity (USDT)")
    ax1.grid(True, alpha=0.3)
    ax1.legend()
    ax2.set_ylabel("Drawdown (%)")
    ax2.grid(True, alpha=0.3)
    ax2.legend()
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "f2_4c_portfolio.png"), dpi=150)
    plt.close(fig)

    out = {
        "portfolio_combined": _detail(tdf),
        "portfolio_long_segment": _detail(tdf[tdf["side"] == "LONG"]),
        "portfolio_short_segment": _detail(tdf[tdf["side"] == "SHORT"]),
        "standalone_f2_long": _detail(res_l["trades_df"]),
        "standalone_4c_short": _detail(res_s["trades_df"]),
        "daily_breaches": res_port["daily_breaches"],
        "blocked_long_overlap": res_port["blocked_long_overlap"],
        "blocked_short_overlap": res_port["blocked_short_overlap"],
    }
    with open(os.path.join(OUT_DIR, "f2_4c_portfolio_summary.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)

    for k, v in out.items():
        print(k, v)


if __name__ == "__main__":
    main()
