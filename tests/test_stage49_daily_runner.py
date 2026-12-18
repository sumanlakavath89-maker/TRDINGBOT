"""Unit tests for Stage 49 automated daily paper runner."""
import json
import os
import pandas as pd
import stage49_daily_paper_runner as s49


def test_stage49_paper_only_and_skip_when_no_new_candles(tmp_path, monkeypatch):
    assert s49.PAPER_ONLY is True
    # Initialize Stage 49 in-place (or run on current cache)
    r1 = s49.run_daily_cycle(fetch_live=False)
    assert r1["status"] in ("PROCESSED_OK", "SKIPPED_NO_NEW_CANDLES")
    # Second call with no new candles must safely skip without resetting state
    r2 = s49.run_daily_cycle(fetch_live=False)
    assert r2["status"] == "SKIPPED_NO_NEW_CANDLES"


def test_stage49_api_failure_alert(monkeypatch):
    def _boom(*args, **kwargs):
        raise RuntimeError("simulated API timeout")
    monkeypatch.setattr(s49.market_data, "candles", _boom)
    res = s49.run_daily_cycle(fetch_live=True)
    assert res["status"] == "ERROR_API_FAILURE"
    assert res["alerts"][0]["alert_type"] == "ALERT_API_FAILURE"
