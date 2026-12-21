"""Tests for Dark Mode / Light Mode theme palettes, Plotly adaptation, and session-state persistence."""
import os
import sys
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ui_components as ui


def test_theme_palettes_and_css_generation():
    dark = ui.get_colors(ui.THEME_DARK)
    light = ui.get_colors(ui.THEME_LIGHT)

    assert dark["bg"] != light["bg"]
    assert dark["panel"] != light["panel"]
    assert dark["text"] != light["text"]
    assert dark["gold"] == "#F0B90B"
    assert light["gold"] == "#F0B90B"

    css_dark = ui.build_terminal_css(ui.THEME_DARK)
    css_light = ui.build_terminal_css(ui.THEME_LIGHT)
    assert dark["bg"] in css_dark
    assert light["bg"] in css_light
    assert dark["panel"] in css_dark
    assert light["panel"] in css_light


def test_plotly_charts_adapt_to_both_themes():
    scores = {"overall": 75.0, "consistency": 80.0, "risk_reward": 70.0, "win_rate": 60.0, "stop_loss_usage": 90.0}
    bal_df = pd.DataFrame({"dt": pd.date_range("2026-01-01", periods=2, freq="D", tz="UTC"), "balance": [5000.0, 5100.0], "label": ["Start", "T1"]})
    eq_df = pd.DataFrame({"dt": pd.date_range("2026-01-01", periods=2, freq="D", tz="UTC"), "equity": [5000.0, 5120.0], "label": ["Start", "T1"]})

    for theme in (ui.THEME_DARK, ui.THEME_LIGHT):
        c = ui.get_colors(theme)
        radar = ui.chart_performance_radar(scores, theme_name=theme)
        hist = ui.chart_balance_equity_history(bal_df, eq_df, theme_name=theme)
        assert radar.layout.paper_bgcolor == c["panel"]
        assert radar.layout.polar.bgcolor == c["panel_alt"]
        assert hist.layout.paper_bgcolor == c["panel"]
        assert hist.layout.plot_bgcolor == c["bg"]


def test_dashboard_theme_persistence_across_all_tabs():
    from streamlit.testing.v1 import AppTest
    import dashboard

    dash_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dashboard.py")
    at = AppTest.from_file(dash_path, default_timeout=25).run()
    assert not at.exception
    assert at.session_state["ui_theme"] == ui.THEME_DARK

    # Switch to Light Mode via top-right selector
    at.selectbox(key="ui_theme").set_value(ui.THEME_LIGHT).run()
    assert not at.exception
    assert at.session_state["ui_theme"] == ui.THEME_LIGHT

    # Navigate across all 14 tabs and verify Light Mode persists with zero exceptions
    for item in dashboard.NAV_SECTIONS:
        at.sidebar.button(key=f"nav_{item}").click().run()
        assert not at.exception, f"Exception on tab {item} in Light Mode: {at.exception}"
        assert at.session_state["ui_theme"] == ui.THEME_LIGHT

    # Switch back to Dark Mode
    at.selectbox(key="ui_theme").set_value(ui.THEME_DARK).run()
    assert not at.exception
    assert at.session_state["ui_theme"] == ui.THEME_DARK
