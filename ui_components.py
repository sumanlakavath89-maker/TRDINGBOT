"""Reusable UI components, formatting helpers, and Plotly charts for the CoinDCX Paper Terminal."""
import datetime
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

THEME_DARK = "Dark Mode"
THEME_LIGHT = "Light Mode"

THEMES = {
    THEME_DARK: {
        "name": THEME_DARK,
        "bg": "#0A0E17",
        "panel": "#0F1624",
        "panel_alt": "#0B111E",
        "sidebar_bg": "linear-gradient(180deg, #070B14 0%, #0B1221 100%)",
        "sidebar_footer_bg": "rgba(15, 22, 36, 0.75)",
        "border": "#1E293B",
        "gold": "#F0B90B",
        "gold_text": "#F0B90B",
        "green": "#10B981",
        "red": "#EF4444",
        "grey": "#64748B",
        "blue": "#38BDF8",
        "text": "#E2E8F0",
        "text_strong": "#F8FAFC",
        "muted": "#94A3B8",
        "nav_active_bg": "#1A2336",
        "nav_active_hover": "#1F2A40",
        "nav_hover": "rgba(255, 255, 255, 0.06)",
        "nav_active_fg": "#FFFFFF",
        "input_bg": "#0F1624",
        "spike": "#64748B",
        "hover_bg": "#1E293B",
        "hover_fg": "#F8FAFC",
        "polar_fill": "rgba(240, 185, 11, 0.18)",
        "eq_fill": "rgba(240, 185, 11, 0.08)",
    },
    THEME_LIGHT: {
        "name": THEME_LIGHT,
        "bg": "#F8FAFC",
        "panel": "#FFFFFF",
        "panel_alt": "#F1F5F9",
        "sidebar_bg": "linear-gradient(180deg, #FFFFFF 0%, #F1F5F9 100%)",
        "sidebar_footer_bg": "#FFFFFF",
        "border": "#CBD5E1",
        "gold": "#F0B90B",
        "gold_text": "#B45309",
        "green": "#059669",
        "red": "#DC2626",
        "grey": "#64748B",
        "blue": "#0284C7",
        "text": "#0F172A",
        "text_strong": "#0F172A",
        "muted": "#475569",
        "nav_active_bg": "#FEF3C7",
        "nav_active_hover": "#FDE68A",
        "nav_hover": "rgba(15, 23, 42, 0.05)",
        "nav_active_fg": "#0F172A",
        "input_bg": "#FFFFFF",
        "spike": "#94A3B8",
        "hover_bg": "#FFFFFF",
        "hover_fg": "#0F172A",
        "polar_fill": "rgba(240, 185, 11, 0.22)",
        "eq_fill": "rgba(240, 185, 11, 0.12)",
    },
}

COLORS = THEMES[THEME_DARK]


def get_theme_name() -> str:
    try:
        val = st.session_state.get("ui_theme", THEME_DARK)
    except Exception:
        val = THEME_DARK
    return val if val in THEMES else THEME_DARK


def get_colors(theme_name: str | None = None) -> dict:
    name = theme_name if theme_name in THEMES else get_theme_name()
    return THEMES[name]


def build_terminal_css(theme_name: str | None = None) -> str:
    c = get_colors(theme_name)
    is_light = c["name"] == THEME_LIGHT
    alert_bg = "#EFF6FF" if is_light else c["panel"]
    code_bg = "#E2E8F0" if is_light else "#1E293B"
    return f"""
<style>
    .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {{
        background-color: {c['bg']};
        color: {c['text']};
    }}
    header[data-testid="stHeader"] {{
        background-color: {c['bg']} !important;
        color: {c['text']} !important;
    }}
    .stApp p, .stApp span, .stApp label, .stApp li, .stApp h1, .stApp h2, .stApp h3, .stApp h4 {{
        color: {c['text']};
    }}
    [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {{
        color: {c['muted']} !important;
    }}
    code, pre {{
        background-color: {code_bg} !important;
        color: {c['text_strong']} !important;
        border-radius: 4px;
    }}
    section[data-testid="stSidebar"] {{
        background: {c['sidebar_bg']};
        border-right: 1px solid {c['border']};
    }}
    section[data-testid="stSidebar"] > div:first-child {{
        padding-top: 1.1rem;
    }}
    .sidebar-brand {{
        padding: 4px 16px 12px 16px;
        border-left: 3px solid {c['gold']};
        margin-bottom: 10px;
        text-align: left;
    }}
    .sidebar-brand-title {{
        color: {c['text_strong']} !important;
        font-size: 1.05rem;
        font-weight: 700;
        letter-spacing: 0.02em;
        line-height: 1.25;
        margin: 0;
    }}
    .sidebar-brand-sub {{
        color: {c['muted']} !important;
        font-size: 0.74rem;
        letter-spacing: 0.06em;
        text-transform: uppercase;
        margin-top: 3px;
    }}
    .sidebar-sep {{
        height: 1px;
        background: linear-gradient(90deg, rgba(240, 185, 11, 0.45), {c['border']});
        margin: 10px 0 12px 0;
        border: none;
    }}
    section[data-testid="stSidebar"] div[data-testid="stVerticalBlock"] {{
        gap: 0.22rem;
    }}
    section[data-testid="stSidebar"] div[data-testid="stButton"],
    section[data-testid="stSidebar"] div[data-testid="stButton"] > div {{
        width: 100% !important;
    }}
    section[data-testid="stSidebar"] div[data-testid="stButton"] button {{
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
    }}
    section[data-testid="stSidebar"] div[data-testid="stButton"] button > div,
    section[data-testid="stSidebar"] div[data-testid="stButton"] button [data-testid="stMarkdownContainer"] {{
        width: 100% !important;
        display: flex !important;
        align-items: center !important;
        justify-content: flex-start !important;
        text-align: left !important;
    }}
    section[data-testid="stSidebar"] div[data-testid="stButton"] button p {{
        width: 100% !important;
        margin: 0 !important;
        text-align: left !important;
        font-size: 0.875rem !important;
        line-height: 1.3 !important;
    }}
    section[data-testid="stSidebar"] div[data-testid="stButton"] button[kind="secondary"] {{
        background-color: transparent !important;
        border: 1px solid transparent !important;
        color: {c['muted']} !important;
        font-weight: 500 !important;
    }}
    section[data-testid="stSidebar"] div[data-testid="stButton"] button[kind="secondary"] p {{
        color: {c['muted']} !important;
    }}
    section[data-testid="stSidebar"] div[data-testid="stButton"] button[kind="secondary"]:hover {{
        background-color: {c['nav_hover']} !important;
        border: 1px solid transparent !important;
        color: {c['text_strong']} !important;
    }}
    section[data-testid="stSidebar"] div[data-testid="stButton"] button[kind="secondary"]:hover p {{
        color: {c['text_strong']} !important;
    }}
    section[data-testid="stSidebar"] div[data-testid="stButton"] button[kind="primary"] {{
        background-color: {c['nav_active_bg']} !important;
        border: 1px solid rgba(240, 185, 11, 0.45) !important;
        color: {c['nav_active_fg']} !important;
        font-weight: 600 !important;
    }}
    section[data-testid="stSidebar"] div[data-testid="stButton"] button[kind="primary"] p {{
        color: {c['nav_active_fg']} !important;
    }}
    section[data-testid="stSidebar"] div[data-testid="stButton"] button[kind="primary"]:hover {{
        background-color: {c['nav_active_hover']} !important;
        border: 1px solid {c['gold']} !important;
    }}
    /* Main area buttons (Refresh, Stop Bot, Select Strategy, etc.) */
    [data-testid="stMain"] div[data-testid="stButton"] button[kind="secondary"],
    [data-testid="stMain"] div[data-testid="stFormSubmitButton"] button {{
        background-color: {c['panel']} !important;
        color: {c['text_strong']} !important;
        border: 1px solid {c['border']} !important;
    }}
    [data-testid="stMain"] div[data-testid="stButton"] button[kind="secondary"] p,
    [data-testid="stMain"] div[data-testid="stFormSubmitButton"] button p {{
        color: {c['text_strong']} !important;
    }}
    [data-testid="stMain"] div[data-testid="stButton"] button[kind="secondary"]:hover {{
        background-color: {c['panel_alt']} !important;
        border-color: {c['gold']} !important;
    }}
    [data-testid="stMain"] div[data-testid="stButton"] button[kind="primary"] {{
        background-color: {c['gold']} !important;
        color: #0F172A !important;
        border: 1px solid {c['gold']} !important;
        font-weight: 600 !important;
    }}
    [data-testid="stMain"] div[data-testid="stButton"] button[kind="primary"] p {{
        color: #0F172A !important;
    }}
    [data-testid="stMain"] div[data-testid="stButton"] button:disabled {{
        opacity: 0.55 !important;
    }}
    .sidebar-footer {{
        background: {c['sidebar_footer_bg']};
        border: 1px solid {c['border']};
        border-radius: 6px;
        padding: 10px 12px;
        margin-top: 8px;
    }}
    .sidebar-status-row {{
        display: flex;
        align-items: center;
        justify-content: space-between;
        font-size: 0.76rem;
        color: {c['muted']};
        margin-bottom: 5px;
    }}
    .sidebar-status-row:last-child {{
        margin-bottom: 0;
    }}
    .sidebar-pill-gold {{
        color: {c['gold_text']} !important;
        font-weight: 700;
        letter-spacing: 0.05em;
    }}
    .sidebar-pill-green {{
        color: {c['green']} !important;
        font-weight: 600;
    }}
    .sidebar-pill-red {{
        color: {c['red']} !important;
        font-weight: 600;
    }}
    div[data-testid="stMetric"] {{
        background-color: {c['panel']};
        border: 1px solid {c['border']};
        border-radius: 8px;
        padding: 12px 14px;
    }}
    div[data-testid="stMetricLabel"], div[data-testid="stMetricLabel"] p {{
        color: {c['muted']} !important;
        font-size: 0.78rem;
        text-transform: uppercase;
        letter-spacing: 0.04em;
    }}
    div[data-testid="stMetricValue"] {{
        color: {c['text_strong']} !important;
        font-size: 1.25rem;
        font-weight: 600;
    }}
    /* Alerts (st.info, st.warning, st.success, st.error) */
    div[data-testid="stAlert"] {{
        background-color: {alert_bg} !important;
        border: 1px solid {c['border']} !important;
        color: {c['text']} !important;
        border-radius: 8px !important;
    }}
    div[data-testid="stAlert"] p, div[data-testid="stAlert"] span, div[data-testid="stAlert"] strong {{
        color: {c['text_strong']} !important;
    }}
    /* Expanders & Tabs */
    div[data-testid="stExpander"], div[data-testid="stExpander"] details {{
        background-color: {c['panel']} !important;
        border: 1px solid {c['border']} !important;
        border-radius: 8px !important;
    }}
    div[data-testid="stExpander"] summary,
    div[data-testid="stExpander"] summary p,
    div[data-testid="stExpander"] summary span {{
        color: {c['text_strong']} !important;
    }}
    div[data-testid="stExpander"] summary svg {{
        fill: {c['text_strong']} !important;
    }}
    button[data-baseweb="tab"] {{
        color: {c['muted']} !important;
        background-color: transparent !important;
    }}
    button[data-baseweb="tab"][aria-selected="true"] {{
        color: {c['text_strong']} !important;
        border-bottom-color: {c['gold']} !important;
    }}
    /* Inputs, Selectboxes, and Dropdown Menus */
    div[data-baseweb="select"] > div,
    div[data-baseweb="input"] > div,
    div[data-baseweb="base-input"] > input,
    input,
    textarea {{
        background-color: {c['input_bg']} !important;
        color: {c['text_strong']} !important;
        border-color: {c['border']} !important;
    }}
    div[data-baseweb="select"] span,
    div[data-baseweb="select"] svg {{
        color: {c['text_strong']} !important;
        fill: {c['text_strong']} !important;
    }}
    div[data-baseweb="popover"],
    div[data-baseweb="popover"] > div,
    ul[role="listbox"],
    li[role="option"] {{
        background-color: {c['panel']} !important;
        color: {c['text_strong']} !important;
    }}
    li[role="option"]:hover,
    li[role="option"][aria-selected="true"] {{
        background-color: {c['panel_alt']} !important;
        color: {c['text_strong']} !important;
    }}
    /* Dataframes & Markdown tables */
    div[data-testid="stDataFrame"],
    div[data-testid="stTable"],
    table {{
        background-color: {c['panel']} !important;
        color: {c['text']} !important;
        border: 1px solid {c['border']} !important;
        border-radius: 6px;
    }}
    th, td {{
        background-color: {c['panel']} !important;
        color: {c['text']} !important;
        border-color: {c['border']} !important;
    }}
    .terminal-topbar {{
        background-color: {c['panel']};
        border: 1px solid {c['border']};
        border-radius: 8px;
        padding: 10px 16px;
        margin-bottom: 14px;
        display: flex;
        flex-wrap: wrap;
        align-items: center;
        justify-content: space-between;
        gap: 12px;
    }}
    .badge-paper {{
        background-color: rgba(240, 185, 11, 0.16);
        color: {c['gold_text']} !important;
        border: 1px solid {c['gold']};
        padding: 3px 10px;
        border-radius: 4px;
        font-size: 0.75rem;
        font-weight: 700;
        letter-spacing: 0.06em;
    }}
    .badge-green {{
        background-color: rgba(16, 185, 129, 0.15);
        color: {c['green']} !important;
        border: 1px solid {c['green']};
        padding: 3px 10px;
        border-radius: 4px;
        font-size: 0.75rem;
        font-weight: 700;
    }}
    .badge-red {{
        background-color: rgba(239, 68, 68, 0.15);
        color: {c['red']} !important;
        border: 1px solid {c['red']};
        padding: 3px 10px;
        border-radius: 4px;
        font-size: 0.75rem;
        font-weight: 700;
    }}
    .badge-grey {{
        background-color: rgba(100, 116, 139, 0.15);
        color: {c['muted']} !important;
        border: 1px solid {c['grey']};
        padding: 3px 10px;
        border-radius: 4px;
        font-size: 0.75rem;
        font-weight: 700;
    }}
    .section-header {{
        border-bottom: 1px solid {c['border']};
        padding-bottom: 6px;
        margin-bottom: 14px;
        color: {c['text_strong']} !important;
        font-weight: 600;
    }}
</style>
"""


def inject_css(theme_name: str | None = None):
    st.markdown(build_terminal_css(theme_name), unsafe_allow_html=True)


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


def _base_layout(title="", height=340, theme_name=None):
    c = get_colors(theme_name)
    return dict(
        title=dict(text=title, font=dict(color=c["text_strong"], size=14)),
        paper_bgcolor=c["panel"],
        plot_bgcolor=c["bg"],
        font=dict(color=c["muted"], size=11),
        height=height,
        margin=dict(l=45, r=20, t=42, b=35),
        xaxis=dict(gridcolor=c["border"], zerolinecolor=c["border"]),
        yaxis=dict(gridcolor=c["border"], zerolinecolor=c["border"]),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1, font=dict(color=c["text"])),
        hoverlabel=dict(bgcolor=c["hover_bg"], bordercolor=c["border"], font=dict(color=c["hover_fg"])),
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


def chart_overview_live_trading(
    df,
    pair,
    interval_label,
    strategy_name,
    open_positions=None,
    recent_closed=None,
    current_price=None,
):
    """Interactive Overview live candlestick + volume chart with actual trade levels and markers."""
    if df is None or df.empty:
        return None

    open_positions = open_positions or []
    recent_closed = recent_closed or []

    fig = make_subplots(
        rows=2,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.04,
        row_heights=[0.76, 0.24],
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
                go.Scatter(
                    x=df["dt"],
                    y=df[col],
                    mode="lines",
                    name=label,
                    line=dict(color=color, width=1.2),
                    opacity=0.8,
                ),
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

    x_min = pd.to_datetime(df["dt"].iloc[0], utc=True)
    x_max = pd.to_datetime(df["dt"].iloc[-1], utc=True)

    def _add_price_line(y_val, color, text, dash="solid", width=1.5):
        if y_val is None or pd.isna(y_val):
            return
        yv = float(y_val)
        fig.add_hline(
            y=yv,
            line_color=color,
            line_dash=dash,
            line_width=width,
            annotation_text=f" {text}: {fmt_price(yv)} ",
            annotation_position="right",
            annotation_font=dict(color="#F8FAFC", size=11),
            annotation_bgcolor=color,
            row=1,
            col=1,
        )

    # Current market price line
    live_px = float(current_price) if current_price is not None else float(df["close"].iloc[-1])
    _add_price_line(live_px, "#64748B", "Market", dash="dot", width=1.2)

    # Open position levels & entry markers (actual DB records only)
    for idx, pos in enumerate(open_positions):
        side = str(pos.get("side", "")).upper()
        entry = pos.get("entry")
        stop = pos.get("stop")
        tp = pos.get("take_profit")
        init_stop = pos.get("initial_stop")
        opened_at = pos.get("opened_at")
        tag = f"#{pos.get('id', idx + 1)} {side}"

        _add_price_line(entry, "#3B82F6", f"Entry ({tag})", dash="solid", width=1.6)
        be_active = (
            entry is not None
            and stop is not None
            and abs(float(stop) - float(entry)) < 1e-9
            and (init_stop is None or abs(float(init_stop) - float(entry)) > 1e-9)
        )
        if be_active:
            _add_price_line(stop, COLORS["gold"], f"BE ({tag})", dash="dash", width=1.6)
        else:
            _add_price_line(stop, COLORS["red"], f"SL ({tag})", dash="dash", width=1.5)
        _add_price_line(tp, COLORS["green"], f"TP ({tag})", dash="dash", width=1.5)

        if opened_at is not None and entry is not None:
            odt = pd.to_datetime(float(opened_at), unit="s", utc=True)
            marker_dt = min(max(odt, x_min), x_max)
            is_long = side == "LONG"
            fig.add_trace(
                go.Scatter(
                    x=[marker_dt],
                    y=[float(entry)],
                    mode="markers+text",
                    name=f"Entry {tag}",
                    text=[side],
                    textposition="top center" if is_long else "bottom center",
                    textfont=dict(color="#3B82F6", size=11),
                    marker=dict(
                        symbol="triangle-up" if is_long else "triangle-down",
                        size=12,
                        color="#3B82F6",
                        line=dict(color="#F8FAFC", width=1),
                    ),
                    hovertemplate=f"Entry {tag}<br>Price: {fmt_price(entry)}<br>Time: %{{x}}<extra></extra>",
                ),
                row=1,
                col=1,
            )

    # Optional most recent completed trade markers (within visible window)
    for t in recent_closed:
        side = str(t.get("side", "")).upper()
        entry = t.get("entry")
        exit_px = t.get("exit")
        opened_at = t.get("opened_at")
        closed_at = t.get("closed_at")
        pnl = float(t.get("pnl") or 0.0)
        if opened_at is not None and entry is not None:
            odt = pd.to_datetime(float(opened_at), unit="s", utc=True)
            if odt >= x_min:
                fig.add_trace(
                    go.Scatter(
                        x=[odt],
                        y=[float(entry)],
                        mode="markers",
                        name=f"Last Closed Entry ({side})",
                        marker=dict(
                            symbol="triangle-up" if side == "LONG" else "triangle-down",
                            size=9,
                            color="#60A5FA",
                            opacity=0.85,
                        ),
                        hovertemplate=f"Closed #{t.get('id')} {side} Entry<br>Price: {fmt_price(entry)}<br>Time: %{{x}}<extra></extra>",
                    ),
                    row=1,
                    col=1,
                )
        if closed_at is not None and exit_px is not None:
            cdt = pd.to_datetime(float(closed_at), unit="s", utc=True)
            if cdt >= x_min:
                ex_color = COLORS["green"] if pnl > 0 else COLORS["red"]
                fig.add_trace(
                    go.Scatter(
                        x=[cdt],
                        y=[float(exit_px)],
                        mode="markers+text",
                        name=f"Last Exit ({t.get('reason', 'closed')})",
                        text=["EXIT"],
                        textposition="top center",
                        textfont=dict(color=ex_color, size=10),
                        marker=dict(
                            symbol="x",
                            size=10,
                            color=ex_color,
                            line=dict(color="#F8FAFC", width=1),
                        ),
                        hovertemplate=(
                            f"Closed #{t.get('id')} Exit ({t.get('reason', '')})<br>"
                            f"Price: {fmt_price(exit_px)}<br>Net P&L: {fmt_usd(pnl, signed=True)}<br>Time: %{{x}}<extra></extra>"
                        ),
                    ),
                    row=1,
                    col=1,
                )

    c = get_colors()
    layout = _base_layout(f"{pair} — {interval_label} Live Chart ({strategy_name})", height=520)
    layout["xaxis_rangeslider_visible"] = False
    layout["hovermode"] = "x unified"
    layout["dragmode"] = "zoom"
    layout["margin"] = dict(l=20, r=125, t=48, b=36)
    fig.update_layout(**layout)
    fig.update_xaxes(
        gridcolor=c["border"],
        showspikes=True,
        spikemode="across",
        spikesnap="cursor",
        spikethickness=1,
        spikecolor=c["spike"],
    )
    fig.update_yaxes(
        gridcolor=c["border"],
        side="right",
        showspikes=True,
        spikemode="across",
        spikesnap="cursor",
        spikethickness=1,
        spikecolor=c["spike"],
    )
    return fig


def chart_performance_radar(scores, theme_name=None):
    """FundingPips-style Trading Performance Score radar/spider chart."""
    c = get_colors(theme_name)
    cats = ["Consistency", "Risk/Reward", "Win Rate", "Stop-Loss Usage"]
    vals = [
        float(scores.get("consistency", 0.0)),
        float(scores.get("risk_reward", 0.0)),
        float(scores.get("win_rate", 0.0)),
        float(scores.get("stop_loss_usage", 0.0)),
    ]
    cats_closed = cats + [cats[0]]
    vals_closed = vals + [vals[0]]

    fig = go.Figure(
        go.Scatterpolar(
            r=vals_closed,
            theta=cats_closed,
            fill="toself",
            fillcolor=c["polar_fill"],
            line=dict(color=c["gold"], width=2.2),
            marker=dict(color=c["gold"], size=6),
            name="Score",
            hovertemplate="%{theta}: %{r:.1f}/100<extra></extra>",
        )
    )
    layout = _base_layout(f"Trading Performance Score — {scores.get('overall', 0.0):.1f} / 100", height=320, theme_name=theme_name)
    layout["margin"] = dict(l=55, r=55, t=48, b=36)
    layout["polar"] = dict(
        bgcolor=c["panel_alt"],
        radialaxis=dict(visible=True, range=[0, 100], gridcolor=c["border"], tickfont=dict(color=c["muted"], size=10)),
        angularaxis=dict(gridcolor=c["border"], tickfont=dict(color=c["text"], size=11)),
    )
    layout["showlegend"] = False
    fig.update_layout(**layout)
    return fig


def chart_balance_equity_history(bal_df, eq_df, theme_name=None):
    """FundingPips-style Account Balance (realized) vs Equity (compounded/MTM) history chart."""
    c = get_colors(theme_name)
    fig = go.Figure()
    if bal_df is not None and not bal_df.empty:
        fig.add_trace(
            go.Scatter(
                x=bal_df["dt"],
                y=bal_df["balance"],
                mode="lines+markers",
                name="Account Balance (Realized)",
                line=dict(color=c["blue"], width=2.2, shape="hv"),
                marker=dict(size=5, color=c["blue"]),
                customdata=bal_df["label"],
                hovertemplate="%{customdata}<br>Time: %{x}<br>Balance: %{y:,.2f} USDT<extra></extra>",
            )
        )
    if eq_df is not None and not eq_df.empty:
        fig.add_trace(
            go.Scatter(
                x=eq_df["dt"],
                y=eq_df["equity"],
                mode="lines+markers",
                name="Account Equity (Compounded / MTM)",
                line=dict(color=c["gold"], width=2.4),
                marker=dict(size=6, color=c["gold"]),
                fill="tozeroy",
                fillcolor=c["eq_fill"],
                customdata=eq_df["label"],
                hovertemplate="%{customdata}<br>Time: %{x}<br>Equity: %{y:,.2f} USDT<extra></extra>",
            )
        )

    layout = _base_layout("Account Balance & Equity History (USDT)", height=380, theme_name=theme_name)
    layout["hovermode"] = "x unified"
    layout["dragmode"] = "zoom"
    layout["yaxis_title"] = "Account Value (USDT)"
    layout["xaxis_title"] = "Date (UTC)"
    fig.update_layout(**layout)
    fig.update_xaxes(gridcolor=c["border"], showspikes=True, spikemode="across", spikecolor=c["spike"])
    fig.update_yaxes(gridcolor=c["border"], side="right", showspikes=True, spikemode="across", spikecolor=c["spike"])
    return fig
