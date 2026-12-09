"""CoinDCX Automated Trend-Following Bot — Institutional Paper-Trading Dashboard."""
import datetime
import time
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import db
import risk
import market_data
import accounting
import backtester
import ui_components as ui

db.init()
st.set_page_config(
    page_title="CoinDCX Paper Trading Terminal",
    layout="wide",
    initial_sidebar_state="expanded",
)
ui.inject_css()

NAV_SECTIONS = [
    "Overview",
    "Live Market",
    "Trading Signals",
    "Open Positions",
    "Trade History",
    "Performance Analytics",
    "Risk Management",
    "Spot Account",
    "Futures Account",
    "Backtesting",
    "System Logs",
    "Settings",
]


@st.cache_data(ttl=25, show_spinner=False)
def _cached_prices(pairs_tuple):
    return market_data.get_prices_for_pairs(list(pairs_tuple))


@st.cache_data(ttl=25, show_spinner=False)
def _cached_candles(pair, interval, limit=300):
    df = market_data.candles(pair, interval, limit=limit)
    return market_data.add_indicators(df)


def _load_context():
    s = db.get_settings()
    trades = db.get_trades()
    state = db.get_state()

    open_pairs = sorted({t["market"] for t in trades if t["status"] == "OPEN"})
    fetch_pairs = tuple(dict.fromkeys([s["pair"], "B-BTC_USDT", "B-ETH_USDT"] + open_pairs))
    prices, price_errors = _cached_prices(fetch_pairs)

    analytics = accounting.compute_analytics(s, trades, prices)
    stale = False
    if s["pair"] not in prices:
        stale = True
    risk_summary = risk.portfolio_risk_summary(s, trades, current_prices=prices, market_stale=stale)
    return s, trades, state, prices, price_errors, analytics, risk_summary


def render_topbar(s, state, price_errors):
    bot_badge = (
        '<span class="badge-green">BOT: RUNNING (PAPER)</span>'
        if s["running"]
        else '<span class="badge-grey">BOT: STOPPED</span>'
    )
    mkt_ok = state.get("last_candle_fetch_ok", "0") == "1" and not price_errors.get(s["pair"])
    mkt_badge = (
        '<span class="badge-green">MARKET DATA: CONNECTED</span>'
        if mkt_ok
        else '<span class="badge-red">MARKET DATA: ERROR / STALE</span>'
    )
    st.markdown(
        f"""
        <div class="terminal-topbar">
            <div>
                <span class="badge-paper">PAPER TRADING ONLY</span>
                &nbsp;&nbsp;<strong style="color:#F8FAFC;font-size:1.05rem;">CoinDCX Trend-Following Terminal</strong>
            </div>
            <div>
                {bot_badge} &nbsp; {mkt_badge} &nbsp;
                <span class="badge-grey">{s['pair']} | {s['market_type'].upper()}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    c1, c2, c3, c4 = st.columns([2, 2, 2, 1])
    with c1:
        confirm_bot = st.checkbox("Confirm Start/Stop action", key="confirm_bot_toggle")
    with c2:
        if not s["running"]:
            if st.button("Start Paper Bot", type="primary", use_container_width=True, disabled=not confirm_bot):
                db.set_setting("running", 1)
                db.log_event("INFO", "dashboard", "Paper bot started by user.")
                st.rerun()
        else:
            if st.button("Stop Paper Bot & Flatten", use_container_width=True, disabled=not confirm_bot):
                db.set_setting("running", 0)
                db.log_event("WARNING", "dashboard", "Paper bot stopped by user.")
                st.rerun()
    with c3:
        st.caption(f"Last Candle Update: {ui.fmt_ts(state.get('last_candle_fetch_ts'))}")
    with c4:
        if st.button("Refresh", use_container_width=True):
            st.cache_data.clear()
            st.rerun()


def render_overview(s, trades, analytics, risk_summary):
    st.markdown('<h3 class="section-header">Overview — PAPER TRADING</h3>', unsafe_allow_html=True)

    r1 = st.columns(5)
    r1[0].metric("Total Paper Capital", ui.fmt_usd(analytics["total_capital"]))
    r1[1].metric("Current Account Equity", ui.fmt_usd(analytics["equity"]))
    r1[2].metric("Available Balance", ui.fmt_usd(analytics["available_balance"]))
    r1[3].metric("Realized P&L", ui.fmt_usd(analytics["realized_pnl"], signed=True))
    r1[4].metric("Unrealized P&L", ui.fmt_usd(analytics["unrealized_pnl"], signed=True))

    r2 = st.columns(5)
    r2[0].metric("Today's P&L", ui.fmt_usd(analytics["today_pnl"], signed=True))
    r2[1].metric("Total Trades", str(analytics["total_trades"]))
    r2[2].metric("Winning Trades", str(analytics["winning_trades"]))
    r2[3].metric("Losing Trades", str(analytics["losing_trades"]))
    r2[4].metric("Win Rate", ui.fmt_pct(analytics["win_rate"]))

    r3 = st.columns(4)
    pf = analytics["profit_factor"]
    r3[0].metric("Profit Factor", "Unavailable" if pf is None else ("∞" if pf == float("inf") else f"{pf:.2f}"))
    dd_str = (
        f"{ui.fmt_usd(analytics['max_drawdown'])} ({ui.fmt_pct(analytics['max_drawdown_pct'])})"
        if analytics["max_drawdown"] is not None
        else "Unavailable"
    )
    r3[1].metric("Maximum Drawdown", dd_str)
    r3[2].metric("Current Open Positions", str(analytics["open_positions_count"]))
    r3[3].metric("Current Risk Exposure", ui.fmt_usd(analytics["current_risk_exposure"]))

    closed = [t for t in trades if t["status"] == "CLOSED"]
    closed_df = pd.DataFrame(closed)

    if closed_df.empty:
        st.info("No closed paper trades in database yet. Charts will populate from actual closed trades.")
        return

    c1, c2 = st.columns(2)
    with c1:
        st.plotly_chart(
            ui.chart_equity_curve(closed_df, analytics["total_capital"]),
            use_container_width=True,
        )
        st.plotly_chart(ui.chart_monthly_pnl(closed_df), use_container_width=True)
        st.plotly_chart(
            ui.chart_pnl_by_group(closed_df, "market", "Trade Performance by Instrument"),
            use_container_width=True,
        )
    with c2:
        st.plotly_chart(ui.chart_daily_pnl(closed_df), use_container_width=True)
        st.plotly_chart(ui.chart_win_loss_dist(closed_df), use_container_width=True)
        st.plotly_chart(
            ui.chart_pnl_by_group(closed_df, "market_type", "Spot vs Futures Performance"),
            use_container_width=True,
        )


def render_live_market(s, prices, price_errors, state):
    st.markdown('<h3 class="section-header">Live Market — Genuine CoinDCX Data</h3>', unsafe_allow_html=True)

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("BTC/USDT (B-BTC_USDT)", ui.fmt_price(prices.get("B-BTC_USDT")))
    m2.metric("ETH/USDT (B-ETH_USDT)", ui.fmt_price(prices.get("B-ETH_USDT")))

    pair_options = list(dict.fromkeys([s["pair"]] + market_data.SUPPORTED_PAIRS))
    sel_pair = m3.selectbox("Selected Trading Pair", pair_options, index=0)
    sel_tf = m4.selectbox("Primary Chart Timeframe", ["1h", "4h", "Both (1H + 4H)"], index=2)

    try:
        h1_df = _cached_candles(sel_pair, "1h", 300)
        h4_df = _cached_candles(sel_pair, "4h", 300)
    except Exception as e:
        st.error(
            f"CoinDCX market data retrieval failed for {sel_pair}: {e}. "
            f"Last successful update: {ui.fmt_ts(state.get('last_candle_fetch_ts'))}"
        )
        return

    stale_1h, age_1h = market_data.is_data_stale(h1_df, "1h")
    latest_completed_1h = h1_df.iloc[-2] if len(h1_df) >= 2 else h1_df.iloc[-1]
    forming_1h = h1_df.iloc[-1]
    h4_closed = h4_df.iloc[:-1] if len(h4_df) > 1 else h4_df
    h1_closed = h1_df.iloc[:-1] if len(h1_df) > 1 else h1_df

    diag = market_data.analyze_signal(h4_closed, h1_closed, s)
    freshness = "STALE" if stale_1h else f"FRESH ({int(age_1h or 0)}s ago)"

    k1, k2, k3, k4, k5, k6 = st.columns(6)
    k1.metric("Last Price (Forming)", ui.fmt_price(forming_1h["close"]))
    k2.metric("EMA 20 (1H Closed)", ui.fmt_price(latest_completed_1h["ema20"]))
    k3.metric("EMA 50 (1H Closed)", ui.fmt_price(latest_completed_1h["ema50"]))
    k4.metric("EMA 200 (1H Closed)", ui.fmt_price(latest_completed_1h["ema200"]))
    k5.metric("ATR 14 (1H Closed)", ui.fmt_price(latest_completed_1h["atr14"]))
    k6.metric("ADX 14 (1H Closed)", f"{latest_completed_1h['adx14']:.2f}" if pd.notna(latest_completed_1h["adx14"]) else "Unavailable")

    i1, i2, i3, i4, i5 = st.columns(5)
    i1.metric("1H Completed Volume", f"{latest_completed_1h['volume']:,.2f}")
    i2.metric("4H Trend Direction", diag["trend_4h"])
    i3.metric("Latest Completed 1H", ui.fmt_ts(latest_completed_1h["time"]))
    i4.metric("Market Connection", "CONNECTED" if not stale_1h else "STALE")
    i5.metric("Data Freshness", freshness)

    st.caption(
        f"Completed candle close: {ui.fmt_ts(latest_completed_1h['time'])} | "
        f"Currently forming candle (gold): {ui.fmt_ts(forming_1h['time'])} | "
        f"Last successful update: {ui.fmt_ts(state.get('last_candle_fetch_ts'))}"
    )

    if sel_tf in ("1h", "Both (1H + 4H)"):
        st.plotly_chart(ui.chart_candlesticks(h1_df.tail(120), sel_pair, "1H"), use_container_width=True)
    if sel_tf in ("4h", "Both (1H + 4H)"):
        st.plotly_chart(ui.chart_candlesticks(h4_df.tail(120), sel_pair, "4H"), use_container_width=True)


def render_signals(s):
    st.markdown('<h3 class="section-header">Trading Signals — Monitoring Only</h3>', unsafe_allow_html=True)
    st.caption("Signals are evaluated on completed 4H/1H candles. Displaying or logging a signal never executes an order.")

    pair_options = list(dict.fromkeys([s["pair"]] + market_data.SUPPORTED_PAIRS))
    c1, c2 = st.columns([2, 1])
    eval_pair = c1.selectbox("Inspect Pair Signal", pair_options, index=0)
    log_now = c2.button("Evaluate & Log Signal Snapshot", use_container_width=True)

    try:
        h1_df = _cached_candles(eval_pair, "1h", 300)
        h4_df = _cached_candles(eval_pair, "4h", 300)
        diag = market_data.analyze_signal(h4_df.iloc[:-1], h1_df.iloc[:-1], s)
        sig = diag["signal"]
        if sig == "SHORT" and s["market_type"] == "spot":
            sig_disp = "NO_TRADE"
            reason_disp = f"{diag['reason']} (Spot is long-only)"
        else:
            sig_disp = sig
            reason_disp = diag["reason"]

        badge_cls = "badge-green" if sig_disp == "LONG" else ("badge-red" if sig_disp == "SHORT" else "badge-grey")
        st.markdown(f"**Current Signal:** <span class='{badge_cls}'>{sig_disp}</span> — {reason_disp}", unsafe_allow_html=True)

        m = st.columns(6)
        m[0].metric("4H Trend", diag["trend_4h"])
        m[1].metric("EMA Alignment", diag["ema_alignment"])
        m[2].metric("ADX", f"{diag['adx_val']:.2f}" if diag["adx_val"] is not None else "Unavailable")
        m[3].metric("ATR", ui.fmt_price(diag["atr_val"]))
        m[4].metric("Entry Ref", ui.fmt_price(diag["entry_ref"]))
        m[5].metric("Stop Ref", ui.fmt_price(diag["stop_ref"]))

        if log_now:
            with db.conn() as c:
                c.execute(
                    """INSERT INTO signals(
                        ts, market, signal, note, market_type, trend_4h, entry_cond,
                        ema_alignment, adx_val, atr_val, entry_ref, stop_ref, status
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        time.time(), eval_pair, sig_disp, reason_disp, s["market_type"],
                        diag["trend_4h"], diag["entry_cond"], diag["ema_alignment"],
                        diag["adx_val"], diag["atr_val"], diag["entry_ref"], diag["stop_ref"],
                        "MANUAL_CHECK",
                    ),
                )
            st.success("Signal snapshot logged to database (no trade executed).")
    except Exception as e:
        st.error(f"Could not evaluate live signal for {eval_pair}: {e}")

    st.subheader("Historical Signals")
    sigs = db.get_signals(limit=300)
    if not sigs:
        st.info("No historical signals recorded yet.")
        return

    df = pd.DataFrame(sigs)
    df["timestamp"] = df["ts"].apply(ui.fmt_ts)
    cols = [
        "timestamp", "market", "market_type", "signal", "trend_4h", "entry_cond",
        "ema_alignment", "adx_val", "atr_val", "entry_ref", "stop_ref", "note", "status",
    ]
    cols = [c for c in cols if c in df.columns]

    def _color_sig(val):
        if val == "LONG":
            return "color: #10B981; font-weight: bold;"
        if val == "SHORT":
            return "color: #EF4444; font-weight: bold;"
        return "color: #94A3B8;"

    styled = df[cols].style.map(_color_sig, subset=["signal"])
    st.dataframe(styled, use_container_width=True, hide_index=True)


def render_open_positions(s, analytics, prices):
    st.markdown('<h3 class="section-header">Open Positions — PAPER TRADING</h3>', unsafe_allow_html=True)
    positions = analytics["open_positions"]
    if not positions:
        st.info("No open paper positions.")
        return

    rows = []
    for p in positions:
        rows.append({
            "Trade ID": p["id"],
            "Account": str(p["market_type"]).upper(),
            "Instrument": p["market"],
            "Direction": p["side"],
            "Entry Price": ui.fmt_price(p["entry"]),
            "Current Price": ui.fmt_price(p["current_price"]),
            "Quantity": ui.fmt_qty(p["qty"]),
            "Position Value": ui.fmt_usd(p["position_value"]),
            "Initial Stop-Loss": ui.fmt_price(p["initial_stop"]),
            "Current Trailing Stop": ui.fmt_price(p["stop"]),
            "Unrealized Gross P&L": ui.fmt_usd(p["unrealized_gross"], signed=True),
            "Est. Exit Fees": ui.fmt_usd(p["est_exit_fee"]),
            "Unrealized Net P&L": ui.fmt_usd(p["unrealized_net"], signed=True),
            "Margin Used": ui.fmt_usd(p["margin_used"]),
            "Leverage": f"{p['leverage']:.1f}x",
            "Funding Accrued": ui.fmt_usd(p["funding_accrued"]),
            "Current Risk": ui.fmt_usd(p["current_risk"]),
        })
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    st.subheader("Position Detail & Manual Paper Close")
    pos_ids = [p["id"] for p in positions]
    sel_id = st.selectbox("Select Position ID", pos_ids)
    sel_pos = next(p for p in positions if p["id"] == sel_id)

    d1, d2, d3, d4 = st.columns(4)
    d1.metric("Opened At", ui.fmt_ts(sel_pos["opened_at"]))
    d2.metric("Entry Fee + Slippage", ui.fmt_usd((sel_pos.get("entry_fee") or 0) + (sel_pos.get("slippage") or 0)))
    d3.metric("Est. Liquidation Price", ui.fmt_price(sel_pos["liquidation_price"]) if sel_pos["liquidation_price"] else "N/A (Spot)")
    d4.metric("Signal Note", str(sel_pos.get("signal_note") or sel_pos.get("reason") or "Unavailable"))

    cur_px = sel_pos["current_price"]
    confirm_close = st.checkbox(f"Confirm manual PAPER close of #{sel_id} ({sel_pos['market']} {sel_pos['side']})")
    if st.button("Close Paper Position Now", type="primary", disabled=not (confirm_close and cur_px is not None)):
        pnl = accounting.close_paper_trade(s, sel_pos, cur_px, "manual close")
        if pnl is None:
            st.warning(f"Paper position #{sel_id} was already closed.")
        else:
            st.success(f"Paper position #{sel_id} closed at {ui.fmt_price(cur_px)}. Net P&L: {ui.fmt_usd(pnl, signed=True)}")
        st.rerun()
    if cur_px is None:
        st.warning("Cannot manually close position because genuine CoinDCX market price is currently unavailable.")


def render_trade_history(trades):
    st.markdown('<h3 class="section-header">Trade History — PAPER TRADING</h3>', unsafe_allow_html=True)
    closed = [t for t in trades if t["status"] == "CLOSED"]
    if not closed:
        st.info("No closed paper trades recorded yet.")
        return

    df = pd.DataFrame(closed)
    df["entry_dt"] = pd.to_datetime(df["opened_at"], unit="s", utc=True)
    df["exit_dt"] = pd.to_datetime(df["closed_at"], unit="s", utc=True)
    df["entry_fee_calc"] = df.get("entry_fee", 0.0).fillna(0.0)
    df["exit_fee_calc"] = df.get("exit_fee", 0.0).fillna(0.0)
    df["slippage_calc"] = df.get("slippage", 0.0).fillna(0.0)
    df["funding_calc"] = df.get("funding", 0.0).fillna(0.0)
    df["gross_pnl"] = df["pnl"] + df["fees"].fillna(0.0) + df["slippage_calc"] + df["funding_calc"]

    f1, f2, f3, f4, f5, f6 = st.columns(6)
    min_d = df["exit_dt"].min().date()
    max_d = df["exit_dt"].max().date()
    date_range = f1.date_input("Date Range", value=(min_d, max_d), min_value=min_d, max_value=max_d)
    inst_filter = f2.multiselect("Instrument", sorted(df["market"].unique()), default=sorted(df["market"].unique()))
    acct_filter = f3.multiselect("Account", sorted(df["market_type"].unique()), default=sorted(df["market_type"].unique()))
    dir_filter = f4.multiselect("Direction", sorted(df["side"].unique()), default=sorted(df["side"].unique()))
    wl_filter = f5.selectbox("Outcome", ["All", "Winning", "Losing"])
    reasons = sorted(df["reason"].fillna("unknown").unique())
    reason_filter = f6.multiselect("Exit Reason", reasons, default=reasons)

    mask = (
        df["market"].isin(inst_filter)
        & df["market_type"].isin(acct_filter)
        & df["side"].isin(dir_filter)
        & df["reason"].fillna("unknown").isin(reason_filter)
    )
    if isinstance(date_range, (list, tuple)) and len(date_range) == 2:
        mask &= (df["exit_dt"].dt.date >= date_range[0]) & (df["exit_dt"].dt.date <= date_range[1])
    if wl_filter == "Winning":
        mask &= df["pnl"] > 0
    elif wl_filter == "Losing":
        mask &= df["pnl"] <= 0

    filtered = df[mask].sort_values("closed_at", ascending=False).copy()
    st.caption(f"Showing {len(filtered)} closed paper trades.")

    export_df = pd.DataFrame({
        "Entry Timestamp": filtered["opened_at"].apply(ui.fmt_ts),
        "Exit Timestamp": filtered["closed_at"].apply(ui.fmt_ts),
        "Instrument": filtered["market"],
        "Account Type": filtered["market_type"].str.upper(),
        "Direction": filtered["side"],
        "Entry Price": filtered["entry"],
        "Exit Price": filtered["exit"],
        "Quantity": filtered["qty"],
        "Gross P&L": filtered["gross_pnl"],
        "Entry Fee": filtered["entry_fee_calc"],
        "Exit Fee": filtered["exit_fee_calc"],
        "Slippage": filtered["slippage_calc"],
        "Funding Costs": filtered["funding_calc"],
        "Net P&L": filtered["pnl"],
        "Exit Reason": filtered["reason"],
        "Strategy Signal": filtered.get("signal_note", pd.Series([""] * len(filtered))),
    })

    p1, p2, p3 = st.columns([1, 1, 2])
    page_size = p1.selectbox("Rows per page", [15, 25, 50, 100], index=1)
    total_pages = max(1, (len(export_df) + page_size - 1) // page_size)
    page = p2.number_input("Page", min_value=1, max_value=total_pages, value=1)
    p3.download_button(
        "Export Filtered CSV",
        data=export_df.to_csv(index=False).encode("utf-8"),
        file_name="coindcx_paper_trade_history.csv",
        mime="text/csv",
        use_container_width=True,
    )

    start_i = (page - 1) * page_size
    st.dataframe(export_df.iloc[start_i : start_i + page_size], use_container_width=True, hide_index=True)


def render_performance_analytics(trades, analytics):
    st.markdown('<h3 class="section-header">Performance Analytics — PAPER TRADING</h3>', unsafe_allow_html=True)

    c1, c2 = st.columns(2)
    c1.metric("Realized Net P&L (Closed Trades)", ui.fmt_usd(analytics["realized_pnl"], signed=True))
    c2.metric("Unrealized Net P&L (Open Positions)", ui.fmt_usd(analytics["unrealized_pnl"], signed=True))

    closed = [t for t in trades if t["status"] == "CLOSED"]
    if not closed:
        st.info("No closed paper trades available yet for historical performance analytics.")
        return

    m1 = st.columns(5)
    m1[0].metric("Win Rate", ui.fmt_pct(analytics["win_rate"]))
    pf = analytics["profit_factor"]
    m1[1].metric("Profit Factor", "Unavailable" if pf is None else ("∞" if pf == float("inf") else f"{pf:.2f}"))
    m1[2].metric("Expectancy / Trade", ui.fmt_usd(analytics["expectancy"], signed=True))
    m1[3].metric("Avg Risk-to-Reward", f"{analytics['avg_rr']:.2f}R" if analytics["avg_rr"] is not None else "Unavailable")
    m1[4].metric("Max Drawdown", f"{ui.fmt_usd(analytics['max_drawdown'])} ({ui.fmt_pct(analytics['max_drawdown_pct'])})")

    m2 = st.columns(6)
    m2[0].metric("Avg Winning Trade", ui.fmt_usd(analytics["avg_win"], signed=True))
    m2[1].metric("Avg Losing Trade", ui.fmt_usd(analytics["avg_loss"], signed=True))
    m2[2].metric("Largest Win", ui.fmt_usd(analytics["largest_win"], signed=True))
    m2[3].metric("Largest Loss", ui.fmt_usd(analytics["largest_loss"], signed=True))
    m2[4].metric("Avg Holding (hrs)", f"{analytics['avg_duration_hrs']:.1f}h" if analytics["avg_duration_hrs"] is not None else "Unavailable")
    m2[5].metric("Max Consec W / L", f"{analytics['max_consec_wins']} / {analytics['max_consec_losses']}")

    df = pd.DataFrame(closed).sort_values("closed_at")
    df["dt"] = pd.to_datetime(df["closed_at"], unit="s", utc=True)
    df["cum_ret_pct"] = (df["pnl"].cumsum() / analytics["total_capital"]) * 100.0

    ch1, ch2 = st.columns(2)
    with ch1:
        st.plotly_chart(ui.chart_equity_curve(df, analytics["total_capital"], "Realized Equity Curve"), use_container_width=True)
        st.plotly_chart(ui.chart_daily_pnl(df, "Daily Realized Returns"), use_container_width=True)
    with ch2:
        fig_cum = go.Figure(go.Scatter(x=df["dt"], y=df["cum_ret_pct"], mode="lines+markers", line=dict(color=ui.COLORS["green"])))
        fig_cum.update_layout(**ui._base_layout("Cumulative Return (%)"))
        st.plotly_chart(fig_cum, use_container_width=True)
        st.plotly_chart(ui.chart_monthly_pnl(df, "Monthly Realized Returns"), use_container_width=True)

    b1, b2 = st.columns(2)
    with b1:
        st.plotly_chart(ui.chart_pnl_by_group(df, "market", "Performance by Instrument"), use_container_width=True)
        st.plotly_chart(ui.chart_pnl_by_group(df, "market_type", "Performance by Account Type"), use_container_width=True)
    with b2:
        st.plotly_chart(ui.chart_pnl_by_group(df, "side", "Performance by Direction"), use_container_width=True)
        st.plotly_chart(ui.chart_pnl_by_group(df, "reason", "Performance by Exit Reason"), use_container_width=True)


def render_risk_management(s, risk_summary):
    st.markdown('<h3 class="section-header">Risk Management — Shared Portfolio Controls</h3>', unsafe_allow_html=True)

    for w in risk_summary["warnings"]:
        st.warning(w)

    r1 = st.columns(4)
    r1[0].metric("Daily Loss Limit", ui.fmt_usd(risk_summary["daily_loss_limit"]))
    r1[1].metric("Realized Daily P&L", ui.fmt_usd(risk_summary["realized_daily_pnl"], signed=True))
    r1[2].metric("Unrealized Daily P&L", ui.fmt_usd(risk_summary["unrealized_daily_pnl"], signed=True))
    r1[3].metric("Total Daily P&L", ui.fmt_usd(risk_summary["total_daily_pnl"], signed=True))

    r2 = st.columns(4)
    r2[0].metric("Remaining Daily Allowance", ui.fmt_usd(risk_summary["remaining_allowance"]))
    r2[1].metric("Risk % per Trade", ui.fmt_pct(risk_summary["risk_pct_per_trade"]))
    r2[2].metric("Current Open Risk", ui.fmt_usd(risk_summary["current_open_risk"]))
    r2[3].metric("Account Exposure", f"{ui.fmt_usd(risk_summary['account_exposure'])} ({ui.fmt_pct(risk_summary['exposure_pct'])})")

    r3 = st.columns(4)
    r3[0].metric("Futures Margin Utilization", ui.fmt_pct(risk_summary["margin_utilization_pct"]))
    r3[1].metric("Futures Available Margin", ui.fmt_usd(risk_summary["available_margin"]))
    r3[2].metric("Maximum Drawdown", ui.fmt_usd(risk_summary["max_drawdown"]))
    r3[3].metric("Current Trading Status", risk_summary["trading_status"])

    st.subheader("Risk Parameters")
    with st.form("risk_controls_form"):
        c1, c2, c3, c4 = st.columns(4)
        risk_pct = c1.number_input("Risk per Trade (%)", 0.05, 10.0, float(s["risk_pct"]), step=0.1)
        daily_loss = c2.number_input("Max Daily Loss (%)", 0.1, 50.0, float(s["daily_loss_pct"]), step=0.5)
        max_pos = c3.number_input("Max Open Positions", 1, 50, int(s.get("max_open_positions", 3)))
        max_exp = c4.number_input("Max Account Exposure (%)", 10.0, 1000.0, float(s.get("max_exposure_pct", 100.0)), step=10.0)

        c5, c6, c7 = st.columns(3)
        max_lev = c5.number_input("Max Leverage (Futures)", 1.0, 50.0, float(s["max_leverage"]), step=0.5)
        stop_m = c6.number_input("ATR Stop Multiplier", 0.2, 10.0, float(s["atr_stop_mult"]), step=0.1)
        trail_m = c7.number_input("ATR Trailing Multiplier", 0.2, 10.0, float(s["atr_trail_mult"]), step=0.1)

        if st.form_submit_button("Validate & Save Risk Settings", type="primary"):
            candidate = {
                **s,
                "risk_pct": risk_pct,
                "daily_loss_pct": daily_loss,
                "max_open_positions": max_pos,
                "max_exposure_pct": max_exp,
                "max_leverage": max_lev,
                "atr_stop_mult": stop_m,
                "atr_trail_mult": trail_m,
            }
            ok, errs = db.validate_settings(candidate)
            if not ok:
                for e in errs:
                    st.error(e)
            else:
                for k in ("risk_pct", "daily_loss_pct", "max_open_positions", "max_exposure_pct", "max_leverage", "atr_stop_mult", "atr_trail_mult"):
                    db.set_setting(k, candidate[k])
                db.log_event("INFO", "risk", "Risk parameters updated via dashboard.")
                st.success("Risk parameters validated and saved.")
                st.rerun()


def render_spot_account(analytics):
    st.markdown('<h3 class="section-header">Spot Account — PAPER TRADING (Long-Only)</h3>', unsafe_allow_html=True)
    spot = analytics["spot"]
    m1 = st.columns(4)
    m1[0].metric("Starting Capital", ui.fmt_usd(spot["starting_capital"]))
    m1[1].metric("Available Cash", ui.fmt_usd(spot["available_cash"]))
    m1[2].metric("Invested Amount", ui.fmt_usd(spot["invested_amount"]))
    m1[3].metric("Account Equity", ui.fmt_usd(spot["equity"]))

    m2 = st.columns(3)
    m2[0].metric("Realized P&L", ui.fmt_usd(spot["realized_pnl"], signed=True))
    m2[1].metric("Unrealized P&L", ui.fmt_usd(spot["unrealized_pnl"], signed=True))
    m2[2].metric("Total Fees Paid", ui.fmt_usd(spot["fees"]))

    st.subheader("Spot Asset Balances")
    if spot["asset_balances"]:
        bal_rows = [
            {
                "Instrument": sym,
                "Quantity": ui.fmt_qty(v["qty"]),
                "Cost Basis": ui.fmt_usd(v["cost_basis"]),
                "Market Value": ui.fmt_usd(v["market_value"]),
            }
            for sym, v in spot["asset_balances"].items()
        ]
        st.dataframe(pd.DataFrame(bal_rows), use_container_width=True, hide_index=True)
    else:
        st.info("No open Spot asset holdings.")

    st.subheader("Open Spot Positions")
    if spot["open_positions"]:
        st.dataframe(pd.DataFrame(spot["open_positions"])[["id", "market", "side", "entry", "stop", "qty", "current_price", "unrealized_net"]], use_container_width=True, hide_index=True)
    else:
        st.info("No open Spot positions.")


def render_futures_account(analytics):
    st.markdown('<h3 class="section-header">Futures Account — PAPER TRADING</h3>', unsafe_allow_html=True)
    fut = analytics["futures"]
    m1 = st.columns(4)
    m1[0].metric("Starting Capital", ui.fmt_usd(fut["starting_capital"]))
    m1[1].metric("Wallet Balance", ui.fmt_usd(fut["wallet_balance"]))
    m1[2].metric("Available Margin", ui.fmt_usd(fut["available_margin"]))
    m1[3].metric("Used Margin", ui.fmt_usd(fut["used_margin"]))

    m2 = st.columns(4)
    m2[0].metric("Account Equity", ui.fmt_usd(fut["equity"]))
    m2[1].metric("Realized P&L", ui.fmt_usd(fut["realized_pnl"], signed=True))
    m2[2].metric("Unrealized P&L", ui.fmt_usd(fut["unrealized_pnl"], signed=True))
    m2[3].metric("Margin Utilization", ui.fmt_pct(fut["margin_utilization_pct"]))

    m3 = st.columns(3)
    m3[0].metric("Active Leverage", f"{fut['leverage']:.1f}x")
    m3[1].metric("Total Fees Paid", ui.fmt_usd(fut["fees"]))
    m3[2].metric("Simulated Funding Costs", ui.fmt_usd(fut["funding_costs"]))

    st.subheader("Open Futures Positions (Long & Short)")
    if fut["open_positions"]:
        df = pd.DataFrame(fut["open_positions"])
        cols = ["id", "market", "side", "entry", "stop", "qty", "leverage", "margin_used", "current_price", "liquidation_price", "funding_accrued", "unrealized_net"]
        st.dataframe(df[cols], use_container_width=True, hide_index=True)
    else:
        st.info("No open Futures positions.")


def render_backtesting(s):
    st.markdown('<h3 class="section-header">Backtesting — Genuine CoinDCX Historical Candles</h3>', unsafe_allow_html=True)
    st.caption("Uses the exact same strategy and accounting rules as paper trading. Strictly prevents look-ahead bias.")

    with st.form("backtest_form"):
        c1, c2, c3, c4 = st.columns(4)
        bt_pair = c1.selectbox("Instrument", list(dict.fromkeys([s["pair"]] + market_data.SUPPORTED_PAIRS)))
        bt_mtype = c2.selectbox("Account Type", ["futures", "spot"], index=0 if s["market_type"] == "futures" else 1)
        today = datetime.date.today()
        bt_start = c3.date_input("Start Date", value=today - datetime.timedelta(days=30))
        bt_end = c4.date_input("End Date", value=today)

        c5, c6, c7, c8 = st.columns(4)
        bt_cap = c5.number_input("Initial Capital (USDT)", 100.0, 10_000_000.0, float(s["capital"]), step=500.0)
        bt_risk = c6.number_input("Risk per Trade (%)", 0.05, 10.0, float(s["risk_pct"]), step=0.1)
        bt_lev = c7.number_input("Leverage (Futures)", 1.0, 50.0, float(s["max_leverage"]), step=0.5)
        raw_bt_fee = s.get("fee_pct", "")
        bt_fee_default = float(raw_bt_fee) if raw_bt_fee not in ("", None) else 0.0
        bt_fee = c8.number_input("Verified Fee per Side (%)", 0.0, 5.0, bt_fee_default, step=0.001, format="%.4f")
        if raw_bt_fee in ("", None):
            st.warning("Account-specific CoinDCX fee rate is not configured; enter verified fee rate or backtest cost data will be marked incomplete.")

        c9, c10, c11, c12 = st.columns(4)
        bt_slip = c9.number_input("Slippage per Side (%)", 0.0, 5.0, float(s.get("slippage_pct", 0.05)), step=0.01)
        bt_fund = c10.number_input("Funding Rate / 8h (%)", -1.0, 1.0, float(s.get("funding_rate_pct", 0.01)), step=0.005)
        bt_stop = c11.number_input("ATR Stop Mult", 0.2, 10.0, float(s["atr_stop_mult"]), step=0.1)
        bt_trail = c12.number_input("ATR Trail Mult", 0.2, 10.0, float(s["atr_trail_mult"]), step=0.1)

        c13, c14 = st.columns(2)
        bt_adx = c13.number_input("Min ADX", 5.0, 60.0, float(s.get("adx_min", 20.0)), step=1.0)
        bt_vol = c14.number_input("Volume Multiplier", 0.5, 5.0, float(s.get("vol_mult", 1.2)), step=0.1)

        run_btn = st.form_submit_button("Run Backtest", type="primary")

    if run_btn:
        with st.spinner("Fetching genuine CoinDCX historical candles and simulating..."):
            res = backtester.run_backtest(
                pair=bt_pair,
                market_type=bt_mtype,
                start_date=str(bt_start),
                end_date=str(bt_end),
                initial_capital=bt_cap,
                risk_pct=bt_risk,
                leverage=bt_lev,
                fee_pct=bt_fee,
                slippage_pct=bt_slip,
                funding_rate_pct=bt_fund,
                atr_stop_mult=bt_stop,
                atr_trail_mult=bt_trail,
                adx_min=bt_adx,
                vol_mult=bt_vol,
            )
        if not res["ok"]:
            st.error(res["error"])
            return

        st.success(f"Backtest completed on genuine candles ({res['data_start']} to {res['data_end']}).")
        m1 = st.columns(4)
        m1[0].metric("Total Return", ui.fmt_pct(res["total_return_pct"], signed=True))
        m1[1].metric("Net Profit", ui.fmt_usd(res["net_profit"], signed=True))
        m1[2].metric("Max Drawdown", f"{ui.fmt_usd(res['max_drawdown'])} ({ui.fmt_pct(res['max_drawdown_pct'])})")
        m1[3].metric("Total Trades", str(res["total_trades"]))

        m2 = st.columns(3)
        m2[0].metric("Win Rate", ui.fmt_pct(res["win_rate"]))
        pf = res["profit_factor"]
        m2[1].metric("Profit Factor", "Unavailable" if pf is None else ("∞" if pf == float("inf") else f"{pf:.2f}"))
        m2[2].metric("Expectancy", ui.fmt_usd(res["expectancy"], signed=True))

        eq_df = res["equity_curve"]
        if not eq_df.empty:
            fig_eq = go.Figure(go.Scatter(x=eq_df["dt"], y=eq_df["equity"], mode="lines", line=dict(color=ui.COLORS["gold"])))
            fig_eq.update_layout(**ui._base_layout("Backtest Equity Curve"))
            st.plotly_chart(fig_eq, use_container_width=True)

            fig_dd = go.Figure(go.Scatter(x=eq_df["dt"], y=-eq_df["drawdown_pct"], mode="lines", fill="tozeroy", line=dict(color=ui.COLORS["red"])))
            fig_dd.update_layout(**ui._base_layout("Backtest Drawdown (%)"))
            st.plotly_chart(fig_dd, use_container_width=True)

        st.subheader("Backtest Trade-by-Trade History")
        if res["trades"].empty:
            st.info("No trades triggered during this backtest window.")
        else:
            tdf = res["trades"].copy()
            tdf["opened_at"] = tdf["opened_at"].apply(ui.fmt_ts)
            tdf["closed_at"] = tdf["closed_at"].apply(ui.fmt_ts)
            st.dataframe(tdf, use_container_width=True, hide_index=True)


def render_system_logs(s, state, price_errors, risk_summary):
    st.markdown('<h3 class="section-header">System Status & Logs</h3>', unsafe_allow_html=True)

    db_ok = True
    try:
        with db.conn() as c:
            c.execute("SELECT 1").fetchone()
    except Exception:
        db_ok = False

    h1 = st.columns(5)
    h1[0].metric("Bot Process", "RUNNING" if s["running"] else "STOPPED")
    h1[1].metric("Market Data", "CONNECTED" if state.get("last_candle_fetch_ok") == "1" else "ERROR")
    h1[2].metric("Database", "CONNECTED" if db_ok else "ERROR")
    h1[3].metric("Paper Execution", "READY")
    h1[4].metric("Risk Manager", risk_summary["trading_status"])

    h2 = st.columns(5)
    h2[0].metric("Last Candle Fetch", ui.fmt_ts(state.get("last_candle_fetch_ts")))
    h2[1].metric("Last Processed Candle", ui.fmt_ts(state.get("last_processed_candle_ts")))
    h2[2].metric("Last Signal Eval", ui.fmt_ts(state.get("last_signal_eval_ts")))
    h2[3].metric("API Failures", str(int(float(state.get("api_failure_count", 0)))))
    h2[4].metric("Latest Error", state.get("last_candle_error") or "None")

    if price_errors:
        st.error(f"Active price fetch errors: {price_errors}")

    lvl = st.selectbox("Filter Log Level", ["ALL", "INFO", "WARNING", "ERROR"])
    logs = db.get_logs(level=lvl, limit=300)
    if not logs:
        st.info("No system logs recorded for the selected filter.")
        return

    ldf = pd.DataFrame(logs)
    ldf["timestamp"] = ldf["ts"].apply(ui.fmt_ts)
    st.dataframe(ldf[["timestamp", "level", "component", "message"]], use_container_width=True, hide_index=True)


def render_settings(s):
    st.markdown('<h3 class="section-header">Settings — Paper Trading Configuration</h3>', unsafe_allow_html=True)
    st.caption("No CoinDCX private API keys or live trading credentials are requested or stored.")

    with st.form("settings_form"):
        c1, c2, c3, c4 = st.columns(4)
        spot_cap = c1.number_input("Spot Starting Capital", 0.0, 10_000_000.0, float(s.get("spot_capital", 5000.0)), step=500.0)
        fut_cap = c2.number_input("Futures Starting Capital", 0.0, 10_000_000.0, float(s.get("futures_capital", 5000.0)), step=500.0)
        mtype = c3.selectbox("Default Market Type", ["futures", "spot"], index=0 if s["market_type"] == "futures" else 1)
        pair = c4.text_input("Trading Pair", s["pair"])

        c5, c6, c7, c8 = st.columns(4)
        risk_pct = c5.number_input("Risk per Trade (%)", 0.05, 10.0, float(s["risk_pct"]), step=0.1)
        daily_loss = c6.number_input("Daily Loss Limit (%)", 0.1, 50.0, float(s["daily_loss_pct"]), step=0.5)
        raw_set_fee = s.get("fee_pct", "")
        set_fee_default = float(raw_set_fee) if raw_set_fee not in ("", None) else 0.0
        fee_pct = c7.number_input("Verified Fee per Side (%)", 0.0, 5.0, set_fee_default, step=0.001, format="%.4f")
        slip_pct = c8.number_input("Slippage Assumption (%)", 0.0, 5.0, float(s.get("slippage_pct", 0.05)), step=0.01)

        c9, c10, c11, c12 = st.columns(4)
        fund_pct = c9.number_input("Funding Rate / 8h (%)", -1.0, 1.0, float(s.get("funding_rate_pct", 0.01)), step=0.005)
        max_lev = c10.number_input("Max Leverage (Futures)", 1.0, 50.0, float(s["max_leverage"]), step=0.5)
        max_pos = c11.number_input("Max Open Positions", 1, 50, int(s.get("max_open_positions", 3)))
        max_exp = c12.number_input("Max Account Exposure (%)", 10.0, 1000.0, float(s.get("max_exposure_pct", 100.0)), step=10.0)

        c13, c14, c15, c16 = st.columns(4)
        stop_m = c13.number_input("ATR Stop Multiplier", 0.2, 10.0, float(s["atr_stop_mult"]), step=0.1)
        trail_m = c14.number_input("ATR Trailing Multiplier", 0.2, 10.0, float(s["atr_trail_mult"]), step=0.1)
        adx_min = c15.number_input("Strategy Min ADX", 5.0, 60.0, float(s.get("adx_min", 20.0)), step=1.0)
        vol_mult = c16.number_input("Strategy Volume Mult", 0.5, 5.0, float(s.get("vol_mult", 1.2)), step=0.1)

        refresh_sec = st.number_input("Data Refresh Interval (seconds)", 5, 3600, int(s.get("refresh_interval", 30)), step=5)
        confirm_save = st.checkbox("Confirm saving settings changes")
        save_btn = st.form_submit_button("Save Settings", type="primary")

    if save_btn:
        if not confirm_save:
            st.warning("Please check 'Confirm saving settings changes' before saving.")
        else:
            candidate = {
                "spot_capital": spot_cap,
                "futures_capital": fut_cap,
                "capital": spot_cap + fut_cap,
                "market_type": mtype,
                "pair": pair.strip(),
                "risk_pct": risk_pct,
                "daily_loss_pct": daily_loss,
                "fee_pct": fee_pct,
                "slippage_pct": slip_pct,
                "funding_rate_pct": fund_pct,
                "max_leverage": max_lev,
                "max_open_positions": max_pos,
                "max_exposure_pct": max_exp,
                "atr_stop_mult": stop_m,
                "atr_trail_mult": trail_m,
                "adx_min": adx_min,
                "vol_mult": vol_mult,
                "refresh_interval": refresh_sec,
            }
            ok, errs = db.validate_settings(candidate)
            if not ok:
                for e in errs:
                    st.error(e)
            else:
                for k, v in candidate.items():
                    db.set_setting(k, v)
                db.log_event("INFO", "settings", "Settings updated via dashboard.")
                st.success("Settings validated and saved.")
                st.rerun()

    st.divider()
    confirm_reset = st.checkbox("Confirm resetting all settings to defaults (stops bot)")
    if st.button("Reset Settings to Defaults", disabled=not confirm_reset):
        db.reset_settings_to_defaults()
        db.log_event("WARNING", "settings", "Settings reset to defaults via dashboard.")
        st.success("Settings reset to defaults.")
        st.rerun()


def main():
    s, trades, state, prices, price_errors, analytics, risk_summary = _load_context()

    with st.sidebar:
        st.markdown("### CoinDCX Terminal")
        st.caption("Institutional Paper Workstation")
        nav = st.radio("Navigation", NAV_SECTIONS, label_visibility="collapsed")
        st.divider()
        st.caption(f"Mode: PAPER TRADING")
        st.caption(f"Refresh TTL: {int(s.get('refresh_interval', 30))}s")

    render_topbar(s, state, price_errors)

    if nav == "Overview":
        render_overview(s, trades, analytics, risk_summary)
    elif nav == "Live Market":
        render_live_market(s, prices, price_errors, state)
    elif nav == "Trading Signals":
        render_signals(s)
    elif nav == "Open Positions":
        render_open_positions(s, analytics, prices)
    elif nav == "Trade History":
        render_trade_history(trades)
    elif nav == "Performance Analytics":
        render_performance_analytics(trades, analytics)
    elif nav == "Risk Management":
        render_risk_management(s, risk_summary)
    elif nav == "Spot Account":
        render_spot_account(analytics)
    elif nav == "Futures Account":
        render_futures_account(analytics)
    elif nav == "Backtesting":
        render_backtesting(s)
    elif nav == "System Logs":
        render_system_logs(s, state, price_errors, risk_summary)
    elif nav == "Settings":
        render_settings(s)


if __name__ == "__main__":
    main()
