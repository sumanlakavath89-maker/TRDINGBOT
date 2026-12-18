"""Runner for Experimental S4 1:3 RR (+2.5R BE) vs Original S4 1:2 RR (+1.8R BE) at 20,000 USDT."""
import datetime
import json
import os
import sys
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, REPO)

import market_data
import strategy
import backtester_s4_exp as s4exp

IST = ZoneInfo("Asia/Kolkata")
START_DATE = "2026-01-11"
END_DATE = "2026-12-08"
INIT_CAP = 20000.0

COST_CFG = {
    "spot": {"fee": 0.59, "slip": 0.05, "fund": 0.0},
    "futures": {"fee": 0.059, "slip": 0.05, "fund": 0.01},
}


def _pf(s):
    w = float(s[s > 0].sum())
    l = abs(float(s[s < 0].sum()))
    return round(w / l, 3) if l > 0 else (99.0 if w > 0 else 0.0)


def _period_table(tdf, pair, mtype, freq):
    periods = pd.period_range(START_DATE, END_DATE, freq=freq)
    tc = tdf.copy()
    if len(tc) > 0:
        dt_ist = pd.to_datetime(tc["closed_at"], unit="s", utc=True).dt.tz_convert(IST).dt.tz_localize(None)
        tc["period"] = dt_ist.dt.to_period(freq)
    rows = []
    eq_run = INIT_CAP
    for p in periods:
        g = tc[tc["period"] == p] if len(tc) > 0 else tc
        n = len(g)
        net = float(g["pnl"].sum()) if n else 0.0
        ret = net / eq_run * 100.0 if eq_run > 0 else 0.0
        eq_end = eq_run + net
        rows.append({
            "pair": pair, "market_type": mtype, "period": str(p),
            "trades": n, "wins": int((g["pnl"] > 0).sum()) if n else 0,
            "losses": int((g["pnl"] < 0).sum()) if n else 0,
            "net_pnl": round(net, 2), "return_pct": round(ret, 4), "end_equity": round(eq_end, 2),
        })
        eq_run = eq_end
    return pd.DataFrame(rows)


def _summarize(tdf, meta, pair, mtype, variant):
    n = len(tdf)
    w = int((tdf["pnl"] > 0).sum()) if n else 0
    l = int((tdf["pnl"] < 0).sum()) if n else 0
    be_exits = int((tdf["reason"] == "breakeven").sum()) if n else 0
    net = float(tdf["pnl"].sum()) if n else 0.0
    t0 = pd.Timestamp(START_DATE, tz="UTC").timestamp()
    t1 = pd.Timestamp(END_DATE, tz="UTC").timestamp() + 86399.0
    s1, s2 = t0 + 0.50 * (t1 - t0), t0 + 0.75 * (t1 - t0)
    trn = tdf[(tdf["opened_at"] >= t0) & (tdf["opened_at"] < s1)] if n else tdf
    val = tdf[(tdf["opened_at"] >= s1) & (tdf["opened_at"] < s2)] if n else tdf
    oos = tdf[(tdf["opened_at"] >= s2) & (tdf["opened_at"] <= t1)] if n else tdf
    lg = tdf[tdf["side"] == "LONG"] if n else tdf
    sh = tdf[tdf["side"] == "SHORT"] if n else tdf
    return {
        "variant": variant, "pair": pair, "market_type": mtype,
        "trades": n, "wins": w, "losses": l, "breakeven_exits": be_exits,
        "win_rate_pct": round((w / n * 100.0) if n else 0.0, 2),
        "gross_pnl": round(float(tdf["gross_pnl"].sum()), 2) if n else 0.0,
        "fees": round(float(tdf["fees"].sum()), 2) if n else 0.0,
        "slippage": round(float(tdf["slippage"].sum()), 2) if n else 0.0,
        "funding": round(float(tdf["funding"].sum()), 2) if n else 0.0,
        "net_pnl": round(net, 2), "return_pct": round(net / INIT_CAP * 100.0, 2),
        "profit_factor": _pf(tdf["pnl"]) if n else 0.0,
        "max_dd_pct": meta["max_dd_pct"],
        "long_n": len(lg), "long_net": round(float(lg["pnl"].sum()), 2) if len(lg) else 0.0,
        "short_n": len(sh), "short_net": round(float(sh["pnl"].sum()), 2) if len(sh) else 0.0,
        "train_n": len(trn), "train_net": round(float(trn["pnl"].sum()), 2) if len(trn) else 0.0,
        "val_n": len(val), "val_net": round(float(val["pnl"].sum()), 2) if len(val) else 0.0,
        "oos_n": len(oos), "oos_net": round(float(oos["pnl"].sum()), 2) if len(oos) else 0.0,
    }


def main():
    run_ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_dir = os.path.join(REPO, "backtest_results", f"s4_exp_1to3_{run_ts}")
    os.makedirs(out_dir, exist_ok=False)

    end_ts = pd.Timestamp(END_DATE, tz="UTC").timestamp() + 86399.0
    start_ts = pd.Timestamp(START_DATE, tz="UTC").timestamp()

    t13_list, t12_list, wk13_list, mo13_list, sum_rows = [], [], [], [], []
    for pair in ("B-BTC_USDT", "B-ETH_USDT"):
        h1 = pd.read_csv(os.path.join(REPO, "data_cache", f"{pair}_1h.csv"))
        h1["ts_sec"] = h1["time"].astype(float) / 1000.0
        h1["dt"] = pd.to_datetime(h1["ts_sec"], unit="s", utc=True)
        h4 = market_data.resample_1h_to_4h(h1)
        h4["ts_sec"] = h4["time"].astype(float) / 1000.0

        h1_in = h1[h1["ts_sec"] <= end_ts].iloc[:-1].reset_index(drop=True)
        h4_in = h4[h4["ts_sec"] <= end_ts].iloc[:-1].reset_index(drop=True)
        h4_ready = h4_in["ts_sec"].values + 10800.0

        sigs = [("NO_TRADE", None)] * len(h1_in)
        for i in range(60, len(h1_in)):
            bts = float(h1_in["ts_sec"].iloc[i])
            if bts < start_ts:
                continue
            h4_sl = h4_in[h4_ready <= bts]
            if len(h4_sl) >= 210:
                s, a, _ = strategy.evaluate(h4_sl, h1_in.iloc[max(0, i - 60) : i + 1])
                sigs[i] = (s, a)

        for mtype in ("spot", "futures"):
            cc = COST_CFG[mtype]
            t13, m13 = s4exp.run_s4_experimental(
                pair, mtype, h1, h4, START_DATE, END_DATE,
                initial_capital=INIT_CAP, risk_pct=0.5, daily_loss_pct=5.0,
                fee_pct=cc["fee"], slippage_pct=cc["slip"], funding_rate_pct=cc["fund"],
                tp_r=3.0, be_r=2.5, precomputed_sigs=sigs,
            )
            t12, m12 = s4exp.run_s4_experimental(
                pair, mtype, h1, h4, START_DATE, END_DATE,
                initial_capital=INIT_CAP, risk_pct=0.5, daily_loss_pct=5.0,
                fee_pct=cc["fee"], slippage_pct=cc["slip"], funding_rate_pct=cc["fund"],
                tp_r=2.0, be_r=1.8, precomputed_sigs=sigs,
            )
            if len(t13) > 0:
                t13_list.append(t13)
            if len(t12) > 0:
                t12_list.append(t12)
            wk13_list.append(_period_table(t13, pair, mtype, "W-SUN"))
            mo13_list.append(_period_table(t13, pair, mtype, "M"))
            sum_rows.append(_summarize(t13, m13, pair, mtype, "S4_1to3_BE25"))
            sum_rows.append(_summarize(t12, m12, pair, mtype, "S4_1to2_BE18"))

    pd.concat(t13_list, ignore_index=True).to_csv(os.path.join(out_dir, "s4_1to3_trades.csv"), index=False)
    pd.concat(t12_list, ignore_index=True).to_csv(os.path.join(out_dir, "s4_1to2_trades.csv"), index=False)
    wk_df = pd.concat(wk13_list, ignore_index=True)
    mo_df = pd.concat(mo13_list, ignore_index=True)
    wk_df.to_csv(os.path.join(out_dir, "s4_1to3_weekly.csv"), index=False)
    mo_df.to_csv(os.path.join(out_dir, "s4_1to3_monthly.csv"), index=False)

    with open(os.path.join(out_dir, "s4_1to3_vs_1to2_summary.json"), "w", encoding="utf-8") as f:
        json.dump({"initial_capital": INIT_CAP, "summaries": sum_rows}, f, indent=2)

    print("Saved S4 1:3 vs 1:2 results to:", out_dir)
    print(pd.DataFrame(sum_rows).to_string(index=False))
    for p in ("B-BTC_USDT", "B-ETH_USDT"):
        for m in ("spot", "futures"):
            wsub = wk_df[(wk_df["pair"] == p) & (wk_df["market_type"] == m)]
            msub = mo_df[(mo_df["pair"] == p) & (mo_df["market_type"] == m)]
            print(f"{p} {m} 1:3 -> Weeks: {(wsub['net_pnl']>0).sum()}P/{(wsub['net_pnl']<0).sum()}L/{(wsub['net_pnl']==0).sum()}Z | Months: {(msub['net_pnl']>0).sum()}P/{(msub['net_pnl']<0).sum()}L/{(msub['net_pnl']==0).sum()}Z")


if __name__ == "__main__":
    main()
