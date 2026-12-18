"""S4 BTC Futures Only — 1:3 RR: No Breakeven vs. Breakeven at +2.0R (1:2)."""
import json
import os
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.abspath(__file__))
SCRATCH = r"C:\Users\suman\.gemini\antigravity\brain\42c39624-1c39-4d5e-8526-136daf3ca924\scratch"
OUT_DIR = os.path.join(REPO, "backtest_results", "s4_btc_futures_1to3_compare")
sys.path.insert(0, REPO)

import accounting
import market_data
import strategy

INIT_CAP = 20000.0
FEE_PCT = 0.059   # ESTIMATED (0.05% + 18% GST)
SLIP_PCT = 0.05   # ESTIMATED
FUND_PCT = 0.01   # ESTIMATED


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
    comb["ts_sec"] = comb["time"].astype(float) / 1000.0
    comb["dt"] = pd.to_datetime(comb["ts_sec"], unit="s", utc=True)
    return comb


def precompute_signals(h1: pd.DataFrame, h4: pd.DataFrame) -> list:
    """Exact causal equivalent of strategy.evaluate(h4_slice, h1.iloc[:i+1]) without O(N^2) slicing."""
    e50_4 = strategy.ema(h4["close"], 50).to_numpy()
    e200_4 = strategy.ema(h4["close"], 200).to_numpy()
    c4 = h4["close"].to_numpy()
    h4_ts = h4["ts_sec"].to_numpy()

    e20 = strategy.ema(h1["close"], 20).to_numpy()
    e50 = strategy.ema(h1["close"], 50).to_numpy()
    a14 = strategy.atr(h1, 14).to_numpy()
    adx14 = strategy.adx(h1, 14).to_numpy()
    h1_close = h1["close"].to_numpy()
    h1_high = h1["high"].to_numpy()
    h1_low = h1["low"].to_numpy()
    h1_vol = h1["volume"].to_numpy()
    h1_ts = h1["ts_sec"].to_numpy()

    sigs = [("NO_TRADE", None, "")] * len(h1)
    j4 = -1
    for i in range(60, len(h1)):
        bts = float(h1_ts[i])
        while j4 + 1 < len(h4_ts) and h4_ts[j4 + 1] + 10800.0 <= bts:
            j4 += 1
        if j4 + 1 < 210:
            continue
        p4 = float(c4[j4])
        if p4 > e50_4[j4] and p4 > e200_4[j4]:
            trend = "UP"
        elif p4 < e50_4[j4] and p4 < e200_4[j4]:
            trend = "DOWN"
        else:
            continue

        ax = float(adx14[i])
        a = float(a14[i])
        if not (ax > 20.0):
            continue

        vol_ok = float(h1_vol[i]) > 1.2 * float(h1_vol[i - 20 : i].mean())
        hh = float(h1_high[i - 20 : i].max())
        ll = float(h1_low[i - 20 : i].min())
        lc = float(h1_close[i])
        pc = float(h1_close[i - 1])

        if trend == "UP" and e20[i] > e50[i]:
            pullback = float(h1_low[i - 3 : i + 1].min()) <= float(e20[i - 3 : i + 1].max()) and lc > e20[i] and lc > pc
            breakout = lc > hh and vol_ok
            if pullback or breakout:
                sigs[i] = ("LONG", a, "breakout+volume" if breakout else "pullback to EMA20")
        elif trend == "DOWN" and e20[i] < e50[i]:
            pullback = float(h1_high[i - 3 : i + 1].max()) >= float(e20[i - 3 : i + 1].min()) and lc < e20[i] and lc < pc
            breakdown = lc < ll and vol_ok
            if pullback or breakdown:
                sigs[i] = ("SHORT", a, "breakdown+volume" if breakdown else "pullback to EMA20")
    return sigs


def run_variant(h1: pd.DataFrame, sigs: list, start_date: str, end_date: str, be_r: float | None, cost_mult: float = 1.0) -> dict:
    fee = FEE_PCT * cost_mult
    slip = SLIP_PCT * cost_mult
    fund = FUND_PCT * cost_mult
    start_ts = pd.Timestamp(start_date, tz="UTC").timestamp()
    end_ts = pd.Timestamp(end_date, tz="UTC").timestamp() + 86399.0

    eq = INIT_CAP
    pk = INIT_CAP
    max_dd = 0.0
    open_pos = None
    trades = []
    eq_curve = []
    cur_day = None
    day_start_eq = INIT_CAP
    blocked_day = None
    daily_loss_breaches = 0

    for i in range(60, len(h1)):
        bar = h1.iloc[i]
        bts = float(bar["ts_sec"])
        if bts < start_ts or bts > end_ts:
            continue

        uday = int(bts // 86400)
        if uday != cur_day:
            cur_day = uday
            if open_pos is None:
                day_start_eq = eq
            else:
                d = 1 if open_pos["side"] == "LONG" else -1
                q, ent = open_pos["qty"], open_pos["entry"]
                mtm_open = eq + (float(bar["open"]) - ent) * q * d - open_pos["ef"] - open_pos["es"]
                mtm_open -= accounting.calc_fee(bar["open"], q, fee) + accounting.calc_slippage(bar["open"], q, slip)
                mtm_open -= accounting.calc_funding(ent, q, open_pos["opened_at"], bts, fund, "futures")
                day_start_eq = mtm_open

        closed_bar = False
        if open_pos is not None:
            exited, exit_px, reason = False, None, None
            d = 1 if open_pos["side"] == "LONG" else -1
            fav_px = max(0.0, float(bar["high"]) - open_pos["entry"]) if d == 1 else max(0.0, open_pos["entry"] - float(bar["low"]))
            adv_px = max(0.0, open_pos["entry"] - float(bar["low"])) if d == 1 else max(0.0, float(bar["high"]) - open_pos["entry"])
            open_pos["mfe_px"] = max(open_pos["mfe_px"], fav_px)
            open_pos["mae_px"] = max(open_pos["mae_px"], adv_px)

            if open_pos["side"] == "LONG":
                if float(bar["low"]) <= open_pos["stop"]:
                    exit_px = min(float(bar["open"]), open_pos["stop"])
                    reason = "breakeven" if abs(open_pos["stop"] - open_pos["entry"]) < 1e-9 else "stop"
                    exited = True
                elif float(bar["high"]) >= open_pos["tp"]:
                    exit_px, reason, exited = open_pos["tp"], "take_profit", True
                elif be_r is not None and float(bar["high"]) >= open_pos["entry"] + be_r * open_pos["r_dist"] and open_pos["stop"] < open_pos["entry"]:
                    open_pos["stop"] = open_pos["entry"]
            else:
                if float(bar["high"]) >= open_pos["stop"]:
                    exit_px = max(float(bar["open"]), open_pos["stop"])
                    reason = "breakeven" if abs(open_pos["stop"] - open_pos["entry"]) < 1e-9 else "stop"
                    exited = True
                elif float(bar["low"]) <= open_pos["tp"]:
                    exit_px, reason, exited = open_pos["tp"], "take_profit", True
                elif be_r is not None and float(bar["low"]) <= open_pos["entry"] - be_r * open_pos["r_dist"] and open_pos["stop"] > open_pos["entry"]:
                    open_pos["stop"] = open_pos["entry"]

            if exited:
                closed_bar = True
                qty, entry = open_pos["qty"], open_pos["entry"]
                xf, xs = accounting.calc_fee(exit_px, qty, fee), accounting.calc_slippage(exit_px, qty, slip)
                fd = accounting.calc_funding(entry, qty, open_pos["opened_at"], bts, fund, "futures")
                gross = (float(exit_px) - entry) * qty * d
                fees, slp = open_pos["ef"] + xf, open_pos["es"] + xs
                net = gross - fees - slp - fd
                eq += net
                r_d = open_pos["r_dist"]
                trades.append({
                    "pair": "B-BTC_USDT", "side": open_pos["side"],
                    "opened_at": open_pos["opened_at"], "closed_at": bts,
                    "entry": entry, "exit": float(exit_px), "sl": open_pos["stop"], "tp": open_pos["tp"],
                    "qty": qty, "notional": entry * qty,
                    "gross_pnl": gross, "fees": fees, "slippage": slp, "funding": fd, "pnl": net,
                    "reason": reason, "hold_hrs": (bts - open_pos["opened_at"]) / 3600.0,
                    "mae_r": open_pos["mae_px"] / r_d if r_d > 0 else 0.0,
                    "mfe_r": open_pos["mfe_px"] / r_d if r_d > 0 else 0.0,
                })
                open_pos = None

        # 5% daily loss limit check
        if open_pos is None:
            mtm = eq
        else:
            d = 1 if open_pos["side"] == "LONG" else -1
            q, ent = open_pos["qty"], open_pos["entry"]
            mtm = eq + (float(bar["close"]) - ent) * q * d - open_pos["ef"] - open_pos["es"]
            mtm -= accounting.calc_fee(bar["close"], q, fee) + accounting.calc_slippage(bar["close"], q, slip)
            mtm -= accounting.calc_funding(ent, q, open_pos["opened_at"], bts, fund, "futures")

        if blocked_day != uday and day_start_eq > 0 and (mtm - day_start_eq) <= -day_start_eq * 0.05:
            daily_loss_breaches += 1
            blocked_day = uday
            if open_pos is not None:
                closed_bar = True
                qty, entry = open_pos["qty"], open_pos["entry"]
                d = 1 if open_pos["side"] == "LONG" else -1
                exit_px = float(bar["close"])
                xf, xs = accounting.calc_fee(exit_px, qty, fee), accounting.calc_slippage(exit_px, qty, slip)
                fd = accounting.calc_funding(entry, qty, open_pos["opened_at"], bts, fund, "futures")
                gross = (exit_px - entry) * qty * d
                fees, slp = open_pos["ef"] + xf, open_pos["es"] + xs
                net = gross - fees - slp - fd
                eq += net
                r_d = open_pos["r_dist"]
                trades.append({
                    "pair": "B-BTC_USDT", "side": open_pos["side"],
                    "opened_at": open_pos["opened_at"], "closed_at": bts,
                    "entry": entry, "exit": exit_px, "sl": open_pos["stop"], "tp": open_pos["tp"],
                    "qty": qty, "notional": entry * qty,
                    "gross_pnl": gross, "fees": fees, "slippage": slp, "funding": fd, "pnl": net,
                    "reason": "daily_loss_limit", "hold_hrs": (bts - open_pos["opened_at"]) / 3600.0,
                    "mae_r": open_pos["mae_px"] / r_d if r_d > 0 else 0.0,
                    "mfe_r": open_pos["mfe_px"] / r_d if r_d > 0 else 0.0,
                })
                open_pos = None
                mtm = eq

        if not closed_bar and open_pos is None and blocked_day != uday and eq > 0:
            sig, a, _ = sigs[i]
            if sig in ("LONG", "SHORT") and a and a == a and a > 0:
                entry = float(bar["close"])
                stop, _, r_dist = strategy.swing_stop_and_tp(h1.iloc[max(0, i - 60) : i + 1], sig, entry, a)
                if r_dist > 0:
                    tp = entry + 3.0 * r_dist if sig == "LONG" else entry - 3.0 * r_dist
                    ch_rate = (fee + slip) / 100.0
                    loss_u = r_dist + (entry + max(0.0, stop)) * ch_rate
                    qty = min((eq * 0.005) / loss_u, eq * 3.0 / entry) if loss_u > 0 else 0.0
                    if qty > 0:
                        open_pos = {
                            "opened_at": bts, "side": sig, "entry": entry, "stop": stop, "tp": tp,
                            "r_dist": r_dist, "qty": qty, "mae_px": 0.0, "mfe_px": 0.0,
                            "ef": accounting.calc_fee(entry, qty, fee),
                            "es": accounting.calc_slippage(entry, qty, slip),
                        }

        pk = max(pk, mtm)
        dd_pct = (pk - mtm) / pk * 100.0 if pk > 0 else 0.0
        max_dd = max(max_dd, dd_pct)
        eq_curve.append({"ts": bts, "equity": mtm})

    tdf = pd.DataFrame(trades)
    if be_r is None and len(tdf):
        assert (tdf["reason"] == "breakeven").sum() == 0

    w_sum = float(tdf[tdf["pnl"] > 0]["pnl"].sum()) if len(tdf) else 0.0
    l_sum = abs(float(tdf[tdf["pnl"] <= 0]["pnl"].sum())) if len(tdf) else 0.0
    pf = round(w_sum / l_sum, 3) if l_sum > 0 else (99.0 if w_sum > 0 else 0.0)
    net_pnl = float(tdf["pnl"].sum()) if len(tdf) else 0.0
    return {
        "be_r": be_r,
        "trades": len(tdf),
        "wins": int((tdf["pnl"] > 0).sum()) if len(tdf) else 0,
        "losses": int((tdf["pnl"] <= 0).sum()) if len(tdf) else 0,
        "be_exits": int((tdf["reason"] == "breakeven").sum()) if len(tdf) else 0,
        "win_rate_pct": round(float((tdf["pnl"] > 0).mean() * 100.0), 2) if len(tdf) else 0.0,
        "gross_pnl": round(float(tdf["gross_pnl"].sum()), 2) if len(tdf) else 0.0,
        "fees": round(float(tdf["fees"].sum()), 2) if len(tdf) else 0.0,
        "slippage": round(float(tdf["slippage"].sum()), 2) if len(tdf) else 0.0,
        "funding": round(float(tdf["funding"].sum()), 2) if len(tdf) else 0.0,
        "net_pnl": round(net_pnl, 2),
        "return_pct": round(net_pnl / INIT_CAP * 100.0, 2),
        "final_equity": round(INIT_CAP + net_pnl, 2),
        "profit_factor": pf,
        "max_dd_pct": round(max_dd, 2),
        "avg_hold_hrs": round(float(tdf["hold_hrs"].mean()), 2) if len(tdf) else 0.0,
        "exit_reasons": tdf["reason"].value_counts().to_dict() if len(tdf) else {},
        "tdf": tdf,
        "eq_df": pd.DataFrame(eq_curve),
    }


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    h1 = load_btc_1h()
    h4 = market_data.resample_1h_to_4h(h1)
    h4["ts_sec"] = h4["time"].astype(float) / 1000.0
    sigs = precompute_signals(h1, h4)

    windows = [
        ("Full (2025-05-06..2026-12-08)", "2025-05-06", "2026-12-08"),
        ("365d (2025-12-08..2026-12-08)", "2025-12-08", "2026-12-08"),
    ]
    out_summary = {"pair": "B-BTC_USDT", "market": "futures", "cost_status": "ESTIMATED", "results": []}

    for wlabel, sdate, edate in windows:
        nobe = run_variant(h1, sigs, sdate, edate, be_r=None, cost_mult=1.0)
        be2r = run_variant(h1, sigs, sdate, edate, be_r=2.0, cost_mult=1.0)

        tag = "full" if "Full" in wlabel else "365d"
        nobe["tdf"].to_csv(os.path.join(OUT_DIR, f"btc_1to3_nobe_{tag}_trades.csv"), index=False)
        be2r["tdf"].to_csv(os.path.join(OUT_DIR, f"btc_1to3_be2r_{tag}_trades.csv"), index=False)

        for vname, v in [("1:3 No-BE", nobe), ("1:3 BE@+2.0R", be2r)]:
            tdf = v["tdf"]
            dir_stats = {}
            for side in ["LONG", "SHORT"]:
                sub = tdf[tdf["side"] == side]
                dir_stats[side] = {
                    "trades": len(sub),
                    "wins": int((sub["pnl"] > 0).sum()) if len(sub) else 0,
                    "net_pnl": round(float(sub["pnl"].sum()), 2) if len(sub) else 0.0,
                }
            row = {k: v[k] for k in ["trades", "wins", "losses", "be_exits", "win_rate_pct", "gross_pnl", "fees", "slippage", "funding", "net_pnl", "return_pct", "final_equity", "profit_factor", "max_dd_pct", "avg_hold_hrs", "exit_reasons"]}
            row["window"] = wlabel
            row["variant"] = vname
            row["direction"] = dir_stats
            out_summary["results"].append(row)

        if tag == "full":
            fig, ax = plt.subplots(figsize=(11, 4.8))
            for lbl, d, col in [("1:3 No-BE", nobe, "#f7931a"), ("1:3 BE @ +2.0R (1:2)", be2r, "#2563eb")]:
                eqd = d["eq_df"]
                dt = pd.to_datetime(eqd["ts"], unit="s", utc=True)
                ax.plot(dt, eqd["equity"], label=f"{lbl} (Net {d['net_pnl']:+.2f}, DD {d['max_dd_pct']}%)", color=col, linewidth=1.6)
            ax.axhline(INIT_CAP, color="#64748b", linestyle="--", linewidth=1.0)
            ax.set_title("S4 BTC Futures (1:3 RR): No Breakeven vs. Breakeven at +2.0R (1:2)")
            ax.set_ylabel("Mark-to-Market Equity (USDT)")
            ax.grid(alpha=0.3)
            ax.legend()
            plt.tight_layout()
            plt.savefig(os.path.join(OUT_DIR, "s4_btc_1to3_nobe_vs_be2r.png"), dpi=140)
            plt.close()

            # Cost sensitivity on full period
            cs = []
            for mult in [1.0, 1.5, 2.0]:
                r_nb = run_variant(h1, sigs, sdate, edate, be_r=None, cost_mult=mult)
                r_b2 = run_variant(h1, sigs, sdate, edate, be_r=2.0, cost_mult=mult)
                cs.append({"mult": mult, "nobe_net": r_nb["net_pnl"], "nobe_pf": r_nb["profit_factor"], "be2r_net": r_b2["net_pnl"], "be2r_pf": r_b2["profit_factor"]})
            out_summary["cost_sensitivity_full"] = cs

    with open(os.path.join(OUT_DIR, "s4_btc_1to3_compare_summary.json"), "w") as f:
        json.dump(out_summary, f, indent=2)

    print("=== S4 BTC FUTURES 1:3 RR: NO-BE vs BE@+2.0R ===")
    for r in out_summary["results"]:
        print(f"\n[{r['window']} | {r['variant']}]")
        print(f"Trades: {r['trades']} (W={r['wins']}, L={r['losses']}, BE_exits={r['be_exits']}, WR={r['win_rate_pct']}%)")
        print(f"Gross: {r['gross_pnl']:+.2f} | Fees: {r['fees']:.2f} | Slip: {r['slippage']:.2f} | Fund: {r['funding']:.2f}")
        print(f"Net: {r['net_pnl']:+.2f} ({r['return_pct']:+.2f}%) | PF: {r['profit_factor']} | MaxDD: {r['max_dd_pct']}% | AvgHold: {r['avg_hold_hrs']}h")
        print(f"Exits: {r['exit_reasons']} | Dir: {r['direction']}")
    print("\nCost sensitivity (Full):", out_summary["cost_sensitivity_full"])


if __name__ == "__main__":
    main()
