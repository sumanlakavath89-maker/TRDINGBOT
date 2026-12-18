"""Stage 38 Supplement — Classify & Plot Reasons for LONG and SHORT Losing Trades (Read-Only)."""
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.abspath(__file__))
IN_CSV = os.path.join(REPO, "backtest_results", "s4_4_regime_adaptive", "s4_4_trade_forensics.csv")
OUT_DIR = os.path.join(REPO, "backtest_results", "stage38_s4_4_long_short_losses")
ARTIFACT_DIR = r"C:\Users\suman\.gemini\antigravity\brain\42c39624-1c39-4d5e-8526-136daf3ca924"


def classify_reason(row: pd.Series) -> str:
    mfe_r = float(row["mfe_r"])
    adx14 = float(row["adx14"])
    hold_hrs = float(row["hold_hrs"])
    et = str(row["entry_type"])

    if mfe_r >= 1.5:
        return "Near-3R / High-MFE Reversal (MFE>=1.5R, No-BE)"
    if mfe_r >= 1.0:
        return "Trend Reversal After +1R Move"
    if hold_hrs >= 168.0 and float(row["funding"]) >= 8.0:
        return "Prolonged Chop + Heavy Funding (>=7d)"
    if et == "breakout_volume" and mfe_r < 0.5:
        return "False Breakout (Immediate Fail <0.5R)"
    if et == "ema20_pullback" and adx14 >= 25.0 and mfe_r < 1.0:
        return "Exhausted Trend Pullback (ADX>=25)"
    if et == "ema20_pullback" and mfe_r < 0.5:
        return "Failed Pullback (Immediate Rollover <0.5R)"
    return "Mid-Move Reversal (0.5R-1.0R MFE)"


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    df = pd.read_csv(IN_CSV)
    d_losers = df[(df["config"] == "D_Adaptive_Combined") & (df["net_pnl"] <= 0)].copy()
    d_losers["loss_reason"] = d_losers.apply(classify_reason, axis=1)

    summary = (
        d_losers.groupby(["side", "loss_reason"], as_index=False)
        .agg(
            losses=("trade_id", "count"),
            gross_pnl=("gross_pnl", "sum"),
            funding=("funding", "sum"),
            net_pnl=("net_pnl", "sum"),
            avg_hold_hrs=("hold_hrs", "mean"),
            avg_mfe_r=("mfe_r", "mean"),
            avg_adx=("adx14", "mean"),
        )
        .sort_values(["side", "net_pnl"])
    )
    summary.to_csv(os.path.join(OUT_DIR, "stage38_loss_reasons_by_side.csv"), index=False)

    # Chart: 3 panels
    fig, axes = plt.subplots(1, 3, figsize=(17, 5.5))

    # Panel 1: Losing trade count by reason (LONG vs SHORT)
    piv_cnt = summary.pivot(index="loss_reason", columns="side", values="losses").fillna(0)
    piv_cnt.plot(kind="barh", ax=axes[0], color=["#dc2626", "#2563eb"])
    axes[0].set_title("Losing Trade Count by Reason (D_Adaptive)")
    axes[0].set_xlabel("Number of Losing Trades")
    axes[0].set_ylabel("")
    axes[0].grid(axis="x", alpha=0.3)

    # Panel 2: Net loss (USDT) by reason (LONG vs SHORT)
    piv_pnl = summary.pivot(index="loss_reason", columns="side", values="net_pnl").fillna(0).abs()
    piv_pnl.plot(kind="barh", ax=axes[1], color=["#dc2626", "#2563eb"])
    axes[1].set_title("Absolute Net Loss (USDT) by Reason")
    axes[1].set_xlabel("Net Loss (USDT)")
    axes[1].set_ylabel("")
    axes[1].set_yticklabels([])
    axes[1].grid(axis="x", alpha=0.3)

    # Panel 3: ADX Band Net PnL (All D_Adaptive Trades: Wins + Losses)
    adx_df = pd.read_csv(os.path.join(OUT_DIR, "stage38_by_adx_band.csv"))
    adx_d = adx_df[adx_df["config"] == "D_Adaptive_Combined"]
    piv_adx = adx_d.pivot(index="adx_band", columns="side", values="net_pnl").reindex(["20-25 (Weak)", "25-35 (Moderate)", "35+ (Strong)"])
    piv_adx.plot(kind="bar", ax=axes[2], color=["#dc2626", "#2563eb"])
    axes[2].axhline(0, color="#334155", linewidth=1.0)
    axes[2].set_title("Net PnL by ADX(14) Strength (D_Adaptive)")
    axes[2].set_ylabel("Net PnL (USDT)")
    axes[2].set_xlabel("ADX(14) Band")
    axes[2].set_xticklabels(axes[2].get_xticklabels(), rotation=15)
    axes[2].grid(axis="y", alpha=0.3)

    plt.tight_layout()
    out_png = os.path.join(OUT_DIR, "stage38_long_short_loss_reasons.png")
    plt.savefig(out_png, dpi=140)
    plt.savefig(os.path.join(ARTIFACT_DIR, "stage38_long_short_loss_reasons.png"), dpi=140)
    plt.close()

    print("=== D_ADAPTIVE_COMBINED LOSING TRADE REASONS ===")
    print(summary.round(2).to_string(index=False))


if __name__ == "__main__":
    main()
