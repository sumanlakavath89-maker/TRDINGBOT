"""Runner for Stage: Experimental BTC-USDT Futures MACD (12, 26, 9) Four-Way Backtest."""
import json
import os
import time
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import requests

import market_data
import backtester_macd_exp as bmacd

OUT_DIR = os.path.join("backtest_results", "macd_exp_4way")
CACHE_5M = os.path.join("data_cache", "B-BTC_USDT_5m.csv")
CACHE_15M = os.path.join("data_cache", "B-BTC_USDT_15m.csv")
CACHE_1H = os.path.join("data_cache", "B-BTC_USDT_1h.csv")
CANDLESTICKS_URL = "https://public.coindcx.com/market_data/candlesticks"


def fetch_or_load_5m_btc(start_sec: int, end_sec: int) -> pd.DataFrame:
    """Fetch genuine CoinDCX B-BTC_USDT 5m futures candles over [start_sec, end_sec] and cache."""
    if os.path.exists(CACHE_5M):
        df = pd.read_csv(CACHE_5M)
        if not df.empty:
            t0 = float(df["time"].min()) / 1000.0
            t1 = float(df["time"].max()) / 1000.0
            if t0 <= start_sec + 600 and t1 >= end_sec - 600:
                return df[(df["time"] >= start_sec * 1000.0) & (df["time"] <= end_sec * 1000.0)].reset_index(drop=True)

    rows = []
    chunk = 3 * 86400  # 3 days = ~864 5m bars per request
    cur = int(start_sec)
    while cur <= end_sec:
        nxt = min(int(end_sec), cur + chunk)
        r = requests.get(
            CANDLESTICKS_URL,
            params={"pair": "B-BTC_USDT", "from": cur, "to": nxt, "resolution": "5", "pcode": "f"},
            timeout=20,
        )
        r.raise_for_status()
        payload = r.json()
        if payload.get("s") == "ok" and payload.get("data"):
            rows.extend(payload["data"])
        cur = nxt + 300
        time.sleep(0.05)

    df = pd.DataFrame(rows)
    for col in ("open", "high", "low", "close", "volume", "time"):
        df[col] = df[col].astype(float)
    df = df.drop_duplicates(subset=["time"]).sort_values("time").reset_index(drop=True)
    df = df[["time", "open", "high", "low", "close", "volume"]]
    os.makedirs(os.path.dirname(CACHE_5M), exist_ok=True)
    df.to_csv(CACHE_5M, index=False)
    return df[(df["time"] >= start_sec * 1000.0) & (df["time"] <= end_sec * 1000.0)].reset_index(drop=True)


def _write_individual_report(title: str, res: dict, csv_name: str, out_path: str, val_info: dict):
    eb = res["exit_breakdown"]
    lines = [
        f"# {title}",
        "",
        "## Data & Cost Assumptions",
        f"- **Instrument:** `B-BTC_USDT` Perpetual Futures (CoinDCX genuine candles)",
        f"- **Timeframe:** `{res['timeframe']}` | **4H Direction Filter:** `{'Enabled' if res['use_4h_filter'] else 'Disabled'}`",
        f"- **Data Window:** `{val_info['start_utc']}` -> `{val_info['end_utc']}` ({val_info['total_rows']} bars, completeness `{val_info['completeness_pct']}%`)",
        f"- **Capital & Sizing:** `20,000.00 USDT`, `0.5%` risk/trade incl. entry/exit fees & slippage, fixed `1:2` RR, max leverage `3.0x`",
        f"- **Costs (ESTIMATED):** `0.059%` fee/side (`0.05% + 18% GST`), `0.05%` slippage/side, `0.01%` funding per 8h UTC settlement (`00:00, 08:00, 16:00 UTC`)",
        "",
        "## Performance Summary",
        "| Metric | Value |",
        "|---|---|",
        f"| Total Trades | {res['total_trades']} |",
        f"| LONG Trades / Win Rate | {res['long_trades']} / {res['long_win_rate_pct']:.2f}% |",
        f"| SHORT Trades / Win Rate | {res['short_trades']} / {res['short_win_rate_pct']:.2f}% |",
        f"| Overall Win Rate | {res['win_rate_pct']:.2f}% |",
        f"| Gross Profit / Gross Loss | {res['gross_profit']:,.2f} / {res['gross_loss']:,.2f} USDT |",
        f"| Gross P&L | {res['gross_pnl']:+,.2f} USDT |",
        f"| Total Trading Fees (ESTIMATED) | {res['total_fees']:,.2f} USDT |",
        f"| Total Slippage (ESTIMATED) | {res['total_slippage']:,.2f} USDT |",
        f"| Total Funding Costs (ESTIMATED) | {res['total_funding']:,.2f} USDT |",
        f"| **Net P&L** | **{res['net_pnl']:+,.2f} USDT** |",
        f"| Final Equity | {res['final_equity']:,.2f} USDT |",
        f"| Profit Factor | {res['profit_factor']:.3f} |",
        f"| Maximum Drawdown | {res['max_drawdown']:,.2f} USDT ({res['max_drawdown_pct']:.2f}%) |",
        f"| Average Holding Time | {res['avg_holding_hours']:.2f} hours |",
        f"| Average Winning Trade | {res['avg_win']:+,.2f} USDT |",
        f"| Average Losing Trade | {res['avg_loss']:+,.2f} USDT |",
        "",
        "## Exit Breakdown",
        f"- **Stop-Loss:** {eb['stop_loss']}",
        f"- **Take-Profit (1:2):** {eb['take_profit']}",
        f"- **Opposite MACD Signal:** {eb['opposite_macd']}",
        f"- **End of Data:** {eb['end_of_data']}",
        "",
        "## Monthly Performance",
        "| Month | Trades | Wins | Gross P&L | Fees | Slippage | Funding | Net P&L |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for m in res["monthly"]:
        lines.append(
            f"| {m['month']} | {m['trades']} | {m['wins']} | {m['gross_pnl']:+,.2f} | "
            f"{m['fees']:,.2f} | {m['slippage']:,.2f} | {m['funding']:,.2f} | {m['net_pnl']:+,.2f} |"
        )
    lines.append("")
    lines.append(f"Trade-level CSV: `{csv_name}`")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    df15 = pd.read_csv(CACHE_15M)
    df1h = pd.read_csv(CACHE_1H)
    h4_df = market_data.resample_1h_to_4h(df1h)

    start_sec = int(float(df15["time"].min()) / 1000.0)
    end_sec = int(float(df15["time"].max()) / 1000.0)
    df5 = fetch_or_load_5m_btc(start_sec, end_sec)

    val5 = market_data.validate_candle_series(df5, "5m")
    val15 = market_data.validate_candle_series(df15, "15m")
    val4h = market_data.validate_candle_series(h4_df, "4h")

    configs = [
        ("Test 1: 5M No 4H", df5, None, "5m", False, "test1_5m_no_4h_trades.csv", "TEST1_5M_NO_4H_REPORT.md", val5),
        ("Test 2: 15M No 4H", df15, None, "15m", False, "test2_15m_no_4h_trades.csv", "TEST2_15M_NO_4H_REPORT.md", val15),
        ("Test 3: 5M With 4H", df5, h4_df, "5m", True, "test3_5m_with_4h_trades.csv", "TEST3_5M_WITH_4H_REPORT.md", val5),
        ("Test 4: 15M With 4H", df15, h4_df, "15m", True, "test4_15m_with_4h_trades.csv", "TEST4_15M_WITH_4H_REPORT.md", val15),
    ]

    results = {}
    fig, (ax_eq, ax_dd) = plt.subplots(2, 1, figsize=(12, 8), sharex=True)
    for label, ltf, h4, tf, use4h, csv_name, md_name, val_info in configs:
        res = bmacd.run_macd_backtest(ltf, h4, timeframe=tf, use_4h_filter=use4h)
        results[label] = res
        res["trades_df"].to_csv(os.path.join(OUT_DIR, csv_name), index=False)
        _write_individual_report(label, res, csv_name, os.path.join(OUT_DIR, md_name), val_info)

        eq_df = res["equity_curve"]
        if not eq_df.empty:
            dts = pd.to_datetime(eq_df["ts"], unit="s", utc=True)
            ax_eq.plot(dts, eq_df["equity"], label=f"{label} ({res['net_pnl']:+.0f})")
            ax_dd.plot(dts, -eq_df["drawdown_pct"], label=f"{label} (Max {res['max_drawdown_pct']:.2f}%)")

    ax_eq.set_title("BTC-USDT Futures MACD (12,26,9) — Four-Way Equity Curves (20,000 USDT Start)")
    ax_eq.set_ylabel("Equity (USDT)")
    ax_eq.grid(True, alpha=0.3)
    ax_eq.legend()
    ax_dd.set_title("Drawdown (%)")
    ax_dd.set_ylabel("Drawdown (%)")
    ax_dd.grid(True, alpha=0.3)
    ax_dd.legend()
    plt.tight_layout()
    chart_path = os.path.join(OUT_DIR, "macd_4way_equity_drawdown.png")
    plt.savefig(chart_path, dpi=150)
    plt.close(fig)

    # Combined 4-way comparison
    t1, t2, t3, t4 = [results[c[0]] for c in configs]
    comp_lines = [
        "# BTC Futures MACD (12, 26, 9) — Four-Way Comparison Report",
        "",
        "## Data Completeness (Genuine CoinDCX BTC-USDT Futures)",
        f"- **5M (`B-BTC_USDT_5m.csv`):** {val5['total_rows']} bars | `{val5['start_utc']}` -> `{val5['end_utc']}` | completeness `{val5['completeness_pct']}%` | missing `{val5['missing_bars']}`",
        f"- **15M (`B-BTC_USDT_15m.csv`):** {val15['total_rows']} bars | `{val15['start_utc']}` -> `{val15['end_utc']}` | completeness `{val15['completeness_pct']}%` | missing `{val15['missing_bars']}`",
        f"- **4H (Resampled from `B-BTC_USDT_1h.csv`):** {val4h['total_rows']} bars | `{val4h['start_utc']}` -> `{val4h['end_utc']}` | completeness `{val4h['completeness_pct']}%`",
        "",
        "## Four-Way Comparison Table",
        "| Metric | Test 1: 5M No 4H | Test 2: 15M No 4H | Test 3: 5M With 4H | Test 4: 15M With 4H |",
        "|---|---|---|---|---|",
        f"| Total trades | {t1['total_trades']} | {t2['total_trades']} | {t3['total_trades']} | {t4['total_trades']} |",
        f"| Win rate | {t1['win_rate_pct']:.2f}% | {t2['win_rate_pct']:.2f}% | {t3['win_rate_pct']:.2f}% | {t4['win_rate_pct']:.2f}% |",
        f"| Net P&L | {t1['net_pnl']:+,.2f} USDT | {t2['net_pnl']:+,.2f} USDT | {t3['net_pnl']:+,.2f} USDT | {t4['net_pnl']:+,.2f} USDT |",
        f"| Profit factor | {t1['profit_factor']:.3f} | {t2['profit_factor']:.3f} | {t3['profit_factor']:.3f} | {t4['profit_factor']:.3f} |",
        f"| Maximum drawdown | {t1['max_drawdown']:,.2f} ({t1['max_drawdown_pct']:.2f}%) | {t2['max_drawdown']:,.2f} ({t2['max_drawdown_pct']:.2f}%) | {t3['max_drawdown']:,.2f} ({t3['max_drawdown_pct']:.2f}%) | {t4['max_drawdown']:,.2f} ({t4['max_drawdown_pct']:.2f}%) |",
        f"| Average holding time | {t1['avg_holding_hours']:.2f}h | {t2['avg_holding_hours']:.2f}h | {t3['avg_holding_hours']:.2f}h | {t4['avg_holding_hours']:.2f}h |",
        f"| Funding costs (EST.) | {t1['total_funding']:,.2f} USDT | {t2['total_funding']:,.2f} USDT | {t3['total_funding']:,.2f} USDT | {t4['total_funding']:,.2f} USDT |",
        f"| Fees + Slippage (EST.) | {t1['total_fees'] + t1['total_slippage']:,.2f} | {t2['total_fees'] + t2['total_slippage']:,.2f} | {t3['total_fees'] + t3['total_slippage']:,.2f} | {t4['total_fees'] + t4['total_slippage']:,.2f} |",
        f"| LONG Net P&L | {t1['long_net_pnl']:+,.2f} | {t2['long_net_pnl']:+,.2f} | {t3['long_net_pnl']:+,.2f} | {t4['long_net_pnl']:+,.2f} |",
        f"| SHORT Net P&L | {t1['short_net_pnl']:+,.2f} | {t2['short_net_pnl']:+,.2f} | {t3['short_net_pnl']:+,.2f} | {t4['short_net_pnl']:+,.2f} |",
        "",
    ]

    best_overall = max(results.items(), key=lambda kv: kv[1]["net_pnl"])[0]
    best_long = max(results.items(), key=lambda kv: kv[1]["long_net_pnl"])[0]
    best_short = max(results.items(), key=lambda kv: kv[1]["short_net_pnl"])[0]
    best_risk_adj = max(
        results.items(),
        key=lambda kv: (kv[1]["net_pnl"] / kv[1]["max_drawdown"]) if kv[1]["max_drawdown"] > 0 else kv[1]["net_pnl"],
    )[0]

    comp_lines.extend([
        "## Comparative Findings",
        f"- **Best Overall Configuration:** {best_overall}",
        f"- **Best LONG Configuration:** {best_long}",
        f"- **Best SHORT Configuration:** {best_short}",
        f"- **Best Risk-Adjusted Configuration (Net P&L / Max DD):** {best_risk_adj}",
    ])

    with open(os.path.join(OUT_DIR, "MACD_4WAY_COMPARISON_REPORT.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(comp_lines))

    summary_json = {
        "data_validation": {"5m": val5, "15m": val15, "4h": val4h},
        "tests": {
            k: {sk: sv for sk, sv in v.items() if sk not in ("trades_df", "equity_curve")}
            for k, v in results.items()
        },
        "winners": {
            "best_overall": best_overall,
            "best_long": best_long,
            "best_short": best_short,
            "best_risk_adjusted": best_risk_adj,
        },
    }
    with open(os.path.join(OUT_DIR, "macd_4way_summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary_json, f, indent=2)

    print(json.dumps(summary_json["winners"], indent=2))
    for k, v in summary_json["tests"].items():
        print(
            f"{k}: trades={v['total_trades']} wr={v['win_rate_pct']}% net={v['net_pnl']:+.2f} "
            f"pf={v['profit_factor']} dd={v['max_drawdown_pct']}% hold={v['avg_holding_hours']}h "
            f"fees={v['total_fees']} slip={v['total_slippage']} fund={v['total_funding']}"
        )


if __name__ == "__main__":
    main()
