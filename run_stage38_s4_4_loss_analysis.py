"""Stage 38 — Long vs Short Losing Trade Analysis on S4.4 Trade Forensics (Strictly Read-Only)."""
import os
import pandas as pd

REPO = os.path.dirname(os.path.abspath(__file__))
IN_CSV = os.path.join(REPO, "backtest_results", "s4_4_regime_adaptive", "s4_4_trade_forensics.csv")
OUT_DIR = os.path.join(REPO, "backtest_results", "stage38_s4_4_long_short_losses")


def agg_stats(g: pd.DataFrame) -> dict:
    n = len(g)
    w = g[g["net_pnl"] > 0]
    l = g[g["net_pnl"] <= 0]
    ws = float(w["net_pnl"].sum())
    ls = abs(float(l["net_pnl"].sum()))
    return {
        "trades": n,
        "wins": len(w),
        "losses": len(l),
        "win_rate_pct": round(len(w) / n * 100.0, 2) if n else 0.0,
        "net_pnl": round(float(g["net_pnl"].sum()), 2),
        "pf": round(ws / ls, 3) if ls > 0 else (99.0 if ws > 0 else 0.0),
        "avg_r": round(float(g["realized_r"].mean()), 3) if n else 0.0,
        "avg_hold_hrs": round(float(g["hold_hrs"].mean()), 1) if n else 0.0,
        "avg_mfe_r": round(float(g["mfe_r"].mean()), 3) if n else 0.0,
        "funding": round(float(g["funding"].sum()), 2),
    }


def adx_bucket(x: float) -> str:
    if x < 25.0:
        return "20-25 (Weak)"
    if x < 35.0:
        return "25-35 (Moderate)"
    return "35+ (Strong)"


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    df = pd.read_csv(IN_CSV)
    df["adx_band"] = df["adx14"].apply(adx_bucket)

    for dim in ["entry_type", "regime", "adx_band", "reason"]:
        rows = []
        for (cfg, side, val), g in df.groupby(["config", "side", dim]):
            rows.append({"config": cfg, "side": side, dim: val, **agg_stats(g)})
        out = pd.DataFrame(rows)
        out.to_csv(os.path.join(OUT_DIR, f"stage38_by_{dim}.csv"), index=False)
        print(f"\n=== BY {dim.upper()} (D_Adaptive_Combined & A_Original_S4) ===")
        sub = out[out["config"].isin(["A_Original_S4", "D_Adaptive_Combined", "B_Bullish_LONG_Pullback", "C_Bearish_SHORT_Breakout"])]
        print(sub.to_string(index=False))

    # Worst-performing setup combinations (config x side x entry_type x regime x adx_band)
    setup_rows = []
    for (cfg, side, et, reg, adx_b), g in df.groupby(["config", "side", "entry_type", "regime", "adx_band"]):
        setup_rows.append({"config": cfg, "side": side, "entry_type": et, "regime": reg, "adx_band": adx_b, **agg_stats(g)})
    setup_df = pd.DataFrame(setup_rows).sort_values("net_pnl")
    setup_df.to_csv(os.path.join(OUT_DIR, "stage38_setup_matrix.csv"), index=False)
    print("\n=== WORST SETUPS (net_pnl ascending) ===")
    print(setup_df.head(12).to_string(index=False))

    # Losing-trade forensics (mfe_r buckets & hold duration on losing trades only)
    losers = df[df["net_pnl"] <= 0].copy()
    l_rows = []
    for (cfg, side), g in losers.groupby(["config", "side"]):
        l_rows.append({
            "config": cfg,
            "side": side,
            "losing_trades": len(g),
            "net_loss": round(float(g["net_pnl"].sum()), 2),
            "avg_loss": round(float(g["net_pnl"].mean()), 2),
            "avg_hold_hrs": round(float(g["hold_hrs"].mean()), 1),
            "funding_paid": round(float(g["funding"].sum()), 2),
            "immediate_fail_mfe_lt_0_5r": int((g["mfe_r"] < 0.5).sum()),
            "mid_fail_mfe_0_5_to_1_0r": int(((g["mfe_r"] >= 0.5) & (g["mfe_r"] < 1.0)).sum()),
            "reversal_mfe_ge_1_0r": int((g["mfe_r"] >= 1.0).sum()),
            "near_target_mfe_ge_2_0r": int((g["mfe_r"] >= 2.0).sum()),
        })
    l_df = pd.DataFrame(l_rows)
    l_df.to_csv(os.path.join(OUT_DIR, "stage38_losing_patterns.csv"), index=False)
    print("\n=== LOSING TRADE PATH PATTERNS ===")
    print(l_df.to_string(index=False))


if __name__ == "__main__":
    main()
