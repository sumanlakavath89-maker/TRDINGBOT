"""Stage 9 Tests — CoinDCX Cost-Model Specification."""
import os
import sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cost_model as cm


def test_coindcx_verified_fee_rates_with_gst():
    fut = cm.COINDCX_SCENARIOS["futures_regular_taker_gst"]
    assert fut.entry_fee_pct() == pytest.approx(0.059)   # 0.05% * 1.18
    assert fut.exit_fee_pct() == pytest.approx(0.059)

    fut_mix = cm.COINDCX_SCENARIOS["futures_regular_maker_entry_taker_exit_gst"]
    assert fut_mix.entry_fee_pct() == pytest.approx(0.0236)  # 0.02% * 1.18
    assert fut_mix.exit_fee_pct() == pytest.approx(0.059)
    assert fut_mix.entry_slip_pct() == 0.0
    assert fut_mix.exit_slip_pct() == 0.05

    spot = cm.COINDCX_SCENARIOS["spot_regular_taker_gst"]
    assert spot.entry_fee_pct() == pytest.approx(0.2006)  # 0.17% * 1.18


def test_direction_signed_funding_long_vs_short():
    fut = cm.COINDCX_SCENARIOS["futures_regular_taker_gst"]
    # Positive funding (+0.01%/8h): LONG pays, SHORT receives
    c_long = cm.compute_trade_costs(fut, "LONG", 10000.0, 10000.0, 1.0, hold_hours=8.0)
    c_short = cm.compute_trade_costs(fut, "SHORT", 10000.0, 10000.0, 1.0, hold_hours=8.0)
    assert c_long["funding"] == pytest.approx(1.0)
    assert c_short["funding"] == pytest.approx(-1.0)
    assert c_long["total_fees"] == pytest.approx(11.80)  # 5.90 + 5.90
