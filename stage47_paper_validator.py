"""Stage 47 — Forward Paper Trading Validation (Combined LONG Model B + Original SHORT, PAPER ONLY)."""
import json
import os
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(REPO, "backtest_results", "stage47_forward_paper_validation")
RAW_FWD_CSV = os.path.join(OUT_DIR, "stage47_forward_raw_1h.csv")
STATE_JSON = os.path.join(OUT_DIR, "stage47_paper_state.json")
sys.path.insert(0, REPO)

import accounting
import market_data
import strategy
import run_s4_4_regime_adaptive as s44
import run_stage43_optimization as s43
import run_stage46_model_b_portfolio as s46

PAPER_ONLY = True
INIT_CAP = 20000.0
FORWARD_START_TS = 1796702400.0 + 3600.0  # Strictly after 2026-12-08 04:00 UTC


def load_warmup_plus_forward() -> pd.DataFrame:
    hist = s44.load_btc_1h()[["time", "open", "high", "low", "close", "volume"]]
    if os.path.exists(RAW_FWD_CSV):
        fwd = pd.read_csv(RAW_FWD_CSV)[["time", "open", "high", "low", "close", "volume"]]
        comb = pd.concat([hist, fwd], ignore_index=True)
    else:
        comb = hist
    comb = comb.drop_duplicates(subset=["time"]).sort_values("time").reset_index(drop=True)
    comb["ts_sec"] = comb["time"].astype(float) / 1000.0
    comb["dt"] = pd.to_datetime(comb["ts_sec"], unit="s", utc=True)
    return comb


def run_forward_paper(h1: pd.DataFrame, forward_start_ts: float = FORWARD_START_TS, initial_capital: float = INIT_CAP) -> dict:
    """Strictly causal forward paper-trading simulation (zero live orders, duplicate-safe)."""
    assert PAPER_ONLY is True, "Stage 47 must remain strictly PAPER_ONLY"
    h4 = market_data.resample_1h_to_4h(h1)
    h4["ts_sec"] = h4["time"].astype(float) / 1000.0
    sigs, meta = s43.build_rich_features(h1, h4)

    fee, slip, fund = s44.FEE_PCT, s44.SLIP_PCT, s44.FUND_PCT
    h1_ts = h1["ts_sec"].to_numpy()
    h1_open = h1["open"].to_numpy()
    h1_high = h1["high"].to_numpy()
    h1_low = h1["low"].to_numpy()
    h1_close = h1["close"].to_numpy()

    eq, pk, max_dd = float(initial_capital), float(initial_capital), 0.0
    open_pos, trades, sig_logs, eq_curve = None, [], [], []
    seen_bar_ts = set()
    cur_day, day_start_eq, blocked_day = None, float(initial_capital), None
    daily_breaches = 0

    for i in range(60, len(h1)):
        bts = float(h1_ts[i])
        if bts < forward_start_ts:
            continue
        if bts in seen_bar_ts:
            continue
        seen_bar_ts.add(bts)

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
                total_fee = open_pos["ef"] + xf
                base_fee = total_fee * (0.05 / 0.059)
                gst = total_fee - base_fee
                slp = open_pos["es"] + xs
                net = gross - total_fee - slp - fd
                eq += net
                r_d = open_pos["r_dist"]
                dt_open = pd.to_datetime(open_pos["opened_at"], unit="s", utc=True)
                dt_close = pd.to_datetime(bts, unit="s", utc=True)
                trades.append({
                    "trade_id": f"S47-{len(trades)+1:03d}",
                    "signal_ts_utc": dt_open.strftime("%Y-%m-%d %H:%M"),
                    "closed_ts_utc": dt_close.strftime("%Y-%m-%d %H:%M"),
                    "day": dt_close.strftime("%Y-%m-%d"),
                    "week": dt_close.strftime("%Y-W%W"),
                    "month": dt_close.strftime("%Y-%m"),
                    "side": open_pos["side"],
                    "entry": round(entry, 2),
                    "exit": round(float(exit_px), 2),
                    "sl": round(open_pos["stop"], 2),
                    "tp": round(open_pos["tp"], 2),
                    "qty": qty,
                    "risk_usdt": round(open_pos["risk_usdt"], 2),
                    "gross_pnl": round(gross, 2),
                    "base_fee_est": round(base_fee, 2),
                    "gst_18pct_est": round(gst, 2),
                    "fees_total_est": round(total_fee, 2),
                    "slippage_est": round(slp, 2),
                    "funding_est": round(fd, 2),
                    "net_pnl": round(net, 2),
                    "realized_r": round(net / open_pos["risk_usdt"], 3) if open_pos["risk_usdt"] > 0 else 0.0,
                    "reason": reason,
                    "hold_hrs": round((bts - open_pos["opened_at"]) / 3600.0, 1),
                    "mae_r": round(open_pos["mae_px"] / r_d, 3) if r_d > 0 else 0.0,
                    "mfe_r": round(open_pos["mfe_px"] / r_d, 3) if r_d > 0 else 0.0,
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
            daily_breaches += 1
            blocked_day = uday
            if open_pos is not None:
                closed_bar = True
                qty, entry = open_pos["qty"], open_pos["entry"]
                d = 1 if open_pos["side"] == "LONG" else -1
                exit_px = float(h1_close[i])
                xf, xs = accounting.calc_fee(exit_px, qty, fee), accounting.calc_slippage(exit_px, qty, slip)
                fd = accounting.calc_funding(entry, qty, open_pos["opened_at"], bts, fund, "futures")
                gross = (exit_px - entry) * qty * d
                total_fee = open_pos["ef"] + xf
                base_fee = total_fee * (0.05 / 0.059)
                slp = open_pos["es"] + xs
                net = gross - total_fee - slp - fd
                eq += net
                r_d = open_pos["r_dist"]
                dt_open = pd.to_datetime(open_pos["opened_at"], unit="s", utc=True)
                dt_close = pd.to_datetime(bts, unit="s", utc=True)
                trades.append({
                    "trade_id": f"S47-{len(trades)+1:03d}",
                    "signal_ts_utc": dt_open.strftime("%Y-%m-%d %H:%M"),
                    "closed_ts_utc": dt_close.strftime("%Y-%m-%d %H:%M"),
                    "day": dt_close.strftime("%Y-%m-%d"),
                    "week": dt_close.strftime("%Y-W%W"),
                    "month": dt_close.strftime("%Y-%m"),
                    "side": open_pos["side"],
                    "entry": round(entry, 2),
                    "exit": round(exit_px, 2),
                    "sl": round(open_pos["stop"], 2),
                    "tp": round(open_pos["tp"], 2),
                    "qty": qty,
                    "risk_usdt": round(open_pos["risk_usdt"], 2),
                    "gross_pnl": round(gross, 2),
                    "base_fee_est": round(base_fee, 2),
                    "gst_18pct_est": round(total_fee - base_fee, 2),
                    "fees_total_est": round(total_fee, 2),
                    "slippage_est": round(slp, 2),
                    "funding_est": round(fd, 2),
                    "net_pnl": round(net, 2),
                    "realized_r": round(net / open_pos["risk_usdt"], 3) if open_pos["risk_usdt"] > 0 else 0.0,
                    "reason": "daily_loss_limit",
                    "hold_hrs": round((bts - open_pos["opened_at"]) / 3600.0, 1),
                    "mae_r": round(open_pos["mae_px"] / r_d, 3) if r_d > 0 else 0.0,
                    "mfe_r": round(open_pos["mfe_px"] / r_d, 3) if r_d > 0 else 0.0,
                })
                open_pos = None
                mtm = eq

        sig, a, _ = sigs[i]
        if sig in ("LONG", "SHORT") and a and a == a and a > 0:
            m = meta[i]
            ok_s44, status = s44.rule_eligible("D_Adaptive_Combined", sig, m)
            if ok_s44 and sig == "LONG" and not s46.model_b_long(m):
                ok_s44, status = False, "rejected_long_model_b_filter"
            if ok_s44:
                if closed_bar or open_pos is not None:
                    status = "blocked_open_position_or_same_bar"
                elif blocked_day == uday:
                    status = "blocked_daily_loss_limit"
                elif eq <= 0:
                    status = "blocked_zero_equity"
                else:
                    entry = float(h1_close[i])
                    stop, _, r_dist = strategy.swing_stop_and_tp(h1.iloc[max(0, i - 60) : i + 1], sig, entry, a, rr=3.0)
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
                            }
                            status = "executed"
            sig_logs.append({
                "ts_utc": pd.to_datetime(bts, unit="s", utc=True).strftime("%Y-%m-%d %H:%M"),
                "raw_signal": sig,
                "entry_type": m["entry_type"],
                "regime": m["regime"],
                "adx14": round(m["adx14"], 2),
                "h4_sep_pct": round(m["h4_ema50_200_sep_pct"], 2),
                "status": status,
            })

        pk = max(pk, mtm)
        dd_pct = (pk - mtm) / pk * 100.0 if pk > 0 else 0.0
        max_dd = max(max_dd, dd_pct)
        eq_curve.append({
            "ts": bts,
            "dt_utc": pd.to_datetime(bts, unit="s", utc=True).strftime("%Y-%m-%d %H:%M"),
            "day": pd.to_datetime(bts, unit="s", utc=True).strftime("%Y-%m-%d"),
            "week": pd.to_datetime(bts, unit="s", utc=True).strftime("%Y-W%W"),
            "month": pd.to_datetime(bts, unit="s", utc=True).strftime("%Y-%m"),
            "equity": round(mtm, 2),
            "dd_pct": round(dd_pct, 3),
        })

    return {
        "trades_df": pd.DataFrame(trades),
        "signals_df": pd.DataFrame(sig_logs),
        "eq_df": pd.DataFrame(eq_curve),
        "open_pos": open_pos,
        "final_equity": round(eq, 2),
        "max_dd_pct": round(max_dd, 2),
        "daily_breaches": daily_breaches,
        "last_processed_ts": float(h1_ts[-1]),
    }


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    h1 = load_warmup_plus_forward()
    res = run_forward_paper(h1)

    tdf, sdf, eqdf = res["trades_df"], res["signals_df"], res["eq_df"]
    tdf.to_csv(os.path.join(OUT_DIR, "stage47_trades.csv"), index=False)
    sdf.to_csv(os.path.join(OUT_DIR, "stage47_signals.csv"), index=False)

    daily = eqdf.groupby("day", as_index=False).agg(equity_end=("equity", "last"), max_dd_pct=("dd_pct", "max"))
    weekly = eqdf.groupby("week", as_index=False).agg(equity_end=("equity", "last"), max_dd_pct=("dd_pct", "max"))
    monthly = eqdf.groupby("month", as_index=False).agg(equity_end=("equity", "last"), max_dd_pct=("dd_pct", "max"))
    daily.to_csv(os.path.join(OUT_DIR, "stage47_daily.csv"), index=False)
    weekly.to_csv(os.path.join(OUT_DIR, "stage47_weekly.csv"), index=False)
    monthly.to_csv(os.path.join(OUT_DIR, "stage47_monthly.csv"), index=False)

    cost_row = {
        "cost_status": "ESTIMATED",
        "closed_trades": len(tdf),
        "base_fee_est": round(float(tdf["base_fee_est"].sum()), 2) if len(tdf) else 0.0,
        "gst_18pct_est": round(float(tdf["gst_18pct_est"].sum()), 2) if len(tdf) else 0.0,
        "slippage_est": round(float(tdf["slippage_est"].sum()), 2) if len(tdf) else 0.0,
        "funding_est": round(float(tdf["funding_est"].sum()), 2) if len(tdf) else 0.0,
        "net_pnl": round(float(tdf["net_pnl"].sum()), 2) if len(tdf) else 0.0,
    }
    pd.DataFrame([cost_row]).to_csv(os.path.join(OUT_DIR, "stage47_costs.csv"), index=False)

    # Chart
    fig, axes = plt.subplots(2, 1, figsize=(10.5, 6.2), sharex=True)
    dt = pd.to_datetime(eqdf["ts"], unit="s", utc=True)
    axes[0].plot(dt, eqdf["equity"], color="#0f172a", linewidth=1.7, label=f"Forward Paper MTM (Final Eq {eqdf['equity'].iloc[-1]:.2f})")
    axes[0].axhline(INIT_CAP, color="#64748b", linestyle="--", linewidth=0.9)
    axes[0].set_title("Stage 47: Forward Paper Trading Validation (Model B LONG + Original SHORT)")
    axes[0].set_ylabel("Equity (USDT)")
    axes[0].legend()
    axes[0].grid(alpha=0.3)
    axes[1].plot(dt, -eqdf["dd_pct"], color="#dc2626", linewidth=1.3)
    axes[1].set_ylabel("Drawdown (%)")
    axes[1].grid(alpha=0.3)
    plt.tight_layout()
    plt.savefig(os.path.join(OUT_DIR, "stage47_equity_and_drawdown.png"), dpi=140)
    plt.close()

    days_elapsed = round((eqdf["ts"].iloc[-1] - eqdf["ts"].iloc[0]) / 86400.0, 2) if len(eqdf) else 0.0
    summary = {
        "paper_only": PAPER_ONLY,
        "forward_start_utc": eqdf["dt_utc"].iloc[0] if len(eqdf) else None,
        "forward_end_utc": eqdf["dt_utc"].iloc[-1] if len(eqdf) else None,
        "calendar_days_observed": days_elapsed,
        "target_days": 60,
        "closed_trades": len(tdf),
        "target_trades": 30,
        "mtm_final_equity": float(eqdf["equity"].iloc[-1]) if len(eqdf) else INIT_CAP,
        "max_dd_pct": res["max_dd_pct"],
        "open_position": res["open_pos"],
        "signal_counts": sdf["status"].value_counts().to_dict() if len(sdf) else {},
        "classification": "B. Needs more observation",
        "costs": cost_row,
    }
    with open(os.path.join(OUT_DIR, "stage47_summary.json"), "w") as f:
        json.dump(summary, f, indent=2)
    with open(STATE_JSON, "w") as f:
        json.dump({"last_processed_ts": res["last_processed_ts"], "paper_only": PAPER_ONLY, "closed_trades": len(tdf)}, f, indent=2)

    print("=== STAGE 47 FORWARD PAPER SUMMARY ===")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
