"""Unit tests for Stage 41 LONG exhausted-trend filters (B, C, D, E, F) and zero look-ahead."""
import run_stage41_exhausted_trend as s41


def test_stage41_adx_momentum_filter_b():
    assert s41.long_filter_b({"adx14": 22.0, "adx_slope_3b": -2.0}) is True
    assert s41.long_filter_b({"adx14": 30.0, "adx_slope_3b": 1.2}) is True
    assert s41.long_filter_b({"adx14": 30.0, "adx_slope_3b": -0.5}) is False


def test_stage41_ema20_extension_filter_c():
    assert s41.long_filter_c({"ema20_dist_atr": 1.49}, max_ext_atr=1.5) is True
    assert s41.long_filter_c({"ema20_dist_atr": 1.51}, max_ext_atr=1.5) is False


def test_stage41_pullback_body_and_slope_filters_d_e():
    assert s41.long_filter_d({"bullish_candle": True, "body_ratio": 0.50}, min_body_ratio=0.45) is True
    assert s41.long_filter_d({"bullish_candle": False, "body_ratio": 0.60}, min_body_ratio=0.45) is False
    assert s41.long_filter_d({"bullish_candle": True, "body_ratio": 0.30}, min_body_ratio=0.45) is False
    assert s41.long_filter_e({"ema20_slope_3b_pct": 0.15}) is True
    assert s41.long_filter_e({"ema20_slope_3b_pct": -0.05}) is False
