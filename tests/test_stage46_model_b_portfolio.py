"""Unit & accounting verification tests for Stage 46 (LONG Model B + Original SHORT)."""
import json
import os
import pandas as pd
import run_stage46_model_b_portfolio as s46


def test_stage46_model_b_long_rules():
    ok = {"adx14": 22.0, "adx_slope_3b": -1.0, "ema20_dist_atr": 1.2, "h4_ema50_200_sep_pct": 3.5}
    assert s46.model_b_long(ok) is True
    assert s46.model_b_long({**ok, "h4_ema50_200_sep_pct": 4.1}) is False
    assert s46.model_b_long({**ok, "ema20_dist_atr": 1.6}) is False
    assert s46.model_b_long({**ok, "adx14": 28.0, "adx_slope_3b": -0.5}) is False


def test_stage46_short_unchanged_and_portfolio_reconciliation():
    out_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "backtest_results", "stage46_long_model_b_plus_short")
    with open(os.path.join(out_dir, "stage46_summary.json")) as f:
        s = json.load(f)
    assert s["short_blocked_by_long"] == []
    comp = pd.read_csv(os.path.join(out_dir, "stage46_comparison.csv")).set_index("experiment")
    a = comp.loc["A_SHORT_Only"]
    b = comp.loc["B_ModelB_LONG_plus_SHORT"]
    assert int(a["short_trades"]) == 27
    assert round(float(a["overall_net_pnl"]), 2) == 1163.66
    assert round(float(b["long_net_pnl"]) + float(b["short_net_pnl"]), 2) == round(float(b["overall_net_pnl"]), 2)
    assert round(float(b["base_fee_est"]) + float(b["gst_18pct_est"]), 2) == round(float(b["total_fee_est"]), 2)
    assert round(float(b["cont_IS_2025_net"]) + float(b["cont_OOS_2026_net"]), 2) == round(float(b["overall_net_pnl"]), 2)
