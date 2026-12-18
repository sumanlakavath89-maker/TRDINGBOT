"""Stage 4J Runner — RSI + MACD LONG Confirmation vs RSI 50 & MACD Baseline + Stage 4I MFE/MAE Audit."""
import json
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

import market_data
import backtester_macd_stage4f as s4f
import backtester_macd_stage4i as s4i
import backtester_macd_stage4j as s4j

OUT_DIR = os.path.join("backtest_results", "macd_stage4j")
CACHE_15M = os.path.join("data_cache", "B-BTC_USDT_15m.csv")
CACHE_1H = os.path.join("data_cache", "B-BTC_USDT_1h.csv")
STAGE4I_C_CSV = os.path.join("backtest_results", "macd_stage4i", "stage4i_c_rsi45.csv")

TRAIN_END = pd.Timestamp("2026-05-31 23:59:59+00:00").timestamp()
VAL_END = pd.Timestamp("2026-08-31 23:59:59+00:00").timestamp()


def _splits(tdf: pd.DataFrame) -> dict:
    if tdf.empty:
        return {"Train": 0.0, "Validation": 0.0, "OOS": 0.0}
    return {
        "Train": round(float(tdf.loc[tdf["entry_ts"] <= TRAIN_END, "net_pnl"].sum()), 2),
        "Validation": round(float(tdf.loc[(tdf["entry_ts"] > TRAIN_END) & (tdf["entry_ts"] <= VAL_END), "net_pnl"].sum()), 2),
        "OOS": round(float(tdf.loc[tdf["entry_ts"] > VAL_END, "net_pnl"].sum()), 2),
    }


def _audit_stage4i_c_mfe_mae() -> dict:
    c_df = pd.read_csv(STAGE4I_C_CSV)
    c_df["r_dist"] = c_df["entry_price"] - c_df["stop_loss"]
    c_df["r_pct"] = c_df["r_dist"] / c_df["entry_price"] * 100.0
    outliers = c_df[(c_df["mfe_r"] > 3.0) | (c_df["mae_r"] > 3.0)]
    return {
        "total_trades": int(len(c_df)),
        "outlier_count_gt_3r": int(len(outliers)),
        "min_r_pct": round(float(c_df["r_pct"].min()), 4),
        "median_mfe_r": round(float(c_df["mfe_r"].median()), 3),
        "median_mae_r": round(float(c_df["mae_r"].median()), 3),
        "max_mfe_r": round(float(c_df["mfe_r"].max()), 3),
        "max_mae_r": round(float(c_df["mae_r"].max()), 3),
        "top_outliers": outliers[["trade_id", "entry_price", "stop_loss", "r_pct", "mfe_r", "mae_r", "exit_reason", "net_pnl"]].to_dict("records"),
    }


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    df15 = pd.read_csv(CACHE_15M)
    df1h = pd.read_csv(CACHE_1H)
    h4_df = market_data.resample_1h_to_4h(df1h)

    base = s4f.run_stage4f_long_backtest(df15, h4_df, use_ema20_ext_filter=False, use_two_bar_bo=False)
    base["wins"] = int((base["trades_df"]["net_pnl"] > 0).sum())
    base["losses"] = int((base["trades_df"]["net_pnl"] <= 0).sum())
    base["splits"] = _splits(base["trades_df"])
    base["avg_mfe_r"] = None
    base["avg_mae_r"] = None

    rsi50 = s4i.run_stage4i_rsi_long(df15, h4_df, rsi_model="rsi50")
    rsi50["splits"] = _splits(rsi50["trades_df"])

    results = {
        "4F Baseline (MACD LONG)": base,
        "4I Ref (RSI 50 Cross)": rsi50,
    }
    cfgs = [
        ("A: RSI50 Cross + MACD Cross", "A_rsi50_macd_cross", "stage4j_a.csv", "#8B5CF6"),
        ("B: RSI>50 + MACD Bullish", "B_rsi_gt50_macd_bull", "stage4j_b.csv", "#3B82F6"),
        ("C: RSI50 Cross + Hist Inc", "C_rsi50_hist_inc", "stage4j_c.csv", "#10B981"),
    ]

    fig, ax = plt.subplots(figsize=(11, 5))
    ax.plot(pd.to_datetime(base["equity_curve"]["ts"], unit="s", utc=True), base["equity_curve"]["equity"], label=f"4F MACD Base ({base['net_pnl']:+.2f})", color="#EF4444")
    ax.plot(pd.to_datetime(rsi50["equity_curve"]["ts"], unit="s", utc=True), rsi50["equity_curve"]["equity"], label=f"4I RSI50 ({rsi50['net_pnl']:+.2f})", color="#F0B90B")

    for label, mod, csv_name, col in cfgs:
        r = s4j.run_stage4j_long(df15, h4_df, model=mod)
        r["trades_df"].to_csv(os.path.join(OUT_DIR, csv_name), index=False)
        r["splits"] = _splits(r["trades_df"])
        results[label] = r
        eq = r["equity_curve"]
        ax.plot(pd.to_datetime(eq["ts"], unit="s", utc=True), eq["equity"], label=f"{label} ({r['net_pnl']:+.2f})", color=col)

    ax.set_title("Stage 4J — RSI + MACD LONG Confirmation vs RSI 50 & MACD Baseline")
    ax.set_ylabel("Equity (USDT)")
    ax.grid(True, alpha=0.3)
    ax.legend(fontsize=8)
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "stage4j_rsi_macd_long.png"), dpi=150)
    plt.close(fig)

    audit = _audit_stage4i_c_mfe_mae()
    summary = {
        "results": {k: {sk: sv for sk, sv in v.items() if sk not in ("trades_df", "equity_curve")} for k, v in results.items()},
        "stage4i_c_mfe_mae_audit": audit,
    }
    with open(os.path.join(OUT_DIR, "stage4j_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    for k, v in summary["results"].items():
        print(
            f"{k}: trades={v['total_trades']} (W={v['wins']}, L={v['losses']}, wr={v['win_rate_pct']}%) "
            f"net={v['net_pnl']:+.2f} pf={v['profit_factor']} exp={v['expectancy']:+.2f} "
            f"dd={v['max_drawdown_pct']}% mfe={v['avg_mfe_r']} mae={v['avg_mae_r']} splits={v['splits']}"
        )
    print("4I-C MFE/MAE AUDIT:", json.dumps(audit, indent=2))


if __name__ == "__main__":
    main()
