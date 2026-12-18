"""Stage 37 — S4 Losing Trade Forensic Analysis (BTC & ETH Futures, Read-Only)."""
import os
import sys
from zoneinfo import ZoneInfo
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.abspath(__file__))
SCRATCH = r"C:\Users\suman\.gemini\antigravity\brain\42c39624-1c39-4d5e-8526-136daf3ca924\scratch"
S36_DIR = os.path.join(REPO, "backtest_results", "stage36_s4_1to3_nobe")
OUT_DIR = os.path.join(REPO, "backtest_results", "stage37_losing_trade_forensics")
sys.path.insert(0, REPO)

import market_data
import strategy

IST = ZoneInfo("Asia/Kolkata")


def load_continuous_1h(pair: str) -> pd.DataFrame:
    df25 = pd.read_csv(os.path.join(SCRATCH, f"{pair}_1h_2025_unseen.csv"))
    df26 = pd.read_csv(os.path.join(REPO, "data_cache", f"{pair}_1h.csv"))
    comb = pd.concat(
        [
            df25[["time", "open", "high", "low", "close", "volume"]],
            df26[["time", "open", "high", "low", "close", "volume"]],
        ],
        ignore_index=True,
    )
    comb = comb.drop_duplicates(subset=["time"]).sort_values("time").reset_index(drop=True)
    comb["ts_sec"] = comb["time"].astype(float) / 1000.0
    return comb


def h4_trend_state(h4_slice: pd.DataFrame) -> str:
    if len(h4_slice) < 200:
        return "UNKNOWN"
    c4 = h4_slice["close"]
    e50 = float(strategy.ema(c4, 50).iloc[-1])
    e200 = float(strategy.ema(c4, 200).iloc[-1])
    px = float(c4.iloc[-1])
    if px > e50 and px > e200 and e50 > e200:
        return "BULL_TREND"
    if px < e50 and px < e200 and e50 < e200:
        return "BEAR_TREND"
    return "CHOP_TRANSITION"


def classify_loss_reason(row: dict) -> tuple[str, str]:
    """Deterministic, evidence-backed primary loss classification."""
    mfe_r = row["mfe_r"]
    hold_hrs = row["hold_hrs"]
    regime = row["regime"]
    etype = row["entry_type"]
    adx14 = row["adx14"]
    vol_ratio = row["vol_ratio"]
    ext_atr = row["entry_ext_atr"]
    h4_flipped = row["h4_trend_flipped"]
    funding_share = abs(row["funding"]) / abs(row["net_pnl"]) if row["net_pnl"] < 0 else 0.0

    notes = [
        f"type={etype}",
        f"regime={regime}",
        f"MFE={mfe_r:.2f}R",
        f"MAE={row['mae_r']:.2f}R",
        f"ADX={adx14:.1f}",
        f"vol={vol_ratio:.2f}x",
        f"hold={hold_hrs:.0f}h",
        f"fund=${row['funding']:.2f}",
    ]
    if h4_flipped:
        notes.append("4H_flipped=True")

    # 1. Near-target / high-MFE reversal (reached >= 1.5R before stopping out)
    if mfe_r >= 1.5:
        if h4_flipped:
            return "Trend reversal after strong move", "; ".join(notes)
        return "Stop-loss hit before 3R (MFE>=1.5R reversal)", "; ".join(notes)

    # 2. Trend reversal (reached >= 1.0R or 4H trend flipped against position)
    if mfe_r >= 1.0 or h4_flipped:
        return "Trend reversal", "; ".join(notes)

    # 3. False breakout on breakout_volume entries
    if etype == "breakout_volume" and mfe_r < 1.0:
        return "False breakout", "; ".join(notes)

    # 4. Sideways / choppy regime (4H EMAs misaligned or low ADX chop)
    if regime == "CHOP_TRANSITION" or adx14 < 25.0:
        return "Sideways or choppy market", "; ".join(notes)

    # 5. Entry too late (extended >= 1.5 ATR from 1H EMA20)
    if ext_atr >= 1.5:
        return "Entry too late", "; ".join(notes)

    # 6. Failed EMA20 pullback
    if etype == "ema20_pullback":
        return "Failed EMA20 pullback", "; ".join(notes)

    # 7. Fallback
    if funding_share >= 0.10 or hold_hrs >= 168:
        return "Excessive holding / funding drag", "; ".join(notes)
    return "Stop-loss hit before expected move", "; ".join(notes)


def analyze_pair(pair: str, label: str, csv_name: str) -> pd.DataFrame:
    trades_df = pd.read_csv(os.path.join(S36_DIR, csv_name)).reset_index(drop=True)
    trades_df["trade_id"] = [f"{label}-{i+1:02d}" for i in range(len(trades_df))]
    losing = trades_df[trades_df["pnl"] < 0].copy().reset_index(drop=True)

    h1 = load_continuous_1h(pair)
    h1["ts_ms"] = h1["time"].astype(np.int64)
    h4 = market_data.resample_1h_to_4h(h1[["time", "open", "high", "low", "close", "volume"]])
    h4["ts_sec"] = h4["time"].astype(float) / 1000.0

    e20_s = strategy.ema(h1["close"], 20)
    atr_s = strategy.atr(h1, 14)
    adx_s = strategy.adx(h1, 14)

    rows = []
    for _, tr in losing.iterrows():
        opened_at = float(tr["opened_at"])
        closed_at = float(tr["closed_at"])
        # Signal was evaluated on the last CLOSED 1H bar strictly before opened_at
        sig_idx_arr = h1.index[h1["ts_sec"] < opened_at].to_numpy()
        sig_i = int(sig_idx_arr[-1])
        h1_win = h1.iloc[: sig_i + 1]
        h4_win = h4[h4["ts_sec"] <= float(h1_win["ts_sec"].iloc[-1])]

        sig, _, sig_reason = strategy.evaluate(h4_win, h1_win)
        entry_type = "breakout_volume" if ("breakout" in sig_reason or "breakdown" in sig_reason) else "ema20_pullback"
        regime = h4_trend_state(h4_win)

        # Check 4H trend at exit
        h4_exit = h4[h4["ts_sec"] <= closed_at]
        exit_regime = h4_trend_state(h4_exit)
        h4_flipped = (
            (tr["side"] == "LONG" and exit_regime == "BEAR_TREND")
            or (tr["side"] == "SHORT" and exit_regime == "BULL_TREND")
        )

        adx14 = float(adx_s.iloc[sig_i])
        atr14 = float(atr_s.iloc[sig_i])
        ema20_val = float(e20_s.iloc[sig_i])
        vol_mean20 = float(h1["volume"].iloc[sig_i - 20 : sig_i].mean())
        vol_ratio = float(h1["volume"].iloc[sig_i]) / vol_mean20 if vol_mean20 > 0 else 0.0

        entry = float(tr["entry"])
        sl = float(tr["sl"])
        tp = float(tr["tp"])
        qty = float(tr["qty"])
        risk_dist = abs(entry - sl)
        mae_r = float(tr["mae_r"])
        mfe_r = float(tr["mfe_r"])
        mae_px = mae_r * risk_dist
        mfe_px = mfe_r * risk_dist
        mae_usdt = mae_px * qty
        mfe_usdt = mfe_px * qty

        stop_dist_pct = risk_dist / entry * 100.0
        entry_ext_atr = abs(entry - ema20_val) / atr14 if atr14 > 0 else 0.0
        total_costs = float(tr["fees"]) + float(tr["slippage"]) + float(tr["funding"])

        rec = {
            "trade_id": tr["trade_id"],
            "pair": pair,
            "asset": label,
            "side": tr["side"],
            "opened_at_utc": pd.to_datetime(opened_at, unit="s", utc=True).strftime("%Y-%m-%d %H:%M"),
            "closed_at_utc": pd.to_datetime(closed_at, unit="s", utc=True).strftime("%Y-%m-%d %H:%M"),
            "opened_at_ist": pd.to_datetime(opened_at, unit="s", utc=True).tz_convert(IST).strftime("%Y-%m-%d %H:%M"),
            "closed_at_ist": pd.to_datetime(closed_at, unit="s", utc=True).tz_convert(IST).strftime("%Y-%m-%d %H:%M"),
            "entry": round(entry, 4),
            "exit": round(float(tr["exit"]), 4),
            "sl": round(sl, 4),
            "tp": round(tp, 4),
            "qty": qty,
            "notional": round(float(tr["notional"]), 2),
            "gross_pnl": round(float(tr["gross_pnl"]), 2),
            "fees": round(float(tr["fees"]), 2),
            "slippage": round(float(tr["slippage"]), 2),
            "funding": round(float(tr["funding"]), 2),
            "total_costs": round(total_costs, 2),
            "net_pnl": round(float(tr["pnl"]), 2),
            "reason": tr["reason"],
            "hold_hrs": float(tr["hold_hrs"]),
            "mae_px": round(mae_px, 4),
            "mfe_px": round(mfe_px, 4),
            "mae_usdt": round(mae_usdt, 2),
            "mfe_usdt": round(mfe_usdt, 2),
            "mae_r": round(mae_r, 4),
            "mfe_r": round(mfe_r, 4),
            "max_adverse_move_pct": round(mae_px / entry * 100.0, 3),
            "entry_type": entry_type,
            "regime": regime,
            "adx14": round(adx14, 2),
            "vol_ratio": round(vol_ratio, 2),
            "atr14": round(atr14, 4),
            "stop_dist_pct": round(stop_dist_pct, 3),
            "entry_ext_atr": round(entry_ext_atr, 3),
            "h4_trend_flipped": bool(h4_flipped),
            "would_hit_be_18r": bool(mfe_r >= 1.8),
            "would_hit_tp_2r": bool(mfe_r >= 2.0),
            "is_weak_volume": bool(vol_ratio < 1.0),
            "is_excessive_hold": bool(float(tr["hold_hrs"]) >= 168.0),
            "cost_pct_of_net_loss": round(total_costs / abs(float(tr["pnl"])) * 100.0, 2),
            "cost_pct_of_gross_loss": round(total_costs / abs(float(tr["gross_pnl"])) * 100.0, 2) if float(tr["gross_pnl"]) < 0 else 0.0,
        }
        primary_reason, evidence = classify_loss_reason(rec)
        rec["primary_loss_reason"] = primary_reason
        rec["evidence_note"] = evidence
        rows.append(rec)

    return pd.DataFrame(rows)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    btc_loss = analyze_pair("B-BTC_USDT", "BTC", "stage36_btc_trades.csv")
    eth_loss = analyze_pair("B-ETH_USDT", "ETH", "stage36_eth_trades.csv")
    all_loss = pd.concat([btc_loss, eth_loss], ignore_index=True)

    btc_loss.to_csv(os.path.join(OUT_DIR, "stage37_btc_losing_trades.csv"), index=False)
    eth_loss.to_csv(os.path.join(OUT_DIR, "stage37_eth_losing_trades.csv"), index=False)

    # Loss reason analysis
    reason_df = (
        all_loss.groupby(["asset", "primary_loss_reason"], as_index=False)
        .agg(
            losses=("trade_id", "count"),
            gross_pnl=("gross_pnl", "sum"),
            total_costs=("total_costs", "sum"),
            funding=("funding", "sum"),
            net_pnl=("net_pnl", "sum"),
            avg_loss=("net_pnl", "mean"),
            avg_hold_hrs=("hold_hrs", "mean"),
            avg_mfe_r=("mfe_r", "mean"),
        )
        .sort_values(["asset", "losses"], ascending=[True, False])
    )
    reason_df.to_csv(os.path.join(OUT_DIR, "stage37_loss_reason_analysis.csv"), index=False)

    # Direction analysis
    dir_df = (
        all_loss.groupby(["asset", "side"], as_index=False)
        .agg(
            losses=("trade_id", "count"),
            gross_pnl=("gross_pnl", "sum"),
            fees=("fees", "sum"),
            slippage=("slippage", "sum"),
            funding=("funding", "sum"),
            net_pnl=("net_pnl", "sum"),
            avg_loss=("net_pnl", "mean"),
            median_loss=("net_pnl", "median"),
            avg_hold_hrs=("hold_hrs", "mean"),
            avg_mfe_r=("mfe_r", "mean"),
        )
    )
    dir_df.to_csv(os.path.join(OUT_DIR, "stage37_direction_analysis.csv"), index=False)

    # Regime analysis
    reg_df = (
        all_loss.groupby(["asset", "regime"], as_index=False)
        .agg(
            losses=("trade_id", "count"),
            gross_pnl=("gross_pnl", "sum"),
            total_costs=("total_costs", "sum"),
            net_pnl=("net_pnl", "sum"),
            avg_loss=("net_pnl", "mean"),
            avg_hold_hrs=("hold_hrs", "mean"),
            avg_mfe_r=("mfe_r", "mean"),
        )
    )
    reg_df.to_csv(os.path.join(OUT_DIR, "stage37_regime_analysis.csv"), index=False)

    # Entry type analysis
    et_df = (
        all_loss.groupby(["asset", "entry_type"], as_index=False)
        .agg(
            losses=("trade_id", "count"),
            gross_pnl=("gross_pnl", "sum"),
            total_costs=("total_costs", "sum"),
            net_pnl=("net_pnl", "sum"),
            avg_loss=("net_pnl", "mean"),
            avg_hold_hrs=("hold_hrs", "mean"),
            avg_mfe_r=("mfe_r", "mean"),
        )
    )
    et_df.to_csv(os.path.join(OUT_DIR, "stage37_entry_type_analysis.csv"), index=False)

    # Cost impact summary
    cost_rows = []
    for asset, sub in [("BTC", btc_loss), ("ETH", eth_loss)]:
        gp = float(sub["gross_pnl"].sum())
        fe = float(sub["fees"].sum())
        sl = float(sub["slippage"].sum())
        fu = float(sub["funding"].sum())
        tc = fe + sl + fu
        npnl = float(sub["net_pnl"].sum())
        cost_rows.append({
            "asset": asset,
            "losing_trades": len(sub),
            "gross_loss_usdt": round(gp, 2),
            "fees_usdt": round(fe, 2),
            "slippage_usdt": round(sl, 2),
            "funding_usdt": round(fu, 2),
            "total_costs_usdt": round(tc, 2),
            "net_loss_usdt": round(npnl, 2),
            "avg_loss_usdt": round(float(sub["net_pnl"].mean()), 2),
            "median_loss_usdt": round(float(sub["net_pnl"].median()), 2),
            "avg_hold_hrs": round(float(sub["hold_hrs"].mean()), 2),
            "costs_pct_of_net_loss": round(tc / abs(npnl) * 100.0, 2),
            "costs_pct_of_gross_loss": round(tc / abs(gp) * 100.0, 2),
            "funding_pct_of_total_costs": round(fu / tc * 100.0, 2),
            "reached_1_0r_mfe_cnt": int((sub["mfe_r"] >= 1.0).sum()),
            "reached_1_8r_be_cnt": int(sub["would_hit_be_18r"].sum()),
            "reached_2_0r_tp_cnt": int(sub["would_hit_tp_2r"].sum()),
            "weak_vol_lt1x_cnt": int(sub["is_weak_volume"].sum()),
            "excessive_hold_ge168h_cnt": int(sub["is_excessive_hold"].sum()),
        })
    cost_df = pd.DataFrame(cost_rows)
    cost_df.to_csv(os.path.join(OUT_DIR, "stage37_cost_impact.csv"), index=False)

    # Top 10 largest losing trades per asset
    top10 = pd.concat(
        [
            btc_loss.nsmallest(10, "net_pnl"),
            eth_loss.nsmallest(10, "net_pnl"),
        ],
        ignore_index=True,
    )
    top10.to_csv(os.path.join(OUT_DIR, "stage37_top10_losses.csv"), index=False)

    # Charts
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.5))
    piv_r = reason_df.pivot(index="primary_loss_reason", columns="asset", values="losses").fillna(0)
    piv_r.plot(kind="barh", ax=axes[0], color=["#f7931a", "#627eea"])
    axes[0].set_title("Stage 37: Losing Trades by Primary Reason (BTC vs ETH)")
    axes[0].set_xlabel("Losing Trade Count")
    axes[0].set_ylabel("")
    axes[0].grid(axis="x", alpha=0.3)

    piv_d = dir_df.pivot(index="side", columns="asset", values="net_pnl").fillna(0).abs()
    piv_d.plot(kind="bar", ax=axes[1], color=["#f7931a", "#627eea"])
    axes[1].set_title("Stage 37: Total Net Loss by Direction (USDT)")
    axes[1].set_ylabel("Absolute Net Loss (USDT)")
    axes[1].set_xticklabels(axes[1].get_xticklabels(), rotation=0)
    axes[1].grid(axis="y", alpha=0.3)
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "stage37_loss_patterns.png"), dpi=140)
    plt.close()

    fig, axes = plt.subplots(1, 2, figsize=(14, 5.2))
    x = np.arange(2)
    w = 0.2
    axes[0].bar(x - 1.5 * w, cost_df["gross_loss_usdt"].abs(), width=w, label="Gross Loss", color="#94a3b8")
    axes[0].bar(x - 0.5 * w, cost_df["fees_usdt"], width=w, label="Fees (EST)", color="#f59e0b")
    axes[0].bar(x + 0.5 * w, cost_df["slippage_usdt"], width=w, label="Slippage (EST)", color="#fb7185")
    axes[0].bar(x + 1.5 * w, cost_df["funding_usdt"], width=w, label="Funding (EST)", color="#ef4444")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(["BTC (21 losses)", "ETH (47 losses)"])
    axes[0].set_title("Stage 37: Gross Loss vs Trading Costs (USDT)")
    axes[0].set_ylabel("USDT")
    axes[0].legend()
    axes[0].grid(axis="y", alpha=0.3)

    axes[1].hist(
        [btc_loss["mfe_r"], eth_loss["mfe_r"]],
        bins=[0, 0.25, 0.5, 1.0, 1.5, 1.8, 2.0, 3.0],
        label=["BTC", "ETH"],
        color=["#f7931a", "#627eea"],
        alpha=0.85,
    )
    axes[1].axvline(1.8, color="red", linestyle="--", label="1.8R BE (disabled)")
    axes[1].axvline(2.0, color="green", linestyle=":", label="2.0R TP (Stage 35)")
    axes[1].set_title("MFE (in R) Before Stopping Out")
    axes[1].set_xlabel("Max Favorable Excursion (R)")
    axes[1].set_ylabel("Losing Trade Count")
    axes[1].legend()
    axes[1].grid(axis="y", alpha=0.3)
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "stage37_cost_and_mfe_comparison.png"), dpi=140)
    plt.close()

    print("=== COST IMPACT ===")
    print(cost_df.to_string(index=False))
    print("\n=== LOSS REASONS ===")
    print(reason_df.round(2).to_string(index=False))
    print("\n=== DIRECTION ===")
    print(dir_df.round(2).to_string(index=False))
    print("\n=== REGIME ===")
    print(reg_df.round(2).to_string(index=False))
    print("\n=== ENTRY TYPE ===")
    print(et_df.round(2).to_string(index=False))
    print("\n=== TOP 5 WORST BTC ===")
    print(btc_loss.nsmallest(5, "net_pnl")[["trade_id", "side", "opened_at_utc", "hold_hrs", "gross_pnl", "funding", "net_pnl", "mfe_r", "primary_loss_reason"]].to_string(index=False))
    print("\n=== TOP 5 WORST ETH ===")
    print(eth_loss.nsmallest(5, "net_pnl")[["trade_id", "side", "opened_at_utc", "hold_hrs", "gross_pnl", "funding", "net_pnl", "mfe_r", "primary_loss_reason"]].to_string(index=False))


if __name__ == "__main__":
    main()
