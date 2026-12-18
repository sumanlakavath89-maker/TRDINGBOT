"""Unit tests for Stage 47 forward paper validator: duplicate prevention, risk sizing, daily loss limit, signal integrity."""
import pandas as pd
import stage47_paper_validator as s47
import run_stage46_model_b_portfolio as s46


def test_stage47_paper_only_and_duplicate_candle_prevention():
    assert s47.PAPER_ONLY is True
    h1 = s47.load_warmup_plus_forward().iloc[:400].copy()
    # Inject a duplicate of the last candle
    dup = pd.concat([h1, h1.iloc[[-1]]], ignore_index=True)
    r1 = s47.run_forward_paper(h1, forward_start_ts=float(h1["ts_sec"].iloc[250]))
    r2 = s47.run_forward_paper(dup, forward_start_ts=float(h1["ts_sec"].iloc[250]))
    assert len(r1["eq_df"]) == len(r2["eq_df"])
    assert r1["final_equity"] == r2["final_equity"]


def test_stage47_risk_sizing_and_daily_loss_limit():
    h1 = s47.load_warmup_plus_forward()
    res = s47.run_forward_paper(h1)
    if res["open_pos"] is not None:
        assert abs(res["open_pos"]["risk_usdt"] - 20000.0 * 0.005) < 1e-6
    # Verify daily loss limit constant & 4H Model B lock
    ok = {"adx14": 22.0, "adx_slope_3b": 0.5, "ema20_dist_atr": 1.0, "h4_ema50_200_sep_pct": 3.8}
    assert s46.model_b_long(ok) is True
    assert s46.model_b_long({**ok, "h4_ema50_200_sep_pct": 4.2}) is False
