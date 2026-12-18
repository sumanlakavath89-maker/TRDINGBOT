"""S4.1 — BTC Futures Directional Performance Investigation (1:3 RR, No Breakeven, Read-Only)."""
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
OUT_DIR = os.path.join(REPO, "backtest_results", "s4_1_btc_directional")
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
        return "BULL_TREND"
    if p4 < e50 and p4 < e200 and e50 < e200:
        return "BEAR_TREND"
    return "CHOP_TRANSITION"


def ist_session(dt_ist: pd.Timestamp) -> str:
    h = dt_ist.hour + dt_ist.minute / 60.0
    if 5.5 <= h < 13.5:
        return "Asia (05:30-13:30 IST)"
    if 13.5 <= h < 18.5:
        return "London (13:30-18:30 IST)"
    if h >= 18.5 or h < 2.5:
        return "NY (18:30-02:30 IST)"
    return "Off-Hours (02:30-05:30 IST)"


def precompute_signals(h1: pd.DataFrame, h4: pd.DataFrame) -> tuple[list, dict]:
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

        sig = "NO_TRADE"
        reason = ""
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
            sigs[i] = (sig, a, reason)
            meta[i] = {
                "entry_type": reason,
                "regime": h4_regime(p4, float(e50_4[j4]), float(e200_4[j4])),
                "adx14": round(ax, 2),
                "atr14": round(a, 2),
                "vol_ratio": round(vol_ratio, 2),
                "entry_ext_atr": round(abs(lc - float(e20[i])) / a, 3) if a > 0 else 0.0,
            }
    return sigs, meta


def run_sim(h1: pd.DataFrame, sigs: list, meta: dict, allowed_sides: tuple[str, ...], cost_mult: float = 1.0) -> dict:
    fee = FEE_PCT * cost_mult
    slip = SLIP_PCT * cost_mult
    fund = FUND_PCT * cost_mult
    start_ts = pd.Timestamp(START_DATE, tz="UTC").timestamp()
    end_ts = pd.Timestamp(END_DATE, tz="UTC").timestamp() + 86399.0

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
                dt_open_utc = pd.to_datetime(open_pos["opened_at"], unit="s", utc=True)
                dt_open_ist = dt_open_utc.tz_convert(IST)
                trades.append({
                    "trade_id": f"BTC-{len(trades)+1:02d}",
                    "side": open_pos["side"],
                    "opened_at_utc": dt_open_utc.strftime("%Y-%m-%d %H:%M"),
                    "closed_at_utc": pd.to_datetime(bts, unit="s", utc=True).strftime("%Y-%m-%d %H:%M"),
                    "opened_at_ist": dt_open_ist.strftime("%Y-%m-%d %H:%M"),
                    "month": dt_open_utc.strftime("%Y-%m"),
                    "weekday": dt_open_ist.strftime("%A"),
                    "session_ist": ist_session(dt_open_ist),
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
                    "realized_r_gross": round(gross / risk_usdt, 3) if risk_usdt > 0 else 0.0,
                    "reason": reason,
                    "hold_hrs": round((bts - open_pos["opened_at"]) / 3600.0, 1),
                    "mae_r": round(open_pos["mae_px"] / r_d, 3) if r_d > 0 else 0.0,
                    "mfe_r": round(open_pos["mfe_px"] / r_d, 3) if r_d > 0 else 0.0,
                    "period": "IS (2025)" if dt_open_utc.year == 2025 else "OOS (2026)",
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


def summarize_trades(df: pd.DataFrame, max_dd_pct: float | None = None) -> dict:
    if len(df) == 0:
        return {"trades": 0, "wins": 0, "losses": 0, "win_rate_pct": 0.0, "gross_pnl": 0.0, "net_pnl": 0.0, "pf": 0.0, "avg_r": 0.0, "expectancy_usdt": 0.0, "max_dd_pct": 0.0}
    w = df[df["net_pnl"] > 0]
    l = df[df["net_pnl"] <= 0]
    ws, ls = float(w["net_pnl"].sum()), abs(float(l["net_pnl"].sum()))
    if max_dd_pct is None:
        eq, pk, mdd = INIT_CAP, INIT_CAP, 0.0
        for p in df["net_pnl"]:
            eq += float(p)
            pk = max(pk, eq)
            mdd = max(mdd, (pk - eq) / pk * 100.0 if pk > 0 else 0.0)
        max_dd_pct = round(mdd, 2)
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
        "avg_r_net": round(float(df["realized_r_net"].mean()), 3),
        "expectancy_usdt": round(float(df["net_pnl"].mean()), 2),
        "avg_hold_hrs": round(float(df["hold_hrs"].mean()), 1),
        "avg_stop_dist_pct": round(float(df["stop_dist_pct"].mean()), 3),
        "max_dd_pct": max_dd_pct,
    }


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    h1 = load_btc_1h()
    h4 = market_data.resample_1h_to_4h(h1)
    h4["ts_sec"] = h4["time"].astype(float) / 1000.0
    sigs, meta = precompute_signals(h1, h4)

    comb = run_sim(h1, sigs, meta, ("LONG", "SHORT"), cost_mult=1.0)
    long_only = run_sim(h1, sigs, meta, ("LONG",), cost_mult=1.0)
    short_only = run_sim(h1, sigs, meta, ("SHORT",), cost_mult=1.0)

    tdf = comb["tdf"]
    tdf.to_csv(os.path.join(OUT_DIR, "s4_1_btc_forensic_trades.csv"), index=False)

    # Monthly table separated by LONG/SHORT
    mo = (
        tdf.groupby(["month", "side"], as_index=False)
        .agg(trades=("trade_id", "count"), wins=("net_pnl", lambda s: int((s > 0).sum())), gross_pnl=("gross_pnl", "sum"), total_costs=("total_costs", "sum"), net_pnl=("net_pnl", "sum"))
    )
    mo.to_csv(os.path.join(OUT_DIR, "s4_1_monthly_directional.csv"), index=False)

    # Weekday, Session, Regime, Entry Type, OOS splits
    breakdowns = {}
    for col in ["weekday", "session_ist", "regime", "entry_type", "period"]:
        bdf = (
            tdf.groupby([col, "side"], as_index=False)
            .agg(
                trades=("trade_id", "count"),
                wins=("net_pnl", lambda s: int((s > 0).sum())),
                gross_pnl=("gross_pnl", "sum"),
                funding=("funding", "sum"),
                total_costs=("total_costs", "sum"),
                net_pnl=("net_pnl", "sum"),
                avg_hold_hrs=("hold_hrs", "mean"),
                avg_stop_dist_pct=("stop_dist_pct", "mean"),
                avg_mfe_r=("mfe_r", "mean"),
            )
        )
        bdf["win_rate_pct"] = (bdf["wins"] / bdf["trades"] * 100.0).round(2)
        breakdowns[col] = bdf
        bdf.to_csv(os.path.join(OUT_DIR, f"s4_1_by_{col}.csv"), index=False)

    # Cost sensitivity (combined + standalone)
    cost_rows = []
    for mult in [0.0, 0.5, 1.0, 1.5, 2.0, 2.5]:
        rc = run_sim(h1, sigs, meta, ("LONG", "SHORT"), cost_mult=mult)
        df_c = rc["tdf"]
        cost_rows.append({
            "cost_mult": mult,
            "cost_status": "GROSS (0x)" if mult == 0.0 else "ESTIMATED",
            "combined_net": round(float(df_c["net_pnl"].sum()), 2),
            "long_net": round(float(df_c[df_c["side"] == "LONG"]["net_pnl"].sum()), 2),
            "short_net": round(float(df_c[df_c["side"] == "SHORT"]["net_pnl"].sum()), 2),
        })
    cost_df = pd.DataFrame(cost_rows)
    cost_df.to_csv(os.path.join(OUT_DIR, "s4_1_cost_sensitivity.csv"), index=False)

    # Equity & Drawdown charts (Standalone LONG vs SHORT vs Combined)
    fig, axes = plt.subplots(2, 1, figsize=(11, 7.5), sharex=True)
    for lbl, obj, col in [
        ("Combined (LONG + SHORT)", comb, "#0f172a"),
        ("LONG Only (Standalone)", long_only, "#dc2626"),
        ("SHORT Only (Standalone)", short_only, "#16a34a"),
    ]:
        eqd = obj["eq_df"]
        dt = pd.to_datetime(eqd["ts"], unit="s", utc=True)
        axes[0].plot(dt, eqd["equity"], label=f"{lbl} (DD {obj['max_dd_pct']}%)", color=col, linewidth=1.6)
        axes[1].plot(dt, -eqd["dd_pct"], label=lbl, color=col, linewidth=1.3)
    axes[0].axhline(INIT_CAP, color="#64748b", linestyle="--", linewidth=0.9)
    axes[0].set_title("S4.1 BTC Futures (1:3 RR, No-BE): Equity Curves & Drawdown (LONG vs SHORT)")
    axes[0].set_ylabel("Equity (USDT)")
    axes[0].legend()
    axes[0].grid(alpha=0.3)
    axes[1].set_ylabel("Drawdown (%)")
    axes[1].grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "s4_1_equity_and_drawdown.png"), dpi=140)
    plt.close()

    summary = {
        "combined_long": summarize_trades(tdf[tdf["side"] == "LONG"]),
        "combined_short": summarize_trades(tdf[tdf["side"] == "SHORT"]),
        "combined_all": summarize_trades(tdf, comb["max_dd_pct"]),
        "standalone_long": summarize_trades(long_only["tdf"], long_only["max_dd_pct"]),
        "standalone_short": summarize_trades(short_only["tdf"], short_only["max_dd_pct"]),
    }
    with open(os.path.join(OUT_DIR, "s4_1_summary.json"), "w") as f:
        json.dump(summary, f, indent=2)

    print("=== S4.1 DIRECTIONAL SUMMARY ===")
    for k, v in summary.items():
        print(k, v)
    print("\n=== BY PERIOD (IS 2025 vs OOS 2026) ===")
    print(breakdowns["period"].round(2).to_string(index=False))
    print("\n=== BY REGIME ===")
    print(breakdowns["regime"].round(2).to_string(index=False))
    print("\n=== BY ENTRY TYPE ===")
    print(breakdowns["entry_type"].round(2).to_string(index=False))
    print("\n=== BY SESSION (IST) ===")
    print(breakdowns["session_ist"].round(2).to_string(index=False))
    print("\n=== COST SENSITIVITY ===")
    print(cost_df.to_string(index=False))


if __name__ == "__main__":
    main()
