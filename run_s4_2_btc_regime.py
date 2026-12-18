"""S4.2 — BTC Futures Market Regime & Entry Quality Investigation (1:3 RR, No Breakeven, Read-Only)."""
import json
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
OUT_DIR = os.path.join(REPO, "backtest_results", "s4_2_btc_regime")
sys.path.insert(0, REPO)

import accounting
import market_data
import strategy

IST = ZoneInfo("Asia/Kolkata")
INIT_CAP = 20000.0
FEE_PCT = 0.059   # ESTIMATED (0.05% + 18% GST)
SLIP_PCT = 0.05   # ESTIMATED
FUND_PCT = 0.01   # ESTIMATED
START_DATE = "2025-05-06"
END_DATE = "2026-12-08"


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


def h4_regime(p4: float, e50: float, e200: float) -> str:
    if p4 > e50 and p4 > e200 and e50 > e200:
        return "Bullish"
    if p4 < e50 and p4 < e200 and e50 < e200:
        return "Bearish"
    return "Sideways"


def precompute_signals_and_context(h1: pd.DataFrame, h4: pd.DataFrame) -> tuple[list, dict]:
    e50_4 = strategy.ema(h4["close"], 50).to_numpy()
    e200_4 = strategy.ema(h4["close"], 200).to_numpy()
    c4 = h4["close"].to_numpy()
    h4_ts = h4["ts_sec"].to_numpy()

    e20 = strategy.ema(h1["close"], 20).to_numpy()
    e50 = strategy.ema(h1["close"], 50).to_numpy()
    a14 = strategy.atr(h1, 14).to_numpy()
    adx14 = strategy.adx(h1, 14).to_numpy()

    # Causal rolling volatility: ATR(14)/close*100 vs trailing 720-bar (30-day) terciles
    atr_pct_s = pd.Series(a14 / h1["close"].to_numpy() * 100.0)
    vol_p33 = atr_pct_s.rolling(720, min_periods=120).quantile(0.3333).to_numpy()
    vol_p67 = atr_pct_s.rolling(720, min_periods=120).quantile(0.6667).to_numpy()
    atr_pct = atr_pct_s.to_numpy()

    h1_close = h1["close"].to_numpy()
    h1_high = h1["high"].to_numpy()
    h1_low = h1["low"].to_numpy()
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
        vol_ratio = float(h1_vol[i]) / vol_mean if vol_mean > 0 else 0.0
        vol_ok = float(h1_vol[i]) > 1.2 * vol_mean
        hh = float(h1_high[i - 20 : i].max())
        ll = float(h1_low[i - 20 : i].min())
        lc = float(h1_close[i])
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
            ap = float(atr_pct[i])
            if np.isnan(vol_p33[i]) or np.isnan(vol_p67[i]):
                vreg = "Medium"
            elif ap <= float(vol_p33[i]):
                vreg = "Low"
            elif ap >= float(vol_p67[i]):
                vreg = "High"
            else:
                vreg = "Medium"

            sigs[i] = (sig, a, reason)
            meta[i] = {
                "entry_type": reason,
                "regime": h4_regime(p4, float(e50_4[j4]), float(e200_4[j4])),
                "vol_regime": vreg,
                "atr_pct": round(ap, 3),
                "adx14": round(ax, 2),
                "vol_ratio": round(vol_ratio, 2),
                "entry_ext_atr": round(abs(lc - float(e20[i])) / a, 3) if a > 0 else 0.0,
            }
    return sigs, meta


def run_sim(h1: pd.DataFrame, sigs: list, meta: dict, allowed_sides: tuple[str, ...], cost_mult: float = 1.0, start_date: str = START_DATE, end_date: str = END_DATE) -> dict:
    fee = FEE_PCT * cost_mult
    slip = SLIP_PCT * cost_mult
    fund = FUND_PCT * cost_mult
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
                    exit_px, reason, exited = min(float(h1_open[i]), open_pos["stop"]), "stop", True
                elif float(h1_high[i]) >= open_pos["tp"]:
                    exit_px, reason, exited = open_pos["tp"], "take_profit", True
            else:
                if float(h1_high[i]) >= open_pos["stop"]:
                    exit_px, reason, exited = max(float(h1_open[i]), open_pos["stop"]), "stop", True
                elif float(h1_low[i]) <= open_pos["tp"]:
                    exit_px, reason, exited = open_pos["tp"], "take_profit", True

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
                dt_open = pd.to_datetime(open_pos["opened_at"], unit="s", utc=True)
                mfe_r = open_pos["mfe_px"] / r_d if r_d > 0 else 0.0
                mae_r = open_pos["mae_px"] / r_d if r_d > 0 else 0.0

                fail_tag = "winner_3r"
                if net <= 0:
                    if open_pos["meta"]["entry_type"] == "breakout_volume" and mfe_r < 1.0:
                        fail_tag = "false_breakout"
                    elif open_pos["meta"]["entry_type"] == "ema20_pullback" and mfe_r < 1.0:
                        fail_tag = "failed_pullback"
                    else:
                        fail_tag = "reversal_after_1r_plus"

                trades.append({
                    "trade_id": f"T{len(trades)+1:02d}",
                    "side": open_pos["side"],
                    "opened_at_utc": dt_open.strftime("%Y-%m-%d %H:%M"),
                    "closed_at_utc": pd.to_datetime(bts, unit="s", utc=True).strftime("%Y-%m-%d %H:%M"),
                    "month": dt_open.strftime("%Y-%m"),
                    "year": int(dt_open.year),
                    "entry": round(entry, 2),
                    "exit": round(float(exit_px), 2),
                    "sl": round(open_pos["stop"], 2),
                    "tp": round(open_pos["tp"], 2),
                    "stop_dist_pct": round(r_d / entry * 100.0, 3),
                    "qty": qty,
                    "notional": round(entry * qty, 2),
                    "risk_usdt": round(risk_usdt, 2),
                    "gross_pnl": round(gross, 2),
                    "fees": round(fees, 2),
                    "slippage": round(slp, 2),
                    "funding": round(fd, 2),
                    "total_costs": round(fees + slp + fd, 2),
                    "net_pnl": round(net, 2),
                    "realized_r_net": round(net / risk_usdt, 3) if risk_usdt > 0 else 0.0,
                    "reason": reason,
                    "hold_hrs": round((bts - open_pos["opened_at"]) / 3600.0, 1),
                    "mae_r": round(mae_r, 3),
                    "mfe_r": round(mfe_r, 3),
                    "reached_1r": bool(mfe_r >= 1.0),
                    "reached_2r": bool(mfe_r >= 2.0),
                    "outcome_tag": fail_tag,
                    **open_pos["meta"],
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
            if sig in allowed_sides and a and a == a and a > 0:
                entry = float(h1_close[i])
                stop, _, r_dist = strategy.swing_stop_and_tp(h1.iloc[max(0, i - 60) : i + 1], sig, entry, a)
                if r_dist > 0:
                    tp = entry + 3.0 * r_dist if sig == "LONG" else entry - 3.0 * r_dist
                    ch_rate = (fee + slip) / 100.0
                    loss_u = r_dist + (entry + max(0.0, stop)) * ch_rate
                    qty = min((eq * 0.005) / loss_u, eq * 3.0 / entry) if loss_u > 0 else 0.0
                    if qty > 0:
                        open_pos = {
                            "opened_at": bts, "side": sig, "entry": entry, "stop": stop, "tp": tp,
                            "r_dist": r_dist, "qty": qty, "risk_usdt": eq * 0.005, "mae_px": 0.0, "mfe_px": 0.0,
                            "ef": accounting.calc_fee(entry, qty, fee),
                            "es": accounting.calc_slippage(entry, qty, slip),
                            "meta": meta[i],
                        }

        pk = max(pk, mtm)
        max_dd = max(max_dd, (pk - mtm) / pk * 100.0 if pk > 0 else 0.0)
        eq_curve.append({"ts": bts, "equity": mtm, "dd_pct": (pk - mtm) / pk * 100.0 if pk > 0 else 0.0})

    return {"tdf": pd.DataFrame(trades), "eq_df": pd.DataFrame(eq_curve), "max_dd_pct": round(max_dd, 2)}


def stats(df: pd.DataFrame, max_dd: float | None = None) -> dict:
    if len(df) == 0:
        return {"trades": 0, "wins": 0, "losses": 0, "win_rate_pct": 0.0, "gross_pnl": 0.0, "fees": 0.0, "slippage": 0.0, "funding": 0.0, "net_pnl": 0.0, "pf": 0.0, "expectancy": 0.0, "avg_r": 0.0, "max_dd_pct": 0.0}
    w = df[df["net_pnl"] > 0]
    l = df[df["net_pnl"] <= 0]
    ws, ls = float(w["net_pnl"].sum()), abs(float(l["net_pnl"].sum()))
    if max_dd is None:
        eq, pk, mdd = INIT_CAP, INIT_CAP, 0.0
        for p in df["net_pnl"]:
            eq += float(p)
            pk = max(pk, eq)
            mdd = max(mdd, (pk - eq) / pk * 100.0 if pk > 0 else 0.0)
        max_dd = round(mdd, 2)
    return {
        "trades": len(df),
        "wins": len(w),
        "losses": len(l),
        "win_rate_pct": round(len(w) / len(df) * 100.0, 2),
        "gross_pnl": round(float(df["gross_pnl"].sum()), 2),
        "fees": round(float(df["fees"].sum()), 2),
        "slippage": round(float(df["slippage"].sum()), 2),
        "funding": round(float(df["funding"].sum()), 2),
        "net_pnl": round(float(df["net_pnl"].sum()), 2),
        "pf": round(ws / ls, 3) if ls > 0 else (99.0 if ws > 0 else 0.0),
        "expectancy": round(float(df["net_pnl"].mean()), 2),
        "avg_r": round(float(df["realized_r_net"].mean()), 3),
        "max_dd_pct": max_dd,
        "avg_hold_hrs": round(float(df["hold_hrs"].mean()), 1),
        "avg_sl_pct": round(float(df["stop_dist_pct"].mean()), 3),
        "avg_mae_r": round(float(df["mae_r"].mean()), 3),
        "avg_mfe_r": round(float(df["mfe_r"].mean()), 3),
    }


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    h1 = load_btc_1h()
    h4 = market_data.resample_1h_to_4h(h1)
    h4["ts_sec"] = h4["time"].astype(float) / 1000.0
    sigs, meta = precompute_signals_and_context(h1, h4)

    # Independent LONG-only, SHORT-only, and Combined runs
    long_only = run_sim(h1, sigs, meta, ("LONG",), 1.0)
    short_only = run_sim(h1, sigs, meta, ("SHORT",), 1.0)
    comb = run_sim(h1, sigs, meta, ("LONG", "SHORT"), 1.0)

    ldf, sdf, cdf = long_only["tdf"], short_only["tdf"], comb["tdf"]
    ldf["run_mode"] = "Standalone_LONG"
    sdf["run_mode"] = "Standalone_SHORT"
    cdf["run_mode"] = "Combined"
    forensic = pd.concat([ldf, sdf, cdf], ignore_index=True)
    forensic.to_csv(os.path.join(OUT_DIR, "s4_2_trade_forensics.csv"), index=False)

    # Regime x Direction (Independent standalone runs)
    reg_rows = []
    for mode, df in [("Standalone_LONG", ldf), ("Standalone_SHORT", sdf), ("Combined", cdf)]:
        for reg, g in df.groupby("regime"):
            reg_rows.append({"run_mode": mode, "regime": reg, **stats(g)})
    reg_df = pd.DataFrame(reg_rows)
    reg_df.to_csv(os.path.join(OUT_DIR, "s4_2_regime_comparison.csv"), index=False)

    # Volatility x Direction (Independent standalone runs)
    vol_rows = []
    for mode, df in [("Standalone_LONG", ldf), ("Standalone_SHORT", sdf), ("Combined", cdf)]:
        for vreg, g in df.groupby("vol_regime"):
            vol_rows.append({"run_mode": mode, "vol_regime": vreg, **stats(g)})
    vol_df = pd.DataFrame(vol_rows)
    vol_df.to_csv(os.path.join(OUT_DIR, "s4_2_volatility_comparison.csv"), index=False)

    # Entry type & failure tag
    et_rows = []
    for mode, df in [("Standalone_LONG", ldf), ("Standalone_SHORT", sdf), ("Combined", cdf)]:
        for et, g in df.groupby("entry_type"):
            et_rows.append({"run_mode": mode, "entry_type": et, **stats(g)})
    et_df = pd.DataFrame(et_rows)
    et_df.to_csv(os.path.join(OUT_DIR, "s4_2_entry_type_comparison.csv"), index=False)

    # Monthly (Combined + Standalone)
    mo_df = (
        forensic.groupby(["run_mode", "month"], as_index=False)
        .agg(trades=("trade_id", "count"), wins=("net_pnl", lambda s: int((s > 0).sum())), gross_pnl=("gross_pnl", "sum"), fees=("fees", "sum"), slippage=("slippage", "sum"), funding=("funding", "sum"), net_pnl=("net_pnl", "sum"))
    )
    mo_df.to_csv(os.path.join(OUT_DIR, "s4_2_monthly.csv"), index=False)

    # 2025 vs 2026 macro regime distribution & buy-and-hold benchmark
    h4_eval = h4[(h4["ts_sec"] >= pd.Timestamp(START_DATE, tz="UTC").timestamp()) & (h4["ts_sec"] <= pd.Timestamp(END_DATE, tz="UTC").timestamp() + 86399.0)].copy()
    e50_s = strategy.ema(h4["close"], 50).loc[h4_eval.index]
    e200_s = strategy.ema(h4["close"], 200).loc[h4_eval.index]
    h4_eval["year"] = pd.to_datetime(h4_eval["ts_sec"], unit="s", utc=True).dt.year
    h4_eval["regime"] = [h4_regime(p, e5, e2) for p, e5, e2 in zip(h4_eval["close"], e50_s, e200_s)]
    macro_reg = h4_eval.groupby(["year", "regime"]).size().unstack(fill_value=0)
    macro_reg_pct = (macro_reg.div(macro_reg.sum(axis=1), axis=0) * 100.0).round(2)

    # Chronological Walk-Forward (3 windows)
    wf_windows = [
        ("WF1 (2025-05-06..2025-10-31)", "2025-05-06", "2025-10-31"),
        ("WF2 (2025-11-01..2026-04-30)", "2025-11-01", "2026-04-30"),
        ("WF3 (2026-05-01..2026-12-08)", "2026-05-01", "2026-12-08"),
    ]
    wf_rows = []
    for wlbl, sd, ed in wf_windows:
        for mname, sides in [("Standalone_LONG", ("LONG",)), ("Standalone_SHORT", ("SHORT",)), ("Combined", ("LONG", "SHORT"))]:
            rw = run_sim(h1, sigs, meta, sides, 1.0, sd, ed)
            wf_rows.append({"window": wlbl, "run_mode": mname, **stats(rw["tdf"], rw["max_dd_pct"])})
    wf_df = pd.DataFrame(wf_rows)
    wf_df.to_csv(os.path.join(OUT_DIR, "s4_2_walkforward.csv"), index=False)

    # Audit S4.1 0x cost (+999.88) vs 1.0x cost (+885.39 gross)
    comb_0x = run_sim(h1, sigs, meta, ("LONG", "SHORT"), 0.0)["tdf"]
    audit_0x = {
        "comb_0x_trades": len(comb_0x),
        "comb_0x_gross_pnl": round(float(comb_0x["gross_pnl"].sum()), 2),
        "comb_0x_avg_qty": round(float(comb_0x["qty"].mean()), 6),
        "comb_1x_trades": len(cdf),
        "comb_1x_gross_pnl": round(float(cdf["gross_pnl"].sum()), 2),
        "comb_1x_avg_qty": round(float(cdf["qty"].mean()), 6),
        "explanation": (
            "At 0x cost, ch_rate=(fee+slip)/100=0 in qty=(0.005*eq)/(r_dist+(entry+stop)*ch_rate), "
            "so no risk budget is reserved for charges; avg qty increases and post-win equity compounds higher, "
            "raising gross PnL from +885.39 USDT (1.0x) to +999.88 USDT (0.0x)."
        ),
    }

    # Charts
    fig, axes = plt.subplots(2, 1, figsize=(11, 7.2), sharex=True)
    for lbl, obj, col in [
        ("Standalone LONG", long_only, "#dc2626"),
        ("Standalone SHORT", short_only, "#16a34a"),
        ("Combined (LONG+SHORT)", comb, "#0f172a"),
    ]:
        eqd = obj["eq_df"]
        dt = pd.to_datetime(eqd["ts"], unit="s", utc=True)
        axes[0].plot(dt, eqd["equity"], label=f"{lbl} (Net {stats(obj['tdf'], obj['max_dd_pct'])['net_pnl']:+.2f}, DD {obj['max_dd_pct']}%)", color=col, linewidth=1.6)
        axes[1].plot(dt, -eqd["dd_pct"], label=lbl, color=col, linewidth=1.3)
    axes[0].axhline(INIT_CAP, color="#64748b", linestyle="--", linewidth=0.9)
    axes[0].set_title("S4.2 BTC Futures (1:3 RR, No-BE): Independent LONG vs SHORT vs Combined")
    axes[0].set_ylabel("Equity (USDT)")
    axes[0].legend()
    axes[0].grid(alpha=0.3)
    axes[1].set_ylabel("Drawdown (%)")
    axes[1].grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "s4_2_equity_and_drawdown.png"), dpi=140)
    plt.close()

    summary = {
        "standalone_long": stats(ldf, long_only["max_dd_pct"]),
        "standalone_short": stats(sdf, short_only["max_dd_pct"]),
        "combined": stats(cdf, comb["max_dd_pct"]),
        "macro_4h_regime_pct": macro_reg_pct.to_dict(orient="index"),
        "audit_s4_1_zero_cost": audit_0x,
    }
    with open(os.path.join(OUT_DIR, "s4_2_summary.json"), "w") as f:
        json.dump(summary, f, indent=2)

    print("=== SUMMARY ===")
    for k in ["standalone_long", "standalone_short", "combined"]:
        print(k, summary[k])
    print("\n=== REGIME x DIRECTION ===")
    print(reg_df.to_string(index=False))
    print("\n=== VOLATILITY x DIRECTION ===")
    print(vol_df.to_string(index=False))
    print("\n=== ENTRY TYPE ===")
    print(et_df.to_string(index=False))
    print("\n=== WALK-FORWARD ===")
    print(wf_df.to_string(index=False))
    print("\n=== 2025 vs 2026 4H REGIME % ===")
    print(macro_reg_pct)
    print("\n=== AUDIT 0x COST ===", audit_0x)


if __name__ == "__main__":
    main()
