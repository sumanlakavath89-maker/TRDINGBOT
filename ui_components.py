"""Reusable UI components, formatting helpers, and Plotly charts for the CoinDCX Paper Terminal."""
import datetime
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

COLORS = {
    "bg": "#0A0E17",
    "panel": "#0F1624",
    "border": "#1E293B",
    "gold": "#F0B90B",
    "green": "#10B981",
    "red": "#EF4444",
    "grey": "#64748B",
    "text": "#E2E8F0",
    "muted": "#94A3B8",
}

TERMINAL_CSS = """
<style>
    .stApp {
        background-color: #0A0E17;
        color: #E2E8F0;
    }
    section[data-testid="stSidebar"] {
        background: linear-gradient(180deg, #070B14 0%, #0B1221 100%);
        border-right: 1px solid rgba(240, 185, 11, 0.18);
    }
    section[data-testid="stSidebar"] > div:first-child {
        padding-top: 1.1rem;
    }
    .sidebar-brand {
        padding: 4px 16px 12px 16px;
        border-left: 3px solid #F0B90B;
        margin-bottom: 10px;
        text-align: left;
    }
    .sidebar-brand-title {
        color: #FFFFFF;
        font-size: 1.05rem;
        font-weight: 700;
        letter-spacing: 0.02em;
        line-height: 1.25;
        margin: 0;
    }
    .sidebar-brand-sub {
        color: #94A3B8;
        font-size: 0.74rem;
        letter-spacing: 0.06em;
        text-transform: uppercase;
        margin-top: 3px;
    }
    .sidebar-sep {
        height: 1px;
        background: linear-gradient(90deg, rgba(240, 185, 11, 0.35), rgba(148, 163, 184, 0.10));
        margin: 10px 0 12px 0;
        border: none;
    }
    section[data-testid="stSidebar"] div[data-testid="stVerticalBlock"] {
        gap: 0.22rem;
    }
    section[data-testid="stSidebar"] div[data-testid="stButton"],
    section[data-testid="stSidebar"] div[data-testid="stButton"] > div {
        width: 100% !important;
    }
    section[data-testid="stSidebar"] div[data-testid="stButton"] button {
        width: 100% !important;
        display: flex !important;
        flex-direction: row !important;
        align-items: center !important;
        justify-content: flex-start !important;
        text-align: left !important;
        border-radius: 8px !important;
        padding: 0.48rem 16px 0.48rem 18px !important;
        min-height: 2.35rem !important;
        font-size: 0.875rem !important;
        letter-spacing: 0.01em;
        transition: background-color 0.16s ease, color 0.16s ease, border-color 0.16s ease;
    }
    section[data-testid="stSidebar"] div[data-testid="stButton"] button > div,
    section[data-testid="stSidebar"] div[data-testid="stButton"] button [data-testid="stMarkdownContainer"] {
        width: 100% !important;
        display: flex !important;
        align-items: center !important;
        justify-content: flex-start !important;
        text-align: left !important;
    }
    section[data-testid="stSidebar"] div[data-testid="stButton"] button p {
        width: 100% !important;
        margin: 0 !important;
        text-align: left !important;
        font-size: 0.875rem !important;
        line-height: 1.3 !important;
    }
    section[data-testid="stSidebar"] div[data-testid="stButton"] button[kind="secondary"] {
        background-color: transparent !important;
        border: 1px solid transparent !important;
        color: #94A3B8 !important;
        font-weight: 500 !important;
    }
    section[data-testid="stSidebar"] div[data-testid="stButton"] button[kind="secondary"]:hover {
        background-color: rgba(255, 255, 255, 0.06) !important;
        border: 1px solid transparent !important;
        color: #F8FAFC !important;
    }
    section[data-testid="stSidebar"] div[data-testid="stButton"] button[kind="primary"] {
        background-color: #1A2336 !important;
        border: 1px solid rgba(240, 185, 11, 0.35) !important;
        color: #FFFFFF !important;
        font-weight: 600 !important;
    }
    section[data-testid="stSidebar"] div[data-testid="stButton"] button[kind="primary"]:hover {
        background-color: #1F2A40 !important;
        border: 1px solid rgba(240, 185, 11, 0.5) !important;
        color: #FFFFFF !important;
    }
    .sidebar-footer {
        background: rgba(15, 22, 36, 0.75);
        border: 1px solid rgba(148, 163, 184, 0.15);
        border-radius: 6px;
        padding: 10px 12px;
        margin-top: 8px;
    }
    .sidebar-status-row {
        display: flex;
        align-items: center;
        justify-content: space-between;
        font-size: 0.76rem;
        color: #CBD5E1;
        margin-bottom: 5px;
    }
    .sidebar-status-row:last-child {
        margin-bottom: 0;
    }
    .sidebar-pill-gold {
        color: #F0B90B;
        font-weight: 700;
        letter-spacing: 0.05em;
    }
    .sidebar-pill-green {
        color: #10B981;
        font-weight: 600;
    }
    .sidebar-pill-red {
        color: #EF4444;
        font-weight: 600;
    }
    div[data-testid="stMetric"] {
        background-color: #0F1624;
        border: 1px solid #1E293B;
        border-radius: 6px;
        padding: 12px 14px;
    }
    div[data-testid="stMetricLabel"] {
        color: #94A3B8;
        font-size: 0.78rem;
        text-transform: uppercase;
        letter-spacing: 0.04em;
    }
    div[data-testid="stMetricValue"] {
        color: #F8FAFC;
        font-size: 1.25rem;
        font-weight: 600;
    }
    .terminal-topbar {
        background-color: #0F1624;
        border: 1px solid #1E293B;
        border-radius: 6px;
        padding: 10px 16px;
        margin-bottom: 14px;
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 12px;
    }
    .badge-paper {
        background-color: rgba(240, 185, 11, 0.15);
        color: #F0B90B;
        border: 1px solid #F0B90B;
        padding: 3px 10px;
        border-radius: 4px;
        font-size: 0.75rem;
        font-weight: 700;
        letter-spacing: 0.06em;
    }
    .badge-green {
        background-color: rgba(16, 185, 129, 0.15);
        color: #10B981;
        border: 1px solid #10B981;
        padding: 3px 10px;
        border-radius: 4px;
        font-size: 0.75rem;
        font-weight: 700;
    }
    .badge-red {
        background-color: rgba(239, 68, 68, 0.15);
        color: #EF4444;
        border: 1px solid #EF4444;
        padding: 3px 10px;
        border-radius: 4px;
        font-size: 0.75rem;
        font-weight: 700;
    }
    .badge-grey {
        background-color: rgba(100, 116, 139, 0.15);
        color: #94A3B8;
        border: 1px solid #64748B;
        padding: 3px 10px;
        border-radius: 4px;
        font-size: 0.75rem;
        font-weight: 700;
    }
    .section-header {
        border-bottom: 1px solid #1E293B;
        padding-bottom: 6px;
        margin-bottom: 14px;
        color: #F8FAFC;
        font-weight: 600;
    }
</style>
"""


def inject_css():
    st.markdown(TERMINAL_CSS, unsafe_allow_html=True)


def fmt_usd(val, signed=False):
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return "Unavailable"
    if signed:
        return f"{val:+,.2f} USDT"
    return f"{val:,.2f} USDT"


def fmt_price(val):
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return "Unavailable"
    v = float(val)
    if v >= 1000:
        return f"{v:,.2f}"
    if v >= 1:
        return f"{v:,.4f}"
    return f"{v:,.6f}"


def fmt_qty(val):
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return "Unavailable"
    return f"{float(val):.6f}"


def fmt_pct(val, signed=False):
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return "Unavailable"
    if val == float("inf"):
        return "∞"
    return f"{val:+.2f}%" if signed else f"{val:.2f}%"


def fmt_ts(ts):
    if not ts or (isinstance(ts, float) and pd.isna(ts)):
        return "Unavailable"
    ts_f = float(ts)
    if ts_f > 1e12:
        ts_f /= 1000.0
    return datetime.datetime.fromtimestamp(ts_f, tz=datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _base_layout(title="", height=340):
    return dict(
        title=dict(text=title, font=dict(color=COLORS["text"], size=14)),
        paper_bgcolor=COLORS["panel"],
        plot_bgcolor=COLORS["bg"],
        font=dict(color=COLORS["muted"], size=11),
        height=height,
        margin=dict(l=45, r=20, t=42, b=35),
        xaxis=dict(gridcolor=COLORS["border"], zerolinecolor=COLORS["border"]),
        yaxis=dict(gridcolor=COLORS["border"], zerolinecolor=COLORS["border"]),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )


def chart_equity_curve(closed_df, starting_capital, title="Account Equity Curve (PAPER)"):
    if closed_df.empty:
        return None
    df = closed_df.sort_values("closed_at").copy()
    df["dt"] = pd.to_datetime(df["closed_at"], unit="s", utc=True)
    df["equity"] = float(starting_capital) + df["pnl"].cumsum()
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=df["dt"],
            y=df["equity"],
            mode="lines+markers",
            name="Equity",
            line=dict(color=COLORS["gold"], width=2),
            marker=dict(size=5),
        )
    )
    fig.update_layout(**_base_layout(title))
    return fig


def chart_daily_pnl(closed_df, title="Daily Realized P&L"):
    if closed_df.empty:
        return None
    df = closed_df.copy()
    df["day"] = pd.to_datetime(df["closed_at"], unit="s", utc=True).dt.strftime("%Y-%m-%d")
    daily = df.groupby("day", as_index=False)["pnl"].sum()
    colors = [COLORS["green"] if v >= 0 else COLORS["red"] for v in daily["pnl"]]
    fig = go.Figure(go.Bar(x=daily["day"], y=daily["pnl"], marker_color=colors, name="Daily P&L"))
    fig.update_layout(**_base_layout(title))
    return fig


def chart_monthly_pnl(closed_df, title="Monthly Performance"):
    if closed_df.empty:
        return None
    df = closed_df.copy()
    df["month"] = pd.to_datetime(df["closed_at"], unit="s", utc=True).dt.strftime("%Y-%m")
    monthly = df.groupby("month", as_index=False)["pnl"].sum()
    colors = [COLORS["green"] if v >= 0 else COLORS["red"] for v in monthly["pnl"]]
    fig = go.Figure(go.Bar(x=monthly["month"], y=monthly["pnl"], marker_color=colors, name="Monthly P&L"))
    fig.update_layout(**_base_layout(title))
    return fig


def chart_win_loss_dist(closed_df, title="Win / Loss Distribution"):
    if closed_df.empty:
        return None
    wins = int((closed_df["pnl"] > 0).sum())
    losses = int((closed_df["pnl"] <= 0).sum())
    fig = go.Figure(
        go.Pie(
            labels=["Winning Trades", "Losing Trades"],
            values=[wins, losses],
            hole=0.55,
            marker=dict(colors=[COLORS["green"], COLORS["red"]]),
        )
    )
    fig.update_layout(**_base_layout(title))
    return fig


def chart_pnl_by_group(closed_df, col, title):
    if closed_df.empty or col not in closed_df.columns:
        return None
    grp = closed_df.groupby(col, as_index=False)["pnl"].sum().sort_values("pnl", ascending=False)
    colors = [COLORS["green"] if v >= 0 else COLORS["red"] for v in grp["pnl"]]
    fig = go.Figure(go.Bar(x=grp[col].astype(str), y=grp["pnl"], marker_color=colors))
    fig.update_layout(**_base_layout(title))
    return fig


def chart_candlesticks(df, pair, interval_label):
    """Plot completed candles + forming candle clearly distinguished, with EMA 20/50/200 & Volume."""
    if df is None or df.empty:
        return None
    fig = make_subplots(
        rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.04, row_heights=[0.74, 0.26]
    )
    completed = df.iloc[:-1] if len(df) > 1 else df
    forming = df.iloc[-1:] if len(df) > 1 else pd.DataFrame()

    fig.add_trace(
        go.Candlestick(
            x=completed["dt"],
            open=completed["open"],
            high=completed["high"],
            low=completed["low"],
            close=completed["close"],
            name="Completed",
            increasing_line_color=COLORS["green"],
            decreasing_line_color=COLORS["red"],
        ),
        row=1,
        col=1,
    )
    if not forming.empty:
        fig.add_trace(
            go.Candlestick(
                x=forming["dt"],
                open=forming["open"],
                high=forming["high"],
                low=forming["low"],
                close=forming["close"],
                name="Forming (Live)",
                increasing_line_color=COLORS["gold"],
                decreasing_line_color=COLORS["gold"],
            ),
            row=1,
            col=1,
        )

    for col, color, label in [
        ("ema20", "#38BDF8", "EMA 20"),
        ("ema50", "#F0B90B", "EMA 50"),
        ("ema200", "#A855F7", "EMA 200"),
    ]:
        if col in df.columns:
            fig.add_trace(
                go.Scatter(x=df["dt"], y=df[col], mode="lines", name=label, line=dict(color=color, width=1.4)),
                row=1,
                col=1,
            )

    vol_colors = [
        COLORS["green"] if c >= o else COLORS["red"] for o, c in zip(df["open"], df["close"])
    ]
    fig.add_trace(
        go.Bar(x=df["dt"], y=df["volume"], name="Volume", marker_color=vol_colors, opacity=0.7),
        row=2,
        col=1,
    )

    layout = _base_layout(f"{pair} — {interval_label} Candles (Completed vs Forming)", height=460)
    layout["xaxis_rangeslider_visible"] = False
    fig.update_layout(**layout)
    fig.update_xaxes(gridcolor=COLORS["border"])
    fig.update_yaxes(gridcolor=COLORS["border"])
    return fig
