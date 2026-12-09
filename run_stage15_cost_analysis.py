"""Stage 15 — Read-Only Genuine CoinDCX Historical Cost Analysis.
Separates FY 2025-26 vs FY 2026-27, all market categories, and BTC vs ETH.
"""
import datetime
import json
import os
import pandas as pd
import fee_reconciliation as fr

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(BASE_DIR, "data_cache")


def main():
    fy26 = fr.parse_coindcx_xlsx(os.path.join(CACHE_DIR, "Sumanlakavath_1208202610475720261208-7-1wwkpon.xlsx"))
    fy27 = fr.parse_coindcx_xlsx(os.path.join(CACHE_DIR, "Sumanlakavath_1208202610461920261208-7-1yt33ik.xlsx"))

    run_ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_dir = os.path.join(BASE_DIR, "backtest_results", f"stage15_{run_ts}")
    os.makedirs(out_dir, exist_ok=False)

    report = {"run_id": f"stage15_{run_ts}", "fiscal_years": {}}

    for fy_label, parsed in [("FY 2025-26 (1-Apr-2025 to 31-Mar-2026)", fy26), ("FY 2026-27 (1-Apr-2026 to 31-Dec-2026)", fy27)]:
        df = pd.DataFrame(parsed["records"])
        fy_out = {"by_market_type": {}, "futures_by_asset": {}, "spot_effective_rates": []}
        if df.empty:
            report["fiscal_years"][fy_label] = fy_out
            continue

        for mtype, g in df.groupby("market_type"):
            fy_out["by_market_type"][mtype] = {
                "records": int(len(g)),
                "fees_inr": round(float(g["fee_inr"].sum()), 6),
                "funding_inr": round(float(g["funding_inr"].sum()), 6),
                "gross_pnl_inr": round(float(g["gross_pnl_inr"].sum()), 6),
                "tds_inr_separate": round(float(g["tds_inr"].sum()), 6),
                "has_notional_and_qty": bool(g["price"].notna().all() and g["qty"].notna().all()),
                "has_maker_taker": False,
            }

        fut = df[df["market_type"] == "futures"]
        if not fut.empty:
            for asset, g in fut.groupby("market"):
                by_ord = g[g["side"] == "BY ORDER"]
                by_fund = g[g["side"] == "BY FUNDING"]
                fy_out["futures_by_asset"][asset] = {
                    "order_tx_count": int(len(by_ord)),
                    "funding_tx_count": int(len(by_fund)),
                    "fees_inr": round(float(by_ord["fee_inr"].sum()), 6),
                    "gross_pnl_inr": round(float(by_ord["gross_pnl_inr"].sum()), 6),
                    "funding_inr": round(float(by_fund["funding_inr"].sum()), 6),
                    "net_pnl_excl_tds_inr": round(float(by_ord["gross_pnl_inr"].sum() - by_ord["fee_inr"].sum() + by_fund["funding_inr"].sum()), 6),
                    "completeness": "INCOMPLETE_FOR_RATE_PCT (missing qty, fill_price, notional, maker/taker)",
                }

        spot_df = df[df["market_type"].isin(["spot", "spot_instant"])]
        if not spot_df.empty:
            for _, r in spot_df.iterrows():
                notional = (r["price"] or 0.0) * (r["qty"] or 0.0)
                eff_pct = (r["fee_inr"] / notional * 100.0) if notional > 0 else None
                fy_out["spot_effective_rates"].append({
                    "market_type": r["market_type"], "pair": r["market"], "side": r["side"],
                    "notional_inr": round(notional, 4), "fee_inr": round(r["fee_inr"], 6),
                    "effective_fee_pct": round(eff_pct, 4) if eff_pct is not None else None,
                    "tds_inr_separate": round(r["tds_inr"], 6),
                })

        report["fiscal_years"][fy_label] = fy_out

    with open(os.path.join(out_dir, "stage15_cost_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print(f"Stage 15 report saved to: {out_dir}")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
