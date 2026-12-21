"""CoinDCX Automated Trend-Following Bot — Institutional Paper-Trading Dashboard."""
import datetime
import time
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv

load_dotenv(override=False)

import db
import risk
import market_data
import accounting
import backtester
import bot
import trading_config as tc
import strategy_registry as sreg
import compounding
import reconciliation
import ui_components as ui

db.init()
st.set_page_config(
    page_title="CoinDCX Paper Trading Terminal",
    layout="wide",
    initial_sidebar_state="expanded",
)
if "ui_theme" not in st.session_state:
    st.session_state["ui_theme"] = ui.THEME_DARK
ui.inject_css()

NAV_SECTIONS = [
    "Overview",
    "Trading Configuration",
    "Strategy Management",
    "CoinDCX Connection",
    "Live Market Data",
    "Trading Signals",
    "Open Positions",
    "Trade History",
    "Performance Analytics",
    "Risk Management",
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
    if df is None or df.empty:
        return pd.DataFrame()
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
    rh = bot.get_runner_health()
    if rh["status"] == "HEALTHY":
        runner_badge = f'<span class="badge-green">RUNNER: HEALTHY ({int(rh["age_sec"] or 0)}s)</span>'
    elif rh["status"] == "STOPPED":
        runner_badge = '<span class="badge-grey">RUNNER: STOPPED</span>'
    elif rh["status"] in ("DEGRADED", "RECOVERING"):
        runner_badge = f'<span class="badge-paper">RUNNER: {rh["status"]}</span>'
    elif rh["status"] == "STALE":
        age_txt = f"{int(rh['age_sec'])}s" if rh["age_sec"] is not None else "NO HEARTBEAT"
        runner_badge = f'<span class="badge-red">RUNNER: STALE ({age_txt})</span>'
    else:
        runner_badge = f'<span class="badge-red">RUNNER: {rh["status"]}</span>'
    tc_colors = ui.get_colors()
    st.markdown(
        f"""
        <div class="terminal-topbar">
            <div>
                <span class="badge-paper">PAPER TRADING ONLY</span>
                &nbsp;&nbsp;<strong style="color:{tc_colors['text_strong']};font-size:1.05rem;">CoinDCX Trend-Following Terminal</strong>
            </div>
            <div>
                {bot_badge} &nbsp; {runner_badge} &nbsp; {mkt_badge} &nbsp;
                <span class="badge-grey">{s['pair']} | {s['market_type'].upper()}</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    c1, c2, c3, c4, c5 = st.columns([1.8, 1.8, 2.2, 0.9, 1.3])
    with c1:
        confirm_bot = st.checkbox("Confirm Start/Stop action", key="confirm_bot_toggle")
    with c2:
        cfg = tc.get_trading_config()
        if not s["running"]:
            if st.button("Start Paper Bot", type="primary", width="stretch", disabled=not confirm_bot):
                conn = tc.check_coindcx_connection(cfg["pair"])
                ok, msg = tc.start_paper_bot(cfg, confirm_bot, conn["market_data_ok"])
                if ok:
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)
        else:
            if st.button("Stop Bot", width="stretch", disabled=not confirm_bot):
                ok, msg = tc.stop_paper_bot()
                st.warning(msg)
                st.rerun()
    with c3:
        active_strat = sreg.get_active_strategy()
        st.caption(
            f"Strategy: {active_strat['name']} ({active_strat['long_model']} + {active_strat['short_model']}) | "
            f"Last Candle: {ui.fmt_ts(state.get('last_candle_fetch_ts'))}"
        )
    with c4:
        if st.button("Refresh", width="stretch"):
            st.cache_data.clear()
            st.rerun()
    with c5:
        st.selectbox(
            "Theme",
            [ui.THEME_DARK, ui.THEME_LIGHT],
            key="ui_theme",
            label_visibility="collapsed",
        )


def _render_overview_live_chart(s, trades, analytics, active_strat):
    st.markdown('<h4 class="section-header">Live Trading Chart</h4>', unsafe_allow_html=True)
    refresh_sec = max(10, int(float(s.get("refresh_interval") or 30)))
    tf_options = ["5m", "15m", "1h", "4h"]
    default_tf = "15m" if active_strat.get("id") == "macd_15m" else "1h"

    if st.session_state.get("overview_chart_strat_id") != active_strat.get("id"):
        st.session_state["overview_chart_strat_id"] = active_strat.get("id")
        st.session_state["overview_chart_tf"] = default_tf

    def _chart_body():
        chart_pair = s.get("pair") or "B-BTC_USDT"
        c_tf, c_note = st.columns([2, 4])
        tf = c_tf.radio(
            "Timeframe",
            tf_options,
            index=tf_options.index(st.session_state.get("overview_chart_tf", default_tf)),
            format_func=lambda x: x.upper(),
            horizontal=True,
            key="overview_chart_tf",
        )
        c_note.caption(
            f"Auto-refresh: every {refresh_sec}s (cached) | Genuine CoinDCX OHLCV | "
            f"Strategy: **{active_strat['name']}** ({active_strat['timeframe']})"
        )

        df = pd.DataFrame()
        fetch_err = None
        try:
            df = _cached_candles(chart_pair, tf, 200)
        except Exception as exc:
            fetch_err = str(exc)

        live_prices, _ = _cached_prices((chart_pair,))
        cur_price = live_prices.get(chart_pair)
        if cur_price is None and df is not None and not df.empty:
            cur_price = float(df["close"].iloc[-1])

        open_all = analytics.get("open_positions", [])
        open_pair = [p for p in open_all if p.get("market") == chart_pair]
        recent_closed = [
            t for t in trades if t.get("status") == "CLOSED" and t.get("market") == chart_pair
        ][:1]

        if open_pair:
            dir_str = " / ".join(f"{p['side']} (#{p['id']})" for p in open_pair)
            entry_str = " | ".join(ui.fmt_price(p.get("entry")) for p in open_pair)
            sl_str = " | ".join(ui.fmt_price(p.get("stop")) for p in open_pair)
            tp_str = " | ".join(ui.fmt_price(p.get("take_profit")) for p in open_pair)
            upnl_val = sum(float(p.get("unrealized_net") or 0.0) for p in open_pair)
            upnl_str = ui.fmt_usd(upnl_val, signed=True)
        else:
            dir_str = "NONE (Flat)"
            entry_str = "—"
            sl_str = "—"
            tp_str = "—"
            upnl_str = ui.fmt_usd(0.0, signed=True)

        info_cols = st.columns(7)
        info_cols[0].metric("Trading Pair", chart_pair)
        info_cols[1].metric("Active Strategy", active_strat.get("short_label", active_strat["name"]))
        info_cols[2].metric("Timeframe", tf.upper())
        info_cols[3].metric("Current Price", ui.fmt_price(cur_price))
        info_cols[4].metric("Open Direction", dir_str)
        info_cols[5].metric("Entry / SL / TP", f"{entry_str} / {sl_str} / {tp_str}")
        info_cols[6].metric("Unrealized P&L", upnl_str)

        if fetch_err:
            st.warning(f"Could not fetch live {tf.upper()} candles for {chart_pair}: {fetch_err}")
            return
        if df is None or df.empty:
            st.warning(f"No {tf.upper()} candle data available from CoinDCX for {chart_pair} right now.")
            return

        stale, age_s = market_data.is_data_stale(df, tf)
        if stale:
            st.warning(
                f"{tf.upper()} candle feed for {chart_pair} may be stale ({int(age_s or 0)}s since last candle)."
            )

        fig = ui.chart_overview_live_trading(
            df=df,
            pair=chart_pair,
            interval_label=tf.upper(),
            strategy_name=active_strat["name"],
            open_positions=open_pair,
            recent_closed=recent_closed,
            current_price=cur_price,
        )
        if fig is not None:
            st.plotly_chart(
                fig,
                use_container_width=True,
                key="overview_live_trading_chart",
                config={"scrollZoom": True, "displayModeBar": True},
            )

    if hasattr(st, "fragment"):
        st.fragment(run_every=refresh_sec)(_chart_body)()
    else:
        _chart_body()


def render_overview(s, trades, analytics, risk_summary):
    st.markdown('<h3 class="section-header">Overview — PAPER TRADING</h3>', unsafe_allow_html=True)
    cfg = tc.get_trading_config()
    state = db.get_state()
    cred = tc.credentials_configured()
    auth = st.session_state.get("coindcx_auth_result")
    auth_status = (auth or {}).get("status") or ("CONFIGURED (Ready)" if cred["both_configured"] else "NOT_CONFIGURED")
    planned_risk = cfg["paper_capital"] * cfg["risk_pct"] / 100.0
    daily_cap = cfg["paper_capital"] * cfg["daily_loss_pct"] / 100.0
    active_strat = sreg.get_active_strategy()

    st.info(
        f"**Active Strategy:** **{active_strat['name']}** | LONG = **{active_strat['long_model']}** | "
        f"SHORT = **{active_strat['short_model']}** | **Timeframe:** {active_strat['timeframe']} | "
        f"**RR:** 1:{int(active_strat['rr_ratio'])} | **Breakeven:** {active_strat['breakeven_rule']} | "
        f"**Risk/Trade:** {cfg['risk_pct']:.2f}% ({ui.fmt_usd(planned_risk)}) | "
        f"**Daily Max Loss:** {cfg['daily_loss_pct']:.1f}% ({ui.fmt_usd(daily_cap)}) | **Auth:** {auth_status}"
    )

    open_prices = {
        p["market"]: p["current_price"]
        for p in analytics.get("open_positions", [])
        if p.get("current_price") is not None
    }
    comp = compounding.sync_daily_compounding(s, trades=trades, current_prices=open_prices)
    orig_cap = float(comp["original_configured_capital"])
    cur_balance = orig_cap + float(analytics.get("realized_pnl") or 0.0)
    cur_equity = float(comp["current_compounded_capital"])
    today_realized = float(comp["today_realized_pnl"])
    today_unrealized = comp["today_unrealized_pnl"]
    today_total = today_realized + (float(today_unrealized) if today_unrealized is not None else 0.0)

    # First recorded activity date (trades -> signals -> snapshots)
    activity_ts = [float(t["opened_at"]) for t in trades if t.get("opened_at") is not None]
    sigs_all = db.get_signals(limit=1000)
    activity_ts.extend(float(sg["ts"]) for sg in sigs_all if sg.get("ts") is not None)
    if activity_ts:
        start_date_str = pd.to_datetime(min(activity_ts), unit="s", utc=True).tz_convert("Asia/Kolkata").strftime("%Y-%m-%d IST")
    elif comp.get("history"):
        start_date_str = f"{comp['history'][-1]['ist_date']} IST"
    else:
        start_date_str = "--"
    end_date_str = "--"

    # 1. Top 4 Account Summary Cards (FundingPips-inspired)
    top_cards = st.columns(4)
    top_cards[0].metric(
        "Account Size",
        ui.fmt_usd(orig_cap),
        delta=f"Compounded: {ui.fmt_usd(cur_equity)}",
        delta_color="off",
    )
    top_cards[1].metric(
        "Today's Profit",
        ui.fmt_usd(today_total, signed=True),
        delta=f"Realized: {today_realized:+.2f} | Unrealized: {(today_unrealized if today_unrealized is not None else 0.0):+.2f}",
        delta_color="normal" if today_total >= 0 else "inverse",
    )
    top_cards[2].metric(
        "Start Date",
        start_date_str,
        delta=f"Active IST Day: {comp['ist_date']}",
        delta_color="off",
    )
    top_cards[3].metric(
        "End Date",
        end_date_str,
        delta="Status: PAPER RUNNING" if s.get("running") else "Status: PAPER STOPPED",
        delta_color="off",
    )

    # 2. Performance Score (Left) + Balance & Equity Progress (Right)
    scores = accounting.compute_performance_score(trades, analytics)
    bal_df, eq_df, max_bal, max_eq = accounting.build_balance_equity_history(
        starting_capital=orig_cap,
        trades=trades,
        snapshots=comp.get("history", []),
        current_balance=cur_balance,
        current_equity=cur_equity,
    )

    col_left, col_right = st.columns([1.05, 1.0])
    with col_left:
        st.markdown('<h4 class="section-header">Trading Performance Score</h4>', unsafe_allow_html=True)
        sc1, sc2, sc3, sc4, sc5 = st.columns(5)
        sc1.metric("Overall", f"{scores['overall']:.1f}/100")
        sc2.metric("Consistency", f"{scores['consistency']:.1f}")
        sc3.metric("Risk/Reward", f"{scores['risk_reward']:.1f}")
        sc4.metric("Win Rate", f"{scores['win_rate']:.1f}%")
        sc5.metric("SL Usage", f"{scores['stop_loss_usage']:.1f}%")
        st.plotly_chart(
            ui.chart_performance_radar(scores),
            use_container_width=True,
            key="overview_perf_radar",
        )

    with col_right:
        st.markdown('<h4 class="section-header">Account Balance & Equity</h4>', unsafe_allow_html=True)
        bal_pct = min(100.0, max(0.0, (cur_balance / max_bal * 100.0) if max_bal > 0 else 0.0))
        eq_pct = min(100.0, max(0.0, (cur_equity / max_eq * 100.0) if max_eq > 0 else 0.0))

        tc_colors = ui.get_colors()
        st.markdown(
            f"""
            <div style="background:{tc_colors['panel']};border:1px solid {tc_colors['border']};border-radius:8px;padding:14px 16px;margin-bottom:12px;">
              <div style="display:flex;justify-content:space-between;margin-bottom:6px;">
                <span style="color:{tc_colors['muted']};font-size:0.82rem;font-weight:600;">ACCOUNT BALANCE (REALIZED ONLY)</span>
                <span style="color:{tc_colors['blue']};font-weight:700;">{ui.fmt_usd(cur_balance)} / Max: {ui.fmt_usd(max_bal)}</span>
              </div>
              <div style="background:{tc_colors['border']};border-radius:6px;height:10px;overflow:hidden;">
                <div style="background:{tc_colors['blue']};width:{bal_pct:.1f}%;height:100%;"></div>
              </div>
            </div>
            <div style="background:{tc_colors['panel']};border:1px solid {tc_colors['border']};border-radius:8px;padding:14px 16px;margin-bottom:12px;">
              <div style="display:flex;justify-content:space-between;margin-bottom:6px;">
                <span style="color:{tc_colors['muted']};font-size:0.82rem;font-weight:600;">ACCOUNT EQUITY (COMPOUNDED + UNREALIZED)</span>
                <span style="color:{tc_colors['gold_text']};font-weight:700;">{ui.fmt_usd(cur_equity)} / Max: {ui.fmt_usd(max_eq)}</span>
              </div>
              <div style="background:{tc_colors['border']};border-radius:6px;height:10px;overflow:hidden;">
                <div style="background:{tc_colors['gold']};width:{eq_pct:.1f}%;height:100%;"></div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        dc1, dc2, dc3 = st.columns(3)
        dc1.metric("Today's Opening (IST)", ui.fmt_usd(comp["today_starting_capital"]))
        dc2.metric("Today's Closing Equity", ui.fmt_usd(comp["today_closing_equity"]))
        daily_used = max(0.0, -float(risk_summary.get("total_daily_pnl") or 0.0))
        daily_lim = float(risk_summary.get("daily_loss_limit") or daily_cap)
        dc3.metric("Daily Loss Usage", f"{daily_used:,.2f} / {daily_lim:,.2f}")

        with st.expander("Daily Capital Compounding History (IST)", expanded=False):
            hist = comp.get("history") or []
            if hist:
                hdf = pd.DataFrame(hist)[
                    ["ist_date", "starting_capital", "realized_pnl", "fees", "slippage", "funding", "unrealized_pnl", "closing_equity", "finalized"]
                ].copy()
                hdf["finalized"] = hdf["finalized"].map({1: "Closed (EOD)", 0: "Active (Today)"})
                st.dataframe(hdf, width="stretch", hide_index=True)
            else:
                st.caption("No daily compounding snapshots recorded yet.")

    # 3. Account Balance & Equity History Chart with Date-Range Filtering
    st.markdown('<h4 class="section-header">Account Balance & Equity History</h4>', unsafe_allow_html=True)
    hc1, hc2, hc3 = st.columns([2, 1, 1])
    range_opt = hc1.radio(
        "Date Range",
        ["All Time", "7D", "30D", "90D"],
        index=0,
        horizontal=True,
        key="overview_history_range",
    )
    hc2.metric("Current Balance", ui.fmt_usd(cur_balance))
    hc3.metric("Current Equity", ui.fmt_usd(cur_equity))

    if range_opt != "All Time":
        days = int(range_opt.replace("D", ""))
        cutoff = pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=days)
        bal_plot = bal_df[bal_df["dt"] >= cutoff] if not bal_df.empty else bal_df
        eq_plot = eq_df[eq_df["dt"] >= cutoff] if not eq_df.empty else eq_df
        if bal_plot.empty and not bal_df.empty:
            bal_plot = bal_df.tail(2)
        if eq_plot.empty and not eq_df.empty:
            eq_plot = eq_df.tail(2)
    else:
        bal_plot, eq_plot = bal_df, eq_df

    st.plotly_chart(
        ui.chart_balance_equity_history(bal_plot, eq_plot),
        use_container_width=True,
        key="overview_balance_equity_history",
        config={"scrollZoom": True, "displayModeBar": True},
    )

    # 4. Additional Trading Statistics (12 metrics from actual DB records)
    st.markdown('<h4 class="section-header">Trading Statistics</h4>', unsafe_allow_html=True)
    pf = analytics["profit_factor"]
    pf_str = "Unavailable" if pf is None else ("∞" if pf == float("inf") else f"{pf:.2f}")
    dd_str = (
        f"{ui.fmt_usd(analytics['max_drawdown'])} ({ui.fmt_pct(analytics['max_drawdown_pct'])})"
        if analytics["max_drawdown"] is not None
        else "Unavailable"
    )
    avg_rr_str = f"{analytics['avg_rr']:.2f}R" if analytics.get("avg_rr") is not None else "Unavailable"
    fut = analytics["futures"]
    spot = analytics["spot"]
    total_costs = (
        float(fut.get("fees", 0.0))
        + float(spot.get("fees", 0.0))
        + float(fut.get("funding_costs", 0.0))
        + sum(float(t.get("slippage") or 0.0) for t in trades)
    )

    s1 = st.columns(4)
    s1[0].metric("Total Trades", str(analytics["total_trades"]))
    s1[1].metric("Winning Trades", str(analytics["winning_trades"]))
    s1[2].metric("Losing Trades", str(analytics["losing_trades"]))
    s1[3].metric("Win Rate", ui.fmt_pct(analytics["win_rate"]))

    s2 = st.columns(4)
    s2[0].metric("Profit Factor", pf_str)
    s2[1].metric("Net P&L (Realized)", ui.fmt_usd(analytics["realized_pnl"], signed=True))
    s2[2].metric("Maximum Drawdown", dd_str)
    s2[3].metric("Average Risk/Reward", avg_rr_str)

    s3 = st.columns(4)
    s3[0].metric("Average Winning Trade", ui.fmt_usd(analytics.get("avg_win"), signed=True))
    s3[1].metric("Average Losing Trade", ui.fmt_usd(analytics.get("avg_loss"), signed=True))
    s3[2].metric("Total Trading Costs", ui.fmt_usd(total_costs))
    s3[3].metric("Current Open Positions", str(analytics["open_positions_count"]))

    # 5. Live Trading Chart + Open Positions & Signals
    _render_overview_live_chart(s, trades, analytics, active_strat)

    open_pos = analytics.get("open_positions", [])
    with st.expander(f"Open Paper Positions ({len(open_pos)}) & Latest Signals", expanded=False):
        if open_pos:
            st.dataframe(pd.DataFrame(open_pos)[["id", "market", "side", "entry", "stop", "take_profit", "qty", "unrealized_net"]], width="stretch", hide_index=True)
        else:
            st.caption("No open paper positions.")
        sigs = db.get_signals(limit=5)
        if sigs:
            sdf = pd.DataFrame(sigs)
            sdf["timestamp"] = sdf["ts"].apply(ui.fmt_ts)
            st.dataframe(sdf[["timestamp", "market", "signal", "status", "note"]], width="stretch", hide_index=True)
        else:
            st.caption("No signals evaluated yet.")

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
    active_strat = sreg.get_active_strategy()
    active_id = active_strat["id"]
    st.markdown('<h3 class="section-header">Trading Signals — Monitoring Only</h3>', unsafe_allow_html=True)
    st.caption(
        f"Active Strategy: **{active_strat['name']}** ({active_strat['timeframe']}) — "
        f"Evaluated on completed candles only. Displaying or logging a signal never executes an order."
    )

    pair_options = list(dict.fromkeys([s["pair"]] + market_data.SUPPORTED_PAIRS))
    c1, c2 = st.columns([2, 1])
    eval_pair = c1.selectbox("Inspect Pair Signal", pair_options, index=0)
    log_now = c2.button("Evaluate & Log Signal Snapshot", use_container_width=True)

    try:
        h4_df = _cached_candles(eval_pair, "4h", 300)
        h1_df = _cached_candles(eval_pair, "1h", 300) if active_id != "macd_15m" else pd.DataFrame()
        m15_df = _cached_candles(eval_pair, "15m", 400) if active_id == "macd_15m" else pd.DataFrame()

        missing_msgs = []
        if h4_df is None or h4_df.empty or len(h4_df) < 2:
            missing_msgs.append("4H")
        if active_id == "macd_15m":
            if m15_df is None or m15_df.empty or len(m15_df) < 2:
                missing_msgs.append("15M")
        else:
            if h1_df is None or h1_df.empty or len(h1_df) < 2:
                missing_msgs.append("1H")

        if missing_msgs:
            st.warning(f"Missing or insufficient {'/'.join(missing_msgs)} candle data for {eval_pair}; cannot evaluate live signal.")
        else:
            h4_closed = h4_df.iloc[:-1]
            h1_closed = h1_df.iloc[:-1] if (h1_df is not None and len(h1_df) >= 2) else pd.DataFrame()
            m15_closed = m15_df.iloc[:-1] if (m15_df is not None and len(m15_df) >= 2) else None
            diag = sreg.evaluate_active_strategy(
                h4_closed,
                h1_closed,
                m15_closed=m15_closed,
                adx_min=s["adx_min"],
                vol_mult=s["vol_mult"],
            )
            sig = diag.get("signal", "NO_TRADE")
            if sig == "SHORT" and s["market_type"] == "spot":
                sig_disp = "NO_TRADE"
                reason_disp = f"{diag.get('reason', '')} (Spot is long-only)"
            else:
                sig_disp = sig
                reason_disp = diag.get("reason", "")

            badge_cls = "badge-green" if sig_disp == "LONG" else ("badge-red" if sig_disp == "SHORT" else "badge-grey")
            st.markdown(f"**Current Signal:** <span class='{badge_cls}'>{sig_disp}</span> — {reason_disp}", unsafe_allow_html=True)

            m = st.columns(6)
            m[0].metric("4H Trend", str(diag.get("trend_4h") or "Unavailable"))
            m[1].metric(
                "MACD & ATR%" if active_id == "macd_15m" else "EMA Alignment",
                str(diag.get("ema_alignment") or "Unavailable"),
            )
            adx_val = diag.get("adx_val")
            m[2].metric("ADX(14)", f"{float(adx_val):.2f}" if adx_val is not None else "Unavailable")
            m[3].metric("ATR(14)", ui.fmt_price(diag.get("atr_val")))
            m[4].metric("Entry Ref", ui.fmt_price(diag.get("entry_ref")))
            m[5].metric("Stop Ref", ui.fmt_price(diag.get("stop_ref")))

            if log_now:
                with db.conn() as c:
                    c.execute(
                        """INSERT INTO signals(
                            ts, market, signal, note, market_type, trend_4h, entry_cond,
                            ema_alignment, adx_val, atr_val, entry_ref, stop_ref, status
                        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (
                            time.time(), eval_pair, sig_disp, reason_disp, s["market_type"],
                            diag.get("trend_4h"), diag.get("entry_cond"), diag.get("ema_alignment"),
                            diag.get("adx_val"), diag.get("atr_val"), diag.get("entry_ref"), diag.get("stop_ref"),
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
    else:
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

    st.subheader("Paper Orders & Read-Only Reconciliation")
    orders = db.get_paper_orders(limit=50)
    if orders:
        odf = pd.DataFrame(orders)[
            ["order_id", "strategy_id", "market", "side", "requested_qty", "executed_qty", "avg_fill_price", "stop", "take_profit", "status", "trade_id", "reject_reason"]
        ]
        st.dataframe(odf, use_container_width=True, hide_index=True)
    else:
        st.caption("No paper orders recorded yet.")

    rec = reconciliation.reconcile_paper_state()
    if rec["ok"]:
        st.success(
            f"Reconciliation: {rec['status']} | Orders: {rec['summary']['orders']} | "
            f"Executions: {rec['summary']['executions']} | Trades: {rec['summary']['trades']} | "
            f"Open: {rec['summary']['open_trades']}"
        )
    else:
        st.warning(f"Reconciliation: {rec['status']} ({rec['issue_count']} issue(s) detected, read-only).")
        for cat, msgs in rec["categories"].items():
            for msg in msgs:
                st.error(f"[{cat}] {msg}")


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


def render_trading_configuration(s, state, price_errors):
    st.markdown('<h3 class="section-header">Trading Configuration — Fixed Strategy & Paper Risk Setup</h3>', unsafe_allow_html=True)
    cfg = tc.get_trading_config()

    st.info(
        f"**Fixed Active S4 Strategy (Locked):** LONG = **{tc.FIXED_LONG_STRATEGY}** (4H Fresh Trend, EMA50/EMA200 separation <= 4%) | "
        f"SHORT = **{tc.FIXED_SHORT_STRATEGY}** (Volume Breakout). S1, S2, S3, and S5 have been permanently removed."
    )

    with st.form("trading_config_form"):
        st.subheader("1. Account & Risk Parameters")
        c1, c2, c3, c4 = st.columns(4)
        paper_cap = c1.number_input("Starting Paper Capital (USDT)", 1.0, 10_000_000.0, float(cfg["paper_capital"]), step=500.0)
        risk_pct = c2.number_input("Risk per Trade (%)", 0.05, 5.0, float(cfg["risk_pct"]), step=0.1, format="%.2f")
        daily_loss = c3.number_input("Daily Maximum Loss (%)", 0.5, 25.0, float(cfg["daily_loss_pct"]), step=0.5, format="%.1f")
        pair = c4.selectbox("Trading Pair", list(dict.fromkeys([cfg["pair"]] + market_data.SUPPORTED_PAIRS)))

        c5, c6, c7, c8 = st.columns(4)
        c5.text_input("Market (Locked)", value="Futures", disabled=True)
        c6.text_input("Execution Mode (Locked)", value="Paper Trading (PAPER_ONLY=True)", disabled=True)
        c7.text_input("Risk-to-Reward (Locked)", value="1:3", disabled=True)
        c8.text_input("Breakeven (Locked)", value="Disabled", disabled=True)

        c9, c10, c11, c12 = st.columns(4)
        c9.text_input("LONG Strategy (Locked)", value=tc.FIXED_LONG_STRATEGY, disabled=True)
        c10.text_input("SHORT Strategy (Locked)", value=tc.FIXED_SHORT_STRATEGY, disabled=True)
        fee_pct = c11.number_input("Estimated Fee per Side (%)", 0.0, 5.0, float(cfg["fee_pct"]), step=0.001, format="%.4f")
        slip_pct = c12.number_input("Estimated Slippage / Side (%)", 0.0, 5.0, float(cfg["slippage_pct"]), step=0.01, format="%.3f")

        c13, c14 = st.columns(2)
        fund_pct = c13.number_input("Estimated Funding / 8h (%)", -1.0, 1.0, float(cfg["funding_rate_pct"]), step=0.005, format="%.4f")
        max_lev = c14.number_input("Max Leverage (Futures)", 1.0, 20.0, float(cfg["max_leverage"]), step=0.5)

        save_cfg_btn = st.form_submit_button("Save Configuration (Does Not Auto-Start)", type="primary")

    candidate_cfg = {
        "paper_capital": paper_cap,
        "risk_pct": risk_pct,
        "rr_ratio": 3.0,
        "daily_loss_pct": daily_loss,
        "market_type": "futures",
        "execution_mode": "Paper Trading",
        "long_strategy": tc.FIXED_LONG_STRATEGY,
        "short_strategy": tc.FIXED_SHORT_STRATEGY,
        "breakeven_enabled": False,
        "pair": pair,
        "fee_pct": fee_pct,
        "slippage_pct": slip_pct,
        "funding_rate_pct": fund_pct,
        "max_leverage": max_lev,
    }

    if save_cfg_btn:
        ok, errs = tc.save_trading_config(candidate_cfg)
        if ok:
            st.success("Configuration validated and saved. Paper Bot remains stopped until you confirm and click Start Paper Bot.")
            st.rerun()
        else:
            st.error("Configuration validation failed: " + "; ".join(errs))

    st.subheader("2. Planned Risk & Charge-Inclusive Sizing Preview")
    ref_entry = 100000.0
    ref_stop = 98500.0
    sizing = tc.calculate_planned_risk_and_sizing(candidate_cfg, entry_price=ref_entry, stop_price=ref_stop)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Planned Risk / Trade", ui.fmt_usd(sizing["planned_risk_usdt"]))
    m2.metric("Daily Max Loss Limit", ui.fmt_usd(sizing["daily_loss_limit_usdt"]))
    m3.metric("Total Est. Risk (incl. charges)", ui.fmt_usd(sizing.get("total_estimated_risk_usdt", 0.0)))
    m4.metric("Sample Qty (@ 1.5% stop)", f"{sizing['qty']:.6f} BTC")
    st.caption(
        f"Estimated Fees: {ui.fmt_usd(sizing.get('est_fees_usdt', 0.0))} | "
        f"Estimated Slippage: {ui.fmt_usd(sizing.get('est_slippage_usdt', 0.0))} | "
        f"Estimated Funding (1x8h): {ui.fmt_usd(sizing.get('est_funding_usdt', 0.0))} | "
        f"Margin Required: {ui.fmt_usd(sizing.get('required_margin_usdt', 0.0))}"
    )

    st.subheader("3. CoinDCX Market-Data Check & Explicit Start Confirmation")
    conn = tc.check_coindcx_connection(candidate_cfg["pair"])
    c_status = "CONNECTED" if conn["market_data_ok"] else "UNAVAILABLE / STALE"
    st.write(
        f"- **Market Data Feed ({candidate_cfg['pair']}):** `{c_status}` | "
        f"Last Close: `{conn['last_close']}` | Mode: `PAPER_ONLY={conn['paper_only']}` | "
        f"Live Execution: `{conn['live_execution_enabled']}`"
    )
    if conn.get("error"):
        st.error(f"CoinDCX connection error: {conn['error']}")

    st.table(pd.DataFrame([
        {"Parameter": "Starting Paper Capital", "Value": f"{candidate_cfg['paper_capital']:,.2f} USDT"},
        {"Parameter": "Risk per Trade", "Value": f"{candidate_cfg['risk_pct']:.2f}% ({sizing['planned_risk_usdt']:.2f} USDT)"},
        {"Parameter": "Daily Maximum Loss", "Value": f"{candidate_cfg['daily_loss_pct']:.1f}% ({sizing['daily_loss_limit_usdt']:.2f} USDT)"},
        {"Parameter": "Risk-to-Reward / Breakeven", "Value": "1:3 / Disabled"},
        {"Parameter": "Market / Mode", "Value": "Futures / Paper Trading"},
        {"Parameter": "Fixed Strategy", "Value": f"{tc.FIXED_LONG_STRATEGY} LONG + {tc.FIXED_SHORT_STRATEGY} SHORT"},
    ]))

    confirm_start = st.checkbox(
        "I confirm the Trading Configuration above and want to run in PAPER TRADING mode (no live orders).",
        key="cfg_confirm_start",
    )
    b1, b2 = st.columns(2)
    with b1:
        if st.button("Start Paper Bot", type="primary", width="stretch", disabled=bool(s["running"]) or not confirm_start):
            ok, msg = tc.start_paper_bot(candidate_cfg, confirm_start, conn["market_data_ok"])
            if ok:
                st.success(msg)
                st.rerun()
            else:
                st.error(msg)
    with b2:
        if st.button("Stop Bot (Preserve Balance & History)", width="stretch", disabled=not bool(s["running"])):
            ok, msg = tc.stop_paper_bot()
            st.warning(msg)
            st.rerun()


def render_coindcx_connection(s, state, price_errors):
    st.markdown('<h3 class="section-header">CoinDCX Connection — Public Market Data & Read-Only Account Check</h3>', unsafe_allow_html=True)
    cfg = tc.get_trading_config()
    conn = tc.check_coindcx_connection(cfg["pair"])
    cred = tc.credentials_configured()
    auth = st.session_state.get("coindcx_auth_result")

    cred_status = (
        "Configured"
        if cred["both_configured"]
        else ("Partial" if (cred["api_key_configured"] or cred["api_secret_configured"]) else "Not Configured")
    )
    if auth is not None:
        auth_label = auth.get("status", "UNKNOWN")
    elif cred["both_configured"]:
        auth_label = "NOT_TESTED (Ready)"
    else:
        auth_label = "NOT_CONFIGURED"

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Market Data Connection", "CONNECTED" if conn["market_data_ok"] else "ERROR")
    c2.metric("Authenticated CoinDCX Account Connection", auth_label)
    c3.metric("API Credentials Configuration", cred_status)
    c4.metric("Execution Safeguard", "PAPER_ONLY = True | LIVE = DISABLED")

    st.caption(
        "Credentials (`COINDCX_API_KEY`, `COINDCX_API_SECRET`) are loaded via `python-dotenv` from `.env` or environment variables "
        "and are never displayed, returned, or logged."
    )

    b1, b2 = st.columns(2)
    with b1:
        if st.button("Verify Market Data Connection", type="primary", width="stretch"):
            fresh = tc.check_coindcx_connection(cfg["pair"])
            if fresh["market_data_ok"]:
                st.success(f"Market Data Connection CONNECTED for {cfg['pair']}. Latest 1H close: {fresh['last_close']}")
            else:
                st.error(f"Market Data Connection failed or stale: {fresh.get('error')}")
    with b2:
        if st.button("Verify Authenticated CoinDCX Account (Read-Only)", width="stretch"):
            auth_res = tc.check_coindcx_authenticated_connection()
            st.session_state["coindcx_auth_result"] = auth_res
            if auth_res["authenticated_ok"]:
                st.success(f"Authenticated CoinDCX Account Connection SUCCEEDED via {auth_res['endpoint']} (Read-Only).")
            elif auth_res["status"] == "NOT_CONFIGURED":
                st.warning(auth_res["error"])
            else:
                st.error(f"Authenticated CoinDCX Account Connection failed ({auth_res['status']}): {auth_res.get('error')}")

    st.subheader("Connection & Credential Status Breakdown")
    st.table(pd.DataFrame([
        {
            "Component": "Market Data Connection",
            "Status": "CONNECTED" if conn["market_data_ok"] else "ERROR",
            "Details": f"{cfg['pair']} 1H close={conn['last_close']}" if conn["market_data_ok"] else str(conn.get("error")),
        },
        {
            "Component": "Authenticated CoinDCX Account Connection",
            "Status": auth_label,
            "Details": (auth or {}).get("endpoint", "POST /exchange/v1/users/info (read-only, no orders)"),
        },
        {
            "Component": "API Credentials Configuration",
            "Status": cred_status,
            "Details": f"Key configured={cred['api_key_configured']}, Secret configured={cred['api_secret_configured']} (values masked)",
        },
    ]))

    st.divider()
    st.subheader("Read-Only CoinDCX Account Balances (Separate from Paper Capital)")
    st.info(
        f"**Configured Paper-Trading Capital:** {ui.fmt_usd(cfg['paper_capital'])} (Simulated only) | "
        "**Actual CoinDCX Balances below are read-only via `POST /exchange/v1/users/balances` and are NOT stored in `bot.db` or used for live trading.**"
    )
    bal_col1, bal_col2 = st.columns([2, 1])
    with bal_col2:
        show_zero = st.checkbox("Include zero-balance assets", value=False, key="coindcx_show_zero_bal")
    with bal_col1:
        if st.button("Fetch Read-Only CoinDCX Balances", width="stretch"):
            bal_res = tc.fetch_coindcx_balances(include_zero=show_zero)
            st.session_state["coindcx_balances_result"] = bal_res

    bal_state = st.session_state.get("coindcx_balances_result")
    if bal_state is None:
        st.caption("Click 'Fetch Read-Only CoinDCX Balances' to retrieve your current CoinDCX account balances.")
    elif not bal_state.get("ok"):
        st.error(f"Balance retrieval failed ({bal_state.get('status')}): {bal_state.get('error')}")
    elif bal_state.get("status") == "EMPTY_RESPONSE" or not bal_state.get("balances"):
        st.info(
            f"Account Status: `{bal_state.get('status')}` | "
            f"Total Assets Reported: `{bal_state.get('total_assets', 0)}` | "
            f"Non-Zero Assets: `{bal_state.get('non_zero_assets', 0)}`"
        )
    else:
        st.success(
            f"Account Status: `{bal_state['status']}` | "
            f"Assets Shown: `{len(bal_state['balances'])}` / `{bal_state['total_assets']}` "
            f"(Non-Zero: `{bal_state['non_zero_assets']}`)"
        )
        bdf = pd.DataFrame(bal_state["balances"])
        bdf = bdf[["asset", "currency", "available_balance", "locked_balance", "total_balance"]]
        bdf.columns = ["Asset", "Currency", "Available Balance", "Locked Balance", "Total Balance"]
        st.dataframe(bdf, width="stretch", hide_index=True)


def render_backtesting(s):
    active_strat = sreg.get_active_strategy()
    st.markdown('<h3 class="section-header">Backtesting & Stage 46 Benchmark — Genuine CoinDCX Candles</h3>', unsafe_allow_html=True)
    st.caption(
        f"Active Strategy: **{active_strat['name']}** — {active_strat['long_model']} LONG + "
        f"{active_strat['short_model']} SHORT (1:{int(active_strat['rr_ratio'])} RR, Breakeven: {active_strat['breakeven_rule']}). "
        "S1, S2, S3, and S5 have been permanently removed."
    )
    with st.expander("Active Strategy Specification", expanded=False):
        st.dataframe(pd.DataFrame(tc.ACTIVE_STRATEGY_INFO), width="stretch", hide_index=True)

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


def render_strategy_management(s, trades):
    st.markdown('<h3 class="section-header">Strategy Management</h3>', unsafe_allow_html=True)
    strategies = sreg.get_available_strategies()
    active_strat = sreg.get_active_strategy()
    active_id = active_strat["id"]
    open_cnt = sum(1 for t in trades if t.get("status") == "OPEN")
    bot_running = bool(s.get("running"))

    if "pending_strategy_id" not in st.session_state:
        st.session_state["pending_strategy_id"] = active_id
    pending_id = st.session_state["pending_strategy_id"]

    st.info(
        f"**Currently Active Strategy:** **{active_strat['name']}** (`{active_id}`) | "
        f"**Timeframe:** {active_strat['timeframe']} | **LONG:** {active_strat['long_model']} | "
        f"**SHORT:** {active_strat['short_model']} | **Mode:** PAPER_ONLY (Live Disabled)"
    )

    c_gate1, c_gate2 = st.columns(2)
    c_gate1.metric("Bot Execution Status", "RUNNING (Stop to switch)" if bot_running else "STOPPED (Safe to switch)")
    c_gate2.metric("Open Paper Positions", f"{open_cnt} OPEN (0 required to switch)" if open_cnt > 0 else "0 OPEN (Safe to switch)")

    tc_colors = ui.get_colors()
    cols = st.columns(len(strategies))
    for col, strat in zip(cols, strategies):
        sid = strat["id"]
        is_active = sid == active_id
        is_selected = sid == pending_id
        border_color = tc_colors["gold"] if (is_active or is_selected) else tc_colors["border"]
        status_label = "ACTIVE" if is_active else ("SELECTED (PENDING APPLY)" if is_selected else "AVAILABLE")
        badge_bg = "rgba(240,185,11,0.18)" if is_active else ("rgba(59,130,246,0.18)" if is_selected else "rgba(148,163,184,0.12)")
        badge_fg = tc_colors["gold_text"] if is_active else (tc_colors["blue"] if is_selected else tc_colors["muted"])

        with col:
            st.markdown(
                f"""
                <div style="background:{tc_colors['panel']};border:1px solid {border_color};border-radius:10px;padding:16px 18px;margin-bottom:10px;">
                  <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
                    <span style="font-size:1.05rem;font-weight:700;color:{tc_colors['text_strong']};">{strat['name']}</span>
                    <span style="background:{badge_bg};color:{badge_fg};padding:3px 9px;border-radius:6px;font-size:0.75rem;font-weight:700;">{status_label}</span>
                  </div>
                  <div style="color:{tc_colors['text']};font-size:0.86rem;margin-bottom:10px;">{strat['description']}</div>
                  <div style="color:{tc_colors['muted']};font-size:0.82rem;line-height:1.55;">
                    <b>Timeframe:</b> {strat['timeframe']}<br/>
                    <b>LONG Model:</b> {strat['long_model']}<br/>
                    <b>SHORT Model:</b> {strat['short_model']}<br/>
                    <b>Risk/Reward:</b> 1:{int(strat['rr_ratio'])} &nbsp;|&nbsp; <b>Breakeven:</b> {strat['breakeven_rule']}
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            with st.expander(f"View Strategy Details — {strat['name']}", expanded=False):
                st.markdown(strat["details"])
            if st.button(
                "Selected" if is_selected else f"Select {strat['name']}",
                key=f"select_strategy_{sid}",
                disabled=is_selected,
                use_container_width=True,
            ):
                st.session_state["pending_strategy_id"] = sid
                st.rerun()

    if pending_id != active_id:
        pending_strat = next((x for x in strategies if x["id"] == pending_id), None)
        if pending_strat is not None:
            st.warning(
                f"**Confirmation Required:** Switching from **{active_strat['name']}** to **{pending_strat['name']}**. "
                "The bot must be STOPPED and have 0 OPEN positions."
            )
            confirm_switch = st.checkbox(
                f"I confirm switching the active complete strategy to {pending_strat['name']} (PAPER_ONLY).",
                key="confirm_strategy_switch",
            )
            c_apply, c_cancel = st.columns(2)
            if c_apply.button("Apply Changes", key="apply_strategy_switch", type="primary", use_container_width=True):
                ok, msg = sreg.switch_active_strategy(pending_id, confirmed=confirm_switch)
                if ok:
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)
            if c_cancel.button("Cancel Selection", key="cancel_strategy_switch", use_container_width=True):
                st.session_state["pending_strategy_id"] = active_id
                st.rerun()

    st.markdown("#### Strategy Change Audit Log")
    audit = sreg.get_strategy_audit_log()
    if audit:
        st.dataframe(pd.DataFrame(audit), width="stretch", hide_index=True)
    else:
        st.caption("No strategy switches recorded yet. Default strategy (4H Moving Average Strategy) is active.")


SIDEBAR_ICONS = {
    "Overview": "◈",
    "Trading Configuration": "⚙",
    "Strategy Management": "❖",
    "CoinDCX Connection": "⇄",
    "Live Market Data": "◔",
    "Trading Signals": "△",
    "Open Positions": "▤",
    "Trade History": "☰",
    "Performance Analytics": "▤",
    "Risk Management": "⛨",
    "Futures Account": "◈",
    "Backtesting": "◷",
    "System Logs": "▤",
    "Settings": "⚙",
}


def main():
    s, trades, state, prices, price_errors, analytics, risk_summary = _load_context()
    mkt_ok = state.get("last_candle_fetch_ok", "0") == "1" and not price_errors.get(s["pair"])
    conn_label = "CONNECTED" if mkt_ok else "DISCONNECTED"
    conn_cls = "sidebar-pill-green" if mkt_ok else "sidebar-pill-red"

    if "nav_section" not in st.session_state or st.session_state["nav_section"] not in NAV_SECTIONS:
        st.session_state["nav_section"] = NAV_SECTIONS[0]

    with st.sidebar:
        st.markdown(
            """
            <div class="sidebar-brand">
                <div class="sidebar-brand-title">CoinDCX Trading Bot</div>
                <div class="sidebar-brand-sub">Institutional Trading Terminal</div>
            </div>
            <hr class="sidebar-sep" />
            """,
            unsafe_allow_html=True,
        )
        for item in NAV_SECTIONS:
            is_active = st.session_state["nav_section"] == item
            label = f"{SIDEBAR_ICONS.get(item, '•')}\u00A0\u00A0\u00A0{item}"
            if st.button(label, key=f"nav_{item}", type="primary" if is_active else "secondary", width="stretch"):
                st.session_state["nav_section"] = item
                st.rerun()
        nav = st.session_state["nav_section"]
        st.markdown('<hr class="sidebar-sep" />', unsafe_allow_html=True)
        st.markdown(
            f"""
            <div class="sidebar-footer">
                <div class="sidebar-status-row">
                    <span>Execution Mode</span>
                    <span class="sidebar-pill-gold">PAPER TRADING</span>
                </div>
                <div class="sidebar-status-row">
                    <span>Connection</span>
                    <span class="{conn_cls}">● {conn_label}</span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    render_topbar(s, state, price_errors)

    if nav == "Overview":
        render_overview(s, trades, analytics, risk_summary)
    elif nav == "Trading Configuration":
        render_trading_configuration(s, state, price_errors)
    elif nav == "Strategy Management":
        render_strategy_management(s, trades)
    elif nav == "CoinDCX Connection":
        render_coindcx_connection(s, state, price_errors)
    elif nav == "Live Market Data":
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
