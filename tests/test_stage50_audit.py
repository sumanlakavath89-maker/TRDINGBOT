"""Stage 50 — Isolated Execution Audit Tests (never resets Stage 49 state)."""
import json
import pandas as pd
import stage49_daily_paper_runner as s49


def _isolate_s49(monkeypatch, tmp_path):
    monkeypatch.setattr(s49, "OUT_DIR", str(tmp_path))
    monkeypatch.setattr(s49, "CANDLE_CSV", str(tmp_path / "candles.csv"))
    monkeypatch.setattr(s49, "STATE_JSON", str(tmp_path / "state.json"))
    monkeypatch.setattr(s49, "LOG_JSONL", str(tmp_path / "log.jsonl"))
    monkeypatch.setattr(s49, "ALERTS_CSV", str(tmp_path / "alerts.csv"))


def test_stage50_api_failure_preserves_state_and_alerts(monkeypatch, tmp_path):
    _isolate_s49(monkeypatch, tmp_path)
    state_file = tmp_path / "state.json"
    state_file.write_text(json.dumps({"last_processed_ts": 1797343200.0, "paper_only": True, "closed_trades": 0}))

    def _fail(*args, **kwargs):
        raise ConnectionError("network unreachable")

    monkeypatch.setattr(s49.market_data, "candles", _fail)
    res = s49.run_daily_cycle(fetch_live=True, candles_override=s49.bootstrap_candles())
    assert res["status"] == "ERROR_API_FAILURE"
    assert res["alerts"][0]["alert_type"] == "ALERT_API_FAILURE"
    assert json.loads(state_file.read_text())["last_processed_ts"] == 1797343200.0


def test_stage50_missing_candle_gap_alert_and_dedup(monkeypatch, tmp_path):
    _isolate_s49(monkeypatch, tmp_path)
    base = s49.bootstrap_candles().copy()
    # Drop a forward bar to simulate a 1H missing candle gap, and duplicate the last bar
    drop_idx = len(base) - 10
    gapped = pd.concat([base.drop(index=drop_idx), base.iloc[[-1]]], ignore_index=True)
    res = s49.run_daily_cycle(fetch_live=False, candles_override=gapped)
    assert res["status"] == "PROCESSED_OK"
    alert_types = {a["alert_type"] for a in res["alerts"]}
    assert "ALERT_MISSING_CANDLES" in alert_types
    # Duplicate timestamp was deduplicated cleanly before validation
    assert res["summary"]["data_integrity"]["duplicate_timestamps"] == 0
