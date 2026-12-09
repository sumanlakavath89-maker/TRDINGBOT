"""Stage 8 — Read-Only Audit of Backtest Integrity, Trade-Count Differences & Transaction Costs."""
import glob
import json
import os
import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STAGE6_DIR = os.path.join(BASE_DIR, "backtest_results", "stage6_20261208_045343")
STAGE7_DIR = os.path.join(BASE_DIR, "backtest_results", "stage7_20261208_045944")


def main():
    # 1 & 2. Reconcile Stage 6 vs Stage 7 Baseline & analyze trade-count differences
    print("=== 1 & 2. STAGE 6 vs STAGE 7 BASELINE & TRADE-COUNT AUDIT ===")
    for pair in ("B-BTC_USDT", "B-ETH_USDT"):
        for mtype in ("spot", "futures"):
            s6 = pd.read_csv(os.path.join(STAGE6_DIR, f"{pair}_{mtype}_mae_mfe.csv"))
            s7_base = pd.read_csv(os.path.join(STAGE7_DIR, f"{pair}_{mtype}_baseline_trades.csv"))
            exact_match = (
                len(s6) == len(s7_base)
                and (s6["opened_at"].values == s7_base["opened_at"].values).all()
                and (s6["closed_at"].values == s7_base["closed_at"].values).all()
                and (s6["net_pnl"].round(2).values == s7_base["pnl"].round(2).values).all()
            )
            print(f"{pair} {mtype}: Stage6({len(s6)}) vs Stage7_Baseline({len(s7_base)}) -> exact_match={exact_match}")

            for mode in ("baseline", "exp_a_be1r", "exp_b_be15r", "exp_c_partial1r", "exp_d_time72h"):
                df = pd.read_csv(os.path.join(STAGE7_DIR, f"{pair}_{mtype}_{mode}_trades.csv"))
                uniq_entries = df["opened_at"].nunique()
                dup_entries = int(df["opened_at"].duplicated().sum())
                # Check overlaps & same-bar re-entries among unique entries
                u_df = df.groupby("opened_at", as_index=False)["closed_at"].max().sort_values("opened_at")
                overlaps = int((u_df["opened_at"].iloc[1:].values < u_df["closed_at"].iloc[:-1].values).sum())
                same_bar = int((u_df["opened_at"].iloc[1:].values == u_df["closed_at"].iloc[:-1].values).sum())
                print(
                    f"  {mode:16s}: rows={len(df):2d}, unique_trades={uniq_entries:2d}, "
                    f"dup_opened_at={dup_entries:2d}, overlaps={overlaps}, same_bar_reentries={same_bar}"
                )

    # 3, 4, 5, 6. Independent Fee, Slippage, Funding, and Net P&L Reconciliation across all 20 Stage 7 CSVs
    print("\n=== 3-6. TRANSACTION COST & NET P&L RECONCILIATION (ALL 20 STAGE 7 CSVs) ===")
    max_fee_err = max_slip_err = max_fund_err = max_net_err = 0.0
    total_rows = 0
    for fpath in sorted(glob.glob(os.path.join(STAGE7_DIR, "*_trades.csv"))):
        fname = os.path.basename(fpath)
        mtype = "spot" if "_spot_" in fname else "futures"
        df = pd.read_csv(fpath)
        total_rows += len(df)
        d = df["side"].map({"LONG": 1, "SHORT": -1})

        entry_fee = df["entry"] * df["qty"] * 0.0005
        exit_fee = df["exit"] * df["qty"] * 0.0005
        calc_fees = entry_fee + exit_fee

        entry_slip = df["entry"] * df["qty"] * 0.0005
        exit_slip = df["exit"] * df["qty"] * 0.0005
        calc_slip = entry_slip + exit_slip

        if mtype == "futures":
            calc_fund = df["entry"] * df["qty"] * 0.0001 * ((df["closed_at"] - df["opened_at"]) / 28800.0)
        else:
            calc_fund = pd.Series(0.0, index=df.index)

        calc_gross = (df["exit"] - df["entry"]) * df["qty"] * d
        calc_net = calc_gross - calc_fees - calc_slip - calc_fund

        fe = float((df["fees"] - calc_fees).abs().max())
        se = float((df["slippage"] - calc_slip).abs().max())
        fne = float((df["funding"] - calc_fund).abs().max())
        ne = float((df["pnl"] - calc_net).abs().max())

        max_fee_err = max(max_fee_err, fe)
        max_slip_err = max(max_slip_err, se)
        max_fund_err = max(max_fund_err, fne)
        max_net_err = max(max_net_err, ne)

    print(
        f"Audited {total_rows} trade rows across 20 CSVs: "
        f"max_fee_err={max_fee_err:.2e}, max_slip_err={max_slip_err:.2e}, "
        f"max_fund_err={max_fund_err:.2e}, max_net_err={max_net_err:.2e}"
    )

    # 8. Check 0.5% risk sizing on Stage 6 (which has exact r_dist and initial_stop)
    print("\n=== 8. POSITION SIZING (0.5% RISK CAP) AUDIT ===")
    for pair in ("B-BTC_USDT", "B-ETH_USDT"):
        for mtype in ("spot", "futures"):
            s6 = pd.read_csv(os.path.join(STAGE6_DIR, f"{pair}_{mtype}_mae_mfe.csv"))
            eq = 5000.0
            max_risk_pct = 0.0
            for _, r in s6.iterrows():
                planned_loss = r["r_dist"] * r["qty"] + (r["entry"] + r["initial_stop"]) * r["qty"] * 0.001
                risk_pct = planned_loss / eq * 100.0
                max_risk_pct = max(max_risk_pct, risk_pct)
                eq += r["net_pnl"]
            print(f"{pair} {mtype}: max_planned_risk_pct={max_risk_pct:.4f}% (limit=0.5000%)")


if __name__ == "__main__":
    main()
