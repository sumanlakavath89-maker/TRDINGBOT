"""Stage 41 — Reduce LONG Exhausted Trend Losses (ADX >= 25) (Read-Only Research)."""
import json
import os
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.abspath(__file__))
PREV_S41 = os.path.join(REPO, "backtest_results", "stage41_long_ema20_investigation", "stage41_trade_forensics.csv")
OUT_DIR = os.path.join(REPO, "backtest_results", "stage41_long_exhausted_trend")
sys.path.insert(0, REPO)

import accounting
import market_data
import strategy
import run_s4_4_regime_adaptive as s44

INIT_CAP = 20000.0
START_DATE = "2025-05-06"
END_DATE = "2026-12-08"


def build_features(h1: pd.DataFrame, h4: pd.DataFrame) -> tuple[list, dict]:
    """Causal 1H & 4H features for every bar (zero look-ahead)."""
    e50_4 = strategy.ema(h4["close"], 50).to_numpy()
    e200_4 = strategy.ema(h4["close"], 200).to_numpy()
    c4 = h4["close"].to_numpy()
    h4_ts = h4["ts_sec"].to_numpy()

    e20 = strategy.ema(h1["close"], 20).to_numpy()
    e50 = strategy.ema(h1["close"], 50).to_numpy()
    a14 = strategy.atr(h1, 14).to_numpy()
    adx14 = strategy.adx(h1, 14).to_numpy()

    h1_open = h1["open"].to_numpy()
    h1_high = h1["high"].to_numpy()
    h1_low = h1["low"].to_numpy()
    h1_close = h1["close"].to_numpy()
    h1_vol = h1["volume"].to_numpy()
    h1_ts = h1["ts_sec"].to_numpy()

    sigs = [("NO_TRADE", None, "")] * len(h1)
    meta = {}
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

        vol_mean = float(h1_vol[i - 20 : i].mean())
        vol_ok = float(h1_vol[i]) > 1.2 * vol_mean
        hh = float(h1_high[i - 20 : i].max())
        ll = float(h1_low[i - 20 : i].min())
        lc, lo, lh, llow = float(h1_close[i]), float(h1_open[i]), float(h1_high[i]), float(h1_low[i])
        pc = float(h1_close[i - 1])

        sig, reason = "NO_TRADE", ""
        if trend == "UP" and e20[i] > e50[i]:
            pullback = float(h1_low[i - 3 : i + 1].min()) <= float(e20[i - 3 : i + 1].max()) and lc > e20[i] and lc > pc
            breakout = lc > hh and vol_ok
            if pullback or breakout:
                sig = "LONG"
                reason = "breakout_volume" if breakout else "ema20_pullback"
        elif trend == "DOWN" and e20[i] < e50[i]:
            pullback = float(h1_high[i - 3 : i + 1].max()) >= float(e20[i - 3 : i + 1].min()) and lc < e20[i] and lc < pc
            breakdown = lc < ll and vol_ok
            if pullback or breakdown:
                sig = "SHORT"
                reason = "breakout_volume" if breakdown else "ema20_pullback"

        if sig in ("LONG", "SHORT"):
            rng = max(1e-9, lh - llow)
            sigs[i] = (sig, a, reason)
            meta[i] = {
                "entry_type": reason,
                "regime": s44.h4_regime(p4, float(e50_4[j4]), float(e200_4[j4])),
                "adx14": float(ax),
                "adx_slope_3b": float(ax - adx14[i - 3]),
                "ema20_dist_atr": float((lc - e20[i]) / a) if a > 0 else 0.0,
                "ema20_slope_3b_pct": float((e20[i] - e20[i - 3]) / e20[i - 3] * 100.0) if e20[i - 3] > 0 else 0.0,
                "body_ratio": float(abs(lc - lo) / rng),
                "bullish_candle": bool(lc > lo),
                "pullback_depth_atr": float((e20[i] - float(h1_low[i - 3 : i + 1].min())) / a) if a > 0 else 0.0,
                "vol_ratio": float(h1_vol[i] / vol_mean) if vol_mean > 0 else 0.0,
            }
    return sigs, meta


def long_filter_a(m: dict) -> bool:
    return True


def long_filter_b(m: dict) -> bool:
    """ADX >= 25 only when ADX is rising (adx_slope_3b > 0); allow 20 < ADX < 25 unconditionally."""
    return m["adx14"] < 25.0 or m["adx_slope_3b"] > 0.0


def long_filter_c(m: dict, max_ext_atr: float = 1.5) -> bool:
    """Reject excessively extended entries from 1H EMA20."""
    return m["ema20_dist_atr"] <= max_ext_atr


def long_filter_d(m: dict, min_body_ratio: float = 0.45) -> bool:
    """Require confirmed bullish candle close with strong body."""
    return m["bullish_candle"] and m["body_ratio"] >= min_body_ratio


def long_filter_e(m: dict) -> bool:
    """Require positive 1H EMA20 slope (momentum intact)."""
    return m["ema20_slope_3b_pct"] > 0.0


def run_sim(h1: pd.DataFrame, sigs: list, meta: dict, long_fn, name: str, rr: float = 2.0, be_r: float | None = 1.8, start_date: str = START_DATE, end_date: str = END_DATE, sides: tuple[str, ...] = ("LONG", "SHORT")) -> dict:
    fee, slip, fund = s44.FEE_PCT, s44.SLIP_PCT, s44.FUND_PCT
    start_ts = pd.Timestamp(start_date, tz="UTC").timestamp()
    end_ts = pd.Timestamp(end_date, tz="UTC").timestamp() + 86399.0

    h1_ts = h1["ts_sec"].to_numpy()
    h1_open = h1["open"].to_numpy()
    h1_high = h1["high"].to_numpy()
    h1_low = h1["low"].to_numpy()
    h1_close = h1["close"].to_numpy()

    eq, pk, max_dd = INIT_CAP, INIT_CAP, 0.0
    open_pos, trades, eq_curve = None, [], []
    cur_day, day_start_eq, blocked_day = None, INIT_CAP, None

    for i in range(60, len(h1)):
        bts = float(h1_ts[i])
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
                mtm_o = eq + (float(h1_open[i]) - ent) * q * d - open_pos["ef"] - open_pos["es"]
                mtm_o -= accounting.calc_fee(h1_open[i], q, fee) + accounting.calc_slippage(h1_open[i], q, slip)
                mtm_o -= accounting.calc_funding(ent, q, open_pos["opened_at"], bts, fund, "futures")
                day_start_eq = mtm_o

        closed_bar = False
        if open_pos is not None:
            exited, exit_px, reason = False, None, None
            d = 1 if open_pos["side"] == "LONG" else -1
            fav_px = max(0.0, float(h1_high[i]) - open_pos["entry"]) if d == 1 else max(0.0, open_pos["entry"] - float(h1_low[i]))
            adv_px = max(0.0, open_pos["entry"] - float(h1_low[i])) if d == 1 else max(0.0, float(h1_high[i]) - open_pos["entry"])
            open_pos["mfe_px"] = max(open_pos["mfe_px"], fav_px)
            open_pos["mae_px"] = max(open_pos["mae_px"], adv_px)

            if open_pos["side"] == "LONG":
                if float(h1_low[i]) <= open_pos["stop"]:
                    exit_px = min(float(h1_open[i]), open_pos["stop"])
                    reason = "breakeven" if abs(open_pos["stop"] - open_pos["entry"]) < 1e-9 else "stop"
                    exited = True
                elif float(h1_high[i]) >= open_pos["tp"]:
                    exit_px, reason, exited = open_pos["tp"], "take_profit", True
                elif be_r is not None and float(h1_high[i]) >= open_pos["entry"] + be_r * open_pos["r_dist"] and open_pos["stop"] < open_pos["entry"]:
                    open_pos["stop"] = open_pos["entry"]
            else:
                if float(h1_high[i]) >= open_pos["stop"]:
                    exit_px = max(float(h1_open[i]), open_pos["stop"])
                    reason = "breakeven" if abs(open_pos["stop"] - open_pos["entry"]) < 1e-9 else "stop"
                    exited = True
                elif float(h1_low[i]) <= open_pos["tp"]:
                    exit_px, reason, exited = open_pos["tp"], "take_profit", True
                elif be_r is not None and float(h1_low[i]) <= open_pos["entry"] - be_r * open_pos["r_dist"] and open_pos["stop"] > open_pos["entry"]:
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
                risk_usdt = open_pos["risk_usdt"]
                mfe_r = open_pos["mfe_px"] / r_d if r_d > 0 else 0.0
                m = open_pos["meta"]
                if net > 0:
                    lcat = "winner"
                elif reason == "breakeven":
                    lcat = "breakeven_cost_loss"
                elif mfe_r >= 1.5:
                    lcat = "high_mfe_reversal_ge1_5r"
                elif mfe_r >= 1.0:
                    lcat = "trend_reversal_ge1_0r"
                elif m["adx14"] >= 25.0:
                    lcat = "exhausted_trend_adx_ge25"
                elif mfe_r < 0.5:
                    lcat = "immediate_failed_pullback_lt0_5r"
                else:
                    lcat = "mid_move_reversal_0_5_1_0r"

                dt_open = pd.to_datetime(open_pos["opened_at"], unit="s", utc=True)
                trades.append({
                    "experiment": name,
                    "side": open_pos["side"],
                    "opened_at_utc": dt_open.strftime("%Y-%m-%d %H:%M"),
                    "closed_at_utc": pd.to_datetime(bts, unit="s", utc=True).strftime("%Y-%m-%d %H:%M"),
                    "month": dt_open.strftime("%Y-%m"),
                    "week": dt_open.strftime("%Y-W%W"),
                    "entry": round(entry, 2),
                    "exit": round(float(exit_px), 2),
                    "gross_pnl": round(gross, 2),
                    "fees": round(fees, 2),
                    "slippage": round(slp, 2),
                    "funding": round(fd, 2),
                    "net_pnl": round(net, 2),
                    "realized_r": round(net / risk_usdt, 3) if risk_usdt > 0 else 0.0,
                    "reason": reason,
                    "hold_hrs": round((bts - open_pos["opened_at"]) / 3600.0, 1),
                    "mae_r": round(open_pos["mae_px"] / r_d, 3) if r_d > 0 else 0.0,
                    "mfe_r": round(mfe_r, 3),
                    "loss_category": lcat,
                    **m,
                })
                open_pos = None

        mtm = eq
        if open_pos is not None:
            d = 1 if open_pos["side"] == "LONG" else -1
            q, ent = open_pos["qty"], open_pos["entry"]
            mtm = eq + (float(h1_close[i]) - ent) * q * d - open_pos["ef"] - open_pos["es"]
            mtm -= accounting.calc_fee(h1_close[i], q, fee) + accounting.calc_slippage(h1_close[i], q, slip)
            mtm -= accounting.calc_funding(ent, q, open_pos["opened_at"], bts, fund, "futures")

        if blocked_day != uday and day_start_eq > 0 and (mtm - day_start_eq) <= -day_start_eq * 0.05:
            blocked_day = uday
            if open_pos is not None:
                closed_bar = True
                open_pos = None
                mtm = eq

        if not closed_bar and open_pos is None and blocked_day != uday and eq > 0:
            sig, a, _ = sigs[i]
            if sig in sides and a and a == a and a > 0:
                m = meta[i]
                ok_s44, _ = s44.rule_eligible("D_Adaptive_Combined", sig, m)
                if ok_s44 and (sig == "SHORT" or long_fn(m)):
                    entry = float(h1_close[i])
                    stop, _, r_dist = strategy.swing_stop_and_tp(h1.iloc[max(0, i - 60) : i + 1], sig, entry, a, rr=rr)
                    if r_dist > 0:
                        tp = entry + rr * r_dist if sig == "LONG" else entry - rr * r_dist
                        ch_rate = (fee + slip) / 100.0
                        loss_u = r_dist + (entry + max(0.0, stop)) * ch_rate
                        qty = min((eq * 0.005) / loss_u, eq * 3.0 / entry) if loss_u > 0 else 0.0
                        if qty > 0:
                            open_pos = {
                                "opened_at": bts, "side": sig, "entry": entry, "stop": stop, "tp": tp,
                                "r_dist": r_dist, "qty": qty, "risk_usdt": eq * 0.005, "mae_px": 0.0, "mfe_px": 0.0,
                                "ef": accounting.calc_fee(entry, qty, fee),
                                "es": accounting.calc_slippage(entry, qty, slip),
                                "meta": m,
                            }

        pk = max(pk, mtm)
        max_dd = max(max_dd, (pk - mtm) / pk * 100.0 if pk > 0 else 0.0)
        eq_curve.append({"ts": bts, "equity": mtm, "dd_pct": (pk - mtm) / pk * 100.0 if pk > 0 else 0.0})

    return {"tdf": pd.DataFrame(trades), "eq_df": pd.DataFrame(eq_curve), "max_dd_pct": round(max_dd, 2)}


def summarize_exp(name: str, res: dict) -> dict:
    df = res["tdf"]
    ldf = df[df["side"] == "LONG"] if len(df) else df
    sdf = df[df["side"] == "SHORT"] if len(df) else df

    def _pf(s):
        w, l = float(s[s > 0].sum()), abs(float(s[s < 0].sum()))
        return round(w / l, 3) if l > 0 else (99.0 if w > 0 else 0.0)

    ex_l = ldf[ldf["loss_category"] == "exhausted_trend_adx_ge25"] if len(ldf) else ldf
    return {
        "experiment": name,
        "long_trades": len(ldf),
        "long_wins": int((ldf["net_pnl"] > 0).sum()) if len(ldf) else 0,
        "long_losses": int((ldf["net_pnl"] <= 0).sum()) if len(ldf) else 0,
        "long_wr_pct": round(float((ldf["net_pnl"] > 0).mean() * 100.0), 2) if len(ldf) else 0.0,
        "long_gross_pnl": round(float(ldf["gross_pnl"].sum()), 2) if len(ldf) else 0.0,
        "long_net_pnl": round(float(ldf["net_pnl"].sum()), 2) if len(ldf) else 0.0,
        "long_pf": _pf(ldf["net_pnl"]) if len(ldf) else 0.0,
        "long_avg_r": round(float(ldf["realized_r"].mean()), 3) if len(ldf) else 0.0,
        "exhausted_cnt": len(ex_l),
        "exhausted_abs_loss": round(abs(float(ex_l["net_pnl"].sum())), 2) if len(ex_l) else 0.0,
        "short_trades": len(sdf),
        "short_net_pnl": round(float(sdf["net_pnl"].sum()), 2) if len(sdf) else 0.0,
        "overall_trades": len(df),
        "overall_net_pnl": round(float(df["net_pnl"].sum()), 2) if len(df) else 0.0,
        "overall_pf": _pf(df["net_pnl"]) if len(df) else 0.0,
        "max_dd_pct": res["max_dd_pct"],
    }


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    # 1. Forensic extraction of the 13 exhausted_trend_adx_ge25 trades from S4.4 (1:3 No-BE)
    prev_df = pd.read_csv(PREV_S41)
    ex13 = prev_df[prev_df["loss_category"] == "exhausted_trend_adx_ge25"].copy()
    ex13["adx_dir"] = np.where(ex13["adx_slope_3b"] > 0.5, "rising", np.where(ex13["adx_slope_3b"] < -0.5, "falling", "flat"))
    ex13.to_csv(os.path.join(OUT_DIR, "stage41_exhausted_13_forensics.csv"), index=False)

    h1 = s44.load_btc_1h()
    h4 = market_data.resample_1h_to_4h(h1)
    h4["ts_sec"] = h4["time"].astype(float) / 1000.0
    sigs, meta = build_features(h1, h4)

    # First check independent filters B, C (thresholds), D (thresholds), E on 1:2 +1.8R BE
    exps = [
        ("Orig_S4_4_1to3_NoBE", long_filter_a, 3.0, None),
        ("A_Baseline_1to2_BE18", long_filter_a, 2.0, 1.8),
        ("B_ADX_Momentum", long_filter_b, 2.0, 1.8),
        ("C_EMA20_Ext_1_5ATR", lambda m: long_filter_c(m, 1.5), 2.0, 1.8),
        ("D_Pullback_Body045", lambda m: long_filter_d(m, 0.45), 2.0, 1.8),
        ("E_EMA20_Slope_Pos", long_filter_e, 2.0, 1.8),
    ]
    runs, sum_rows, all_tr = {}, [], []
    for ename, lfn, rr, ber in exps:
        r = run_sim(h1, sigs, meta, lfn, ename, rr=rr, be_r=ber)
        runs[ename] = r
        sum_rows.append(summarize_exp(ename, r))
        all_tr.append(r["tdf"])

    # Build F: combine only filters among B..E that improved LONG net_pnl & LONG PF over A
    a_row = [x for x in sum_rows if x["experiment"] == "A_Baseline_1to2_BE18"][0]
    winners_f = []
    for ename, lfn in [("B_ADX_Momentum", long_filter_b), ("C_EMA20_Ext_1_5ATR", lambda m: long_filter_c(m, 1.5)), ("D_Pullback_Body045", lambda m: long_filter_d(m, 0.45)), ("E_EMA20_Slope_Pos", long_filter_e)]:
        row = [x for x in sum_rows if x["experiment"] == ename][0]
        if row["long_net_pnl"] > a_row["long_net_pnl"] and row["long_pf"] > a_row["long_pf"]:
            winners_f.append((ename, lfn))

    def long_filter_f(m: dict) -> bool:
        return all(fn(m) for _, fn in winners_f) if winners_f else True

    rf = run_sim(h1, sigs, meta, long_filter_f, "F_Combined_Best", rr=2.0, be_r=1.8)
    runs["F_Combined_Best"] = rf
    sum_rows.append(summarize_exp("F_Combined_Best", rf))
    all_tr.append(rf["tdf"])

    comp_df = pd.DataFrame(sum_rows)
    comp_df.to_csv(os.path.join(OUT_DIR, "stage41_experiment_comparison.csv"), index=False)
    tdf_all = pd.concat(all_tr, ignore_index=True)
    tdf_all.to_csv(os.path.join(OUT_DIR, "stage41_all_trades.csv"), index=False)

    # IS (2025) vs OOS (2026)
    oos_rows = []
    for ename, lfn, rr, ber in exps + [("F_Combined_Best", long_filter_f, 2.0, 1.8)]:
        for plbl, sd, ed in [("IS_2025", "2025-05-06", "2025-12-31"), ("OOS_2026", "2026-01-01", "2026-12-08")]:
            rp = run_sim(h1, sigs, meta, lfn, ename, rr=rr, be_r=ber, start_date=sd, end_date=ed)
            oos_rows.append({"period": plbl, **summarize_exp(ename, rp)})
    oos_df = pd.DataFrame(oos_rows)
    oos_df.to_csv(os.path.join(OUT_DIR, "stage41_oos_validation.csv"), index=False)

    # Monthly & Weekly for A and F
    mo_df = tdf_all[tdf_all["experiment"].isin(["A_Baseline_1to2_BE18", "F_Combined_Best"])].groupby(["experiment", "month", "side"], as_index=False).agg(
        trades=("net_pnl", "count"), wins=("net_pnl", lambda s: int((s > 0).sum())), net_pnl=("net_pnl", "sum")
    )
    mo_df.to_csv(os.path.join(OUT_DIR, "stage41_monthly.csv"), index=False)
    wk_df = tdf_all[tdf_all["experiment"].isin(["A_Baseline_1to2_BE18", "F_Combined_Best"])].groupby(["experiment", "week"], as_index=False).agg(
        trades=("net_pnl", "count"), net_pnl=("net_pnl", "sum")
    )
    wk_df.to_csv(os.path.join(OUT_DIR, "stage41_weekly.csv"), index=False)

    # Loss categories across experiments (LONG)
    lc_df = tdf_all[(tdf_all["side"] == "LONG") & (tdf_all["net_pnl"] <= 0)].groupby(["experiment", "loss_category"], as_index=False).agg(
        losses=("net_pnl", "count"), net_loss=("net_pnl", "sum")
    )
    lc_df.to_csv(os.path.join(OUT_DIR, "stage41_loss_category_comparison.csv"), index=False)

    # Charts
    fig, axes = plt.subplots(1, 3, figsize=(16, 4.8))
    # 1. ADX Band performance (A vs F)
    for ename, col, offset in [("A_Baseline_1to2_BE18", "#dc2626", -0.18), ("F_Combined_Best", "#16a34a", 0.18)]:
        sub = runs[ename]["tdf"]
        sub = sub[sub["side"] == "LONG"].copy()
        sub["band"] = pd.cut(sub["adx14"], bins=[20, 25, 30, 35, 100], labels=["20-25", "25-30", "30-35", "35+"])
        vals = sub.groupby("band", observed=False)["net_pnl"].sum().reindex(["20-25", "25-30", "30-35", "35+"]).fillna(0)
        axes[0].bar(np.arange(4) + offset, vals.values, width=0.35, label=ename, color=col)
    axes[0].set_xticks(np.arange(4))
    axes[0].set_xticklabels(["20-25", "25-30", "30-35", "35+"])
    axes[0].axhline(0, color="#334155", linewidth=1)
    axes[0].set_title("LONG Net PnL by ADX Band (A vs F)")
    axes[0].set_ylabel("Net PnL (USDT)")
    axes[0].legend(fontsize=8)
    axes[0].grid(axis="y", alpha=0.3)

    # 2. EMA20 Extension vs Trade Outcome (A_Baseline LONG)
    a_long = runs["A_Baseline_1to2_BE18"]["tdf"]
    a_long = a_long[a_long["side"] == "LONG"]
    axes[1].scatter(a_long["ema20_dist_atr"], a_long["net_pnl"], c=["#16a34a" if p > 0 else "#dc2626" for p in a_long["net_pnl"]], alpha=0.8)
    axes[1].axvline(1.5, color="#64748b", linestyle="--", label="1.5 ATR")
    axes[1].axhline(0, color="#334155", linewidth=1)
    axes[1].set_title("EMA20 Extension (ATR) vs Net PnL (Exp A LONG)")
    axes[1].set_xlabel("Entry - EMA20 (in ATR14)")
    axes[1].set_ylabel("Net PnL (USDT)")
    axes[1].legend(fontsize=8)
    axes[1].grid(alpha=0.3)

    # 3. Exhausted trend losses across experiments
    comp_df.set_index("experiment")["exhausted_abs_loss"].plot(kind="barh", ax=axes[2], color="#ef4444")
    axes[2].set_title("Exhausted Trend Losses (ADX>=25) by Experiment")
    axes[2].set_xlabel("Absolute Loss (USDT)")
    axes[2].set_ylabel("")
    axes[2].grid(axis="x", alpha=0.3)
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "stage41_diagnostics.png"), dpi=140)
    plt.close()

    with open(os.path.join(OUT_DIR, "stage41_summary.json"), "w") as f:
        json.dump({"winners_in_F": [w[0] for w in winners_f], "comparison": sum_rows, "oos": oos_rows}, f, indent=2)

    print("=== 13 EXHAUSTED TREND TRADES (S4.4 1:3 No-BE) ===")
    print("ADX dir counts:", ex13["adx_dir"].value_counts().to_dict())
    print("Means:", ex13[["adx14", "adx_slope_3b", "ema20_dist_atr", "pullback_depth_atr", "candle_body_ratio", "vol_ratio_sma20", "hold_hrs", "mae_r", "mfe_r", "net_pnl"]].mean().round(3).to_dict())
    print("\n=== EXPERIMENT COMPARISON ===")
    print(comp_df[["experiment", "long_trades", "long_wr_pct", "long_net_pnl", "long_pf", "exhausted_cnt", "exhausted_abs_loss", "short_trades", "short_net_pnl", "overall_net_pnl", "max_dd_pct"]].to_string(index=False))
    print("\n=== FILTERS INCLUDED IN F ===", [w[0] for w in winners_f])
    print("\n=== IS (2025) vs OOS (2026) ===")
    print(oos_df[["period", "experiment", "long_trades", "long_wr_pct", "long_net_pnl", "long_pf", "short_net_pnl", "overall_net_pnl", "max_dd_pct"]].to_string(index=False))


if __name__ == "__main__":
    main()
