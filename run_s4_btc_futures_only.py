"""S4 (1:2 RR, +1.8R BE) Backtest — B-BTC_USDT Futures Only."""
import json
import os
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

REPO = os.path.dirname(os.path.abspath(__file__))
SCRATCH = r"C:\Users\suman\.gemini\antigravity\brain\42c39624-1c39-4d5e-8526-136daf3ca924\scratch"
OUT_DIR = os.path.join(REPO, "backtest_results", "s4_btc_futures_only")
sys.path.insert(0, REPO)

import backtester
import market_data


def load_btc_1h() -> pd.DataFrame:
    df25 = pd.read_csv(os.path.join(SCRATCH, "B-BTC_USDT_1h_2025_unseen.csv"))
    df26 = pd.read_csv(os.path.join(REPO, "data_cache", "B-BTC_USDT_1h.csv"))
    comb = pd.concat(
        [
            df25[["time", "open", "high", "low", "close", "volume"]],
            df26[["time", "open", "high", "low", "close", "volume"]],
        ],
        ignore_index=True,
    )
    comb = comb.drop_duplicates(subset=["time"]).sort_values("time").reset_index(drop=True)
    comb["dt"] = pd.to_datetime(comb["time"].astype(float) / 1000.0, unit="s", utc=True)
    return comb


def run_window(label: str, start_date: str, end_date: str, h1: pd.DataFrame, h4: pd.DataFrame, mult: float = 1.0) -> dict:
    res = backtester.run_backtest(
        pair="B-BTC_USDT",
        market_type="futures",
        start_date=start_date,
        end_date=end_date,
        initial_capital=20000.0,
        risk_pct=0.5,
        daily_loss_pct=5.0,
        leverage=3.0,
        fee_pct=0.059 * mult,
        slippage_pct=0.05 * mult,
        funding_rate_pct=0.01 * mult,
        h1_df=h1,
        h4_df=h4,
    )
    if not res.get("ok"):
        raise RuntimeError(f"{label} failed: {res.get('error')}")
    tdf = pd.DataFrame(res["trades"])
    return {"label": label, "mult": mult, "res": res, "tdf": tdf}


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    h1 = load_btc_1h()
    h4 = market_data.resample_1h_to_4h(h1)

    full = run_window("Full (2025-05-06 to 2026-12-08)", "2025-05-06", "2026-12-08", h1, h4, 1.0)
    y365 = run_window("365d (2025-12-08 to 2026-12-08)", "2025-12-08", "2026-12-08", h1, h4, 1.0)
    full_15 = run_window("Full 1.5x", "2025-05-06", "2026-12-08", h1, h4, 1.5)
    full_20 = run_window("Full 2.0x", "2025-05-06", "2026-12-08", h1, h4, 2.0)

    tdf = full["tdf"]
    tdf["opened_utc"] = pd.to_datetime(tdf["opened_at"], unit="s", utc=True)
    tdf["closed_utc"] = pd.to_datetime(tdf["closed_at"], unit="s", utc=True)
    tdf["month"] = tdf["closed_utc"].dt.strftime("%Y-%m")
    tdf.to_csv(os.path.join(OUT_DIR, "s4_btc_futures_trades.csv"), index=False)

    monthly = (
        tdf.groupby("month", as_index=False)
        .agg(
            trades=("pnl", "count"),
            wins=("pnl", lambda s: int((s > 0).sum())),
            gross_pnl=("gross_pnl", "sum"),
            fees=("fees", "sum"),
            slippage=("slippage", "sum"),
            funding=("funding", "sum"),
            net_pnl=("pnl", "sum"),
        )
    )
    monthly.to_csv(os.path.join(OUT_DIR, "s4_btc_futures_monthly.csv"), index=False)

    # Direction breakdown
    dir_rows = []
    for side in ["LONG", "SHORT"]:
        sub = tdf[tdf["side"] == side]
        w = float(sub[sub["pnl"] > 0]["pnl"].sum())
        l = abs(float(sub[sub["pnl"] < 0]["pnl"].sum()))
        dir_rows.append({
            "side": side,
            "trades": len(sub),
            "wins": int((sub["pnl"] > 0).sum()),
            "losses": int((sub["pnl"] < 0).sum()),
            "win_rate_pct": round(float((sub["pnl"] > 0).mean() * 100.0), 2) if len(sub) else 0.0,
            "gross_pnl": round(float(sub["gross_pnl"].sum()), 2),
            "net_pnl": round(float(sub["pnl"].sum()), 2),
            "profit_factor": round(w / l, 3) if l > 0 else 0.0,
        })

    # Equity curve chart
    eq_df = full["res"]["equity_curve"].copy()
    eq_df["dt_plot"] = pd.to_datetime(eq_df["ts"], unit="s", utc=True)
    plt.figure(figsize=(11, 4.5))
    plt.plot(eq_df["dt_plot"], eq_df["equity"], color="#f7931a", linewidth=1.6, label="B-BTC_USDT Futures (S4 1:2 BE18)")
    plt.axhline(20000.0, color="#64748b", linestyle="--", linewidth=1.0, label="Initial Capital (20,000 USDT)")
    plt.title("S4 (1:2 RR, +1.8R BE) — B-BTC_USDT Futures Only (2025-05-06 to 2026-12-08)")
    plt.ylabel("Equity (USDT)")
    plt.grid(alpha=0.3)
    plt.legend()
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "s4_btc_futures_equity.png"), dpi=140)
    plt.close()

    def _pack(r, sdate, edate):
        td = r["trades"]
        return {
            "start_date": sdate,
            "end_date": edate,
            "initial_capital": round(float(r["initial_capital"]), 2),
            "final_equity": round(float(r["final_equity"]), 2),
            "total_trades": int(r["total_trades"]),
            "wins": int((td["pnl"] > 0).sum()) if len(td) else 0,
            "losses": int((td["pnl"] <= 0).sum()) if len(td) else 0,
            "win_rate_pct": round(float(r["win_rate"] or 0.0), 2),
            "gross_pnl": round(float(r["gross_pnl"]), 2),
            "total_fees": round(float(r["total_fees"]), 2),
            "total_slippage": round(float(r["total_slippage"]), 2),
            "total_funding": round(float(r["total_funding"]), 2),
            "net_pnl": round(float(r["net_profit"]), 2),
            "return_pct": round(float(r["total_return_pct"]), 2),
            "profit_factor": round(float(r["profit_factor"] or 0.0), 3),
            "expectancy": round(float(r["expectancy"] or 0.0), 2),
            "avg_win": round(float(r["avg_win"] or 0.0), 2),
            "avg_loss": round(float(r["avg_loss"] or 0.0), 2),
            "max_drawdown_pct": round(float(r["max_drawdown_pct"]), 2),
            "tp_exits": int(r["tp_exits"]),
            "sl_exits": int(r["sl_exits"]),
            "breakeven_exits": int(r["breakeven_exits"]),
            "daily_loss_exits": int(r["daily_loss_exits"]),
            "daily_loss_breaches": int(r["daily_loss_breaches"]),
        }

    summary = {
        "pair": "B-BTC_USDT",
        "market_type": "futures",
        "strategy": "S4 (1:2 RR, +1.8R BE)",
        "cost_status": "ESTIMATED (0.059%/side fee, 0.05%/side slip, 0.01%/8h funding)",
        "full_period": _pack(full["res"], "2025-05-06", "2026-12-08"),
        "last_365d": _pack(y365["res"], "2025-12-08", "2026-12-08"),
        "direction_full": dir_rows,
        "exit_reasons_full": tdf["reason"].value_counts().to_dict(),
        "cost_sensitivity_full": [
            {"mult": r["mult"], "net_pnl": round(float(r["res"]["net_profit"]), 2), "profit_factor": round(float(r["res"]["profit_factor"] or 0.0), 3), "max_dd_pct": round(float(r["res"]["max_drawdown_pct"]), 2)}
            for r in [full, full_15, full_20]
        ],
    }
    with open(os.path.join(OUT_DIR, "s4_btc_futures_summary.json"), "w") as f:
        json.dump(summary, f, indent=2)

    print("=== S4 BTC FUTURES ONLY (1:2 RR, +1.8R BE) ===")
    for tag, s in [("Full (2025-05-06..2026-12-08)", summary["full_period"]), ("365d (2025-12-08..2026-12-08)", summary["last_365d"])]:
        print(f"\n[{tag}]")
        print(f"Trades: {s['total_trades']} (W={s['wins']}, L={s['losses']}, WR={s['win_rate_pct']}%)")
        print(f"Gross PnL: {s['gross_pnl']:+.2f} | Fees: {s['total_fees']:.2f} | Slip: {s['total_slippage']:.2f} | Fund: {s['total_funding']:.2f}")
        print(f"Net PnL: {s['net_pnl']:+.2f} ({s['return_pct']:+.2f}%) | Final Eq: {s['final_equity']:.2f} | PF: {s['profit_factor']} | MaxDD: {s['max_drawdown_pct']}%")
    print("\nExit reasons (Full):", summary["exit_reasons_full"])
    print("Direction (Full):", dir_rows)
    print("Cost sensitivity (Full):", summary["cost_sensitivity_full"])


if __name__ == "__main__":
    main()
