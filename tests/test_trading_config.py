"""Tests for Trading Configuration, Fixed Strategy Lock, Risk Sizing, and Start/Stop Safety."""
import os
import sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db
import trading_config as tc


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_tc.db")
    monkeypatch.setattr(db, "DB", test_db)
    db.init()
    return test_db


def test_defaults_and_paper_only_enforcement(temp_db):
    assert tc.PAPER_ONLY is True
    assert tc.LIVE_EXECUTION_ENABLED is False
    cfg = tc.get_trading_config()
    assert cfg["paper_capital"] == 10000.0
    assert cfg["risk_pct"] == 0.5
    assert cfg["rr_ratio"] == 3.0
    assert cfg["daily_loss_pct"] == 5.0
    assert cfg["market_type"] == "futures"
    assert cfg["execution_mode"] == "Paper Trading"
    assert cfg["long_strategy"] == "Model B"
    assert cfg["short_strategy"] == "Original S4.4"
    assert cfg["breakeven_enabled"] is False


def test_reject_unsupported_strategies():
    ok, errs = tc.validate_strategy_selection("Stage 18 Breakout", "Original S4.4")
    assert not ok
    assert any("Model B" in e for e in errs)

    ok2, errs2 = tc.validate_strategy_selection("Model B", "Stage 19 SHORT")
    assert not ok2
    assert any("Original S4.4" in e for e in errs2)

    ok3, errs3 = tc.validate_strategy_selection("Model B", "Original S4.4")
    assert ok3 and errs3 == []


def test_validation_rejects_invalid_config():
    bad = dict(tc.TRADING_CONFIG_DEFAULTS)
    bad["paper_capital"] = -100.0
    bad["risk_pct"] = 12.0
    bad["rr_ratio"] = 2.0
    bad["daily_loss_pct"] = 50.0
    bad["market_type"] = "spot"
    bad["execution_mode"] = "Live Trading"
    bad["breakeven_enabled"] = True

    ok, errs = tc.validate_trading_config(bad)
    assert not ok
    assert len(errs) >= 6


def test_planned_risk_and_sizing_includes_charges():
    cfg = dict(tc.TRADING_CONFIG_DEFAULTS)
    res = tc.calculate_planned_risk_and_sizing(cfg, entry_price=100000.0, stop_price=98500.0, expected_funding_intervals=1)
    assert res["ok"] is True
    assert res["planned_risk_usdt"] == 50.0
    assert res["daily_loss_limit_usdt"] == 500.0
    assert res["est_fees_usdt"] > 0
    assert res["est_slippage_usdt"] > 0
    assert res["est_funding_usdt"] > 0
    assert res["total_estimated_risk_usdt"] <= res["planned_risk_usdt"] + 0.01


def test_save_does_not_autostart_and_persists(temp_db):
    cfg = dict(tc.TRADING_CONFIG_DEFAULTS)
    cfg["paper_capital"] = 15000.0
    cfg["risk_pct"] = 0.75
    ok, errs = tc.save_trading_config(cfg)
    assert ok and errs == []
    assert db.get_settings()["running"] == 0

    loaded = tc.get_trading_config()
    assert loaded["paper_capital"] == 15000.0
    assert loaded["risk_pct"] == 0.75


def test_start_confirmation_and_stop_preserves_history(temp_db):
    cfg = dict(tc.TRADING_CONFIG_DEFAULTS)

    # Must fail without explicit confirmation
    ok1, msg1 = tc.start_paper_bot(cfg, confirmed=False, market_connected=True)
    assert not ok1 and "confirmation" in msg1.lower()
    assert db.get_settings()["running"] == 0

    # Must fail if CoinDCX market data is unavailable
    ok2, msg2 = tc.start_paper_bot(cfg, confirmed=True, market_connected=False)
    assert not ok2 and "unavailable" in msg2.lower()
    assert db.get_settings()["running"] == 0

    # Succeeds when confirmed + market connected
    ok3, msg3 = tc.start_paper_bot(cfg, confirmed=True, market_connected=True)
    assert ok3 and db.get_settings()["running"] == 1

    # Insert a paper trade and verify stop_paper_bot preserves it
    with db.conn() as c:
        c.execute(
            "INSERT INTO trades (opened_at, market, market_type, side, entry, stop, qty, status) "
            "VALUES (1700000000, 'B-BTC_USDT', 'futures', 'LONG', 90000.0, 88500.0, 0.01, 'CLOSED')"
        )

    ok4, _ = tc.stop_paper_bot()
    assert ok4 and db.get_settings()["running"] == 0
    assert len(db.get_trades()) == 1
    assert tc.get_trading_config()["paper_capital"] == 10000.0


def test_coindcx_connection_failure_handling(monkeypatch):
    def _boom(*args, **kwargs):
        raise RuntimeError("CoinDCX timeout")

    monkeypatch.setattr(tc.market_data, "candles", _boom)
    conn = tc.check_coindcx_connection("B-BTC_USDT")
    assert conn["market_data_ok"] is False
    assert conn["paper_only"] is True
    assert conn["live_execution_enabled"] is False
    assert "CoinDCX timeout" in conn["error"]


def test_gitignore_covers_env_and_credentials_detection(monkeypatch):
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, ".gitignore"), "r", encoding="utf-8") as f:
        lines = [ln.strip() for ln in f.readlines()]
    assert ".env" in lines

    monkeypatch.setenv("COINDCX_API_KEY", "")
    monkeypatch.setenv("COINDCX_API_SECRET", "")
    cred_empty = tc.credentials_configured()
    assert cred_empty["both_configured"] is False

    monkeypatch.setenv("COINDCX_API_KEY", "dummy_key_val")
    monkeypatch.setenv("COINDCX_API_SECRET", "dummy_secret_val")
    cred_ok = tc.credentials_configured()
    assert cred_ok["api_key_configured"] is True
    assert cred_ok["api_secret_configured"] is True
    assert cred_ok["both_configured"] is True


def test_authenticated_connection_readonly_and_masking(monkeypatch):
    monkeypatch.setenv("COINDCX_API_KEY", "")
    monkeypatch.setenv("COINDCX_API_SECRET", "")
    res_missing = tc.check_coindcx_authenticated_connection()
    assert res_missing["configured"] is False
    assert res_missing["authenticated_ok"] is False
    assert res_missing["status"] == "NOT_CONFIGURED"
    assert res_missing["paper_only"] is True
    assert res_missing["live_execution_enabled"] is False

    monkeypatch.setenv("COINDCX_API_KEY", "test_key_123")
    monkeypatch.setenv("COINDCX_API_SECRET", "test_secret_456")

    captured = {}

    class _FakeResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {"coindcx_id": "masked"}

    def _fake_post(url, data=None, headers=None, timeout=None):
        captured["url"] = url
        captured["headers"] = headers
        return _FakeResp()

    monkeypatch.setattr(tc.requests, "post", _fake_post)
    res_ok = tc.check_coindcx_authenticated_connection()
    assert res_ok["configured"] is True
    assert res_ok["authenticated_ok"] is True
    assert res_ok["status"] == "CONNECTED"
    assert captured["url"] == "https://api.coindcx.com/exchange/v1/users/info"
    assert "X-AUTH-APIKEY" in captured["headers"] and "X-AUTH-SIGNATURE" in captured["headers"]

    def _fake_fail(*args, **kwargs):
        raise RuntimeError("Error with test_key_123 and test_secret_456")

    monkeypatch.setattr(tc.requests, "post", _fake_fail)
    res_err = tc.check_coindcx_authenticated_connection()
    assert res_err["authenticated_ok"] is False
    assert res_err["status"] == "AUTH_ERROR"
    assert "test_key_123" not in res_err["error"]
    assert "test_secret_456" not in res_err["error"]


def test_fetch_coindcx_balances_mocked_and_error_handling(temp_db, monkeypatch):
    # 1. Missing credentials
    monkeypatch.setenv("COINDCX_API_KEY", "")
    monkeypatch.setenv("COINDCX_API_SECRET", "")
    res_missing = tc.fetch_coindcx_balances()
    assert res_missing["ok"] is False
    assert res_missing["status"] == "NOT_CONFIGURED"
    assert res_missing["balances"] == []

    monkeypatch.setenv("COINDCX_API_KEY", "mock_key_abc")
    monkeypatch.setenv("COINDCX_API_SECRET", "mock_secret_xyz")

    # 2. Valid balances list
    class _FakeBalResp:
        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    captured = {}

    def _post_valid(url, data=None, headers=None, timeout=None):
        captured["url"] = url
        captured["headers"] = headers
        return _FakeBalResp([
            {"currency": "USDT", "balance": "125.5", "locked_balance": "10.0"},
            {"currency": "BTC", "balance": "0.0", "locked_balance": "0.0"},
            {"currency": "INR", "balance": "500.0", "locked_balance": "0.0"},
        ])

    monkeypatch.setattr(tc.requests, "post", _post_valid)
    res_ok = tc.fetch_coindcx_balances(include_zero=False)
    assert res_ok["ok"] is True
    assert res_ok["status"] == "CONNECTED"
    assert res_ok["endpoint"] == "POST /exchange/v1/users/balances"
    assert captured["url"] == "https://api.coindcx.com/exchange/v1/users/balances"
    assert res_ok["total_assets"] == 3
    assert res_ok["non_zero_assets"] == 2
    assert len(res_ok["balances"]) == 2
    assert res_ok["balances"][0]["currency"] == "INR"
    assert res_ok["balances"][1]["currency"] == "USDT"
    assert res_ok["balances"][1]["available_balance"] == 125.5
    assert res_ok["balances"][1]["locked_balance"] == 10.0
    assert res_ok["balances"][1]["total_balance"] == 135.5
    assert res_ok["paper_only"] is True
    assert res_ok["live_execution_enabled"] is False

    res_all = tc.fetch_coindcx_balances(include_zero=True)
    assert len(res_all["balances"]) == 3

    # Verify DB was NOT modified by balance retrieval
    assert len(db.get_trades()) == 0
    assert tc.get_trading_config()["paper_capital"] == 10000.0

    # 3. Empty response
    monkeypatch.setattr(tc.requests, "post", lambda *a, **kw: _FakeBalResp([]))
    res_empty = tc.fetch_coindcx_balances()
    assert res_empty["ok"] is True
    assert res_empty["status"] == "EMPTY_RESPONSE"
    assert res_empty["balances"] == []

    # 4. Malformed non-list response
    monkeypatch.setattr(tc.requests, "post", lambda *a, **kw: _FakeBalResp({"unexpected": 1}))
    res_mal = tc.fetch_coindcx_balances()
    assert res_mal["ok"] is False
    assert res_mal["status"] == "MALFORMED_RESPONSE"

    # 5. Malformed numeric field
    monkeypatch.setattr(
        tc.requests,
        "post",
        lambda *a, **kw: _FakeBalResp([{"currency": "USDT", "balance": "not_a_number", "locked_balance": "0"}]),
    )
    res_num = tc.fetch_coindcx_balances()
    assert res_num["ok"] is False
    assert res_num["status"] == "MALFORMED_RESPONSE"

    # 6. Network / auth error masks key & secret
    def _post_err(*a, **kw):
        raise RuntimeError("401 Unauthorized for mock_key_abc / mock_secret_xyz")

    monkeypatch.setattr(tc.requests, "post", _post_err)
    res_err2 = tc.fetch_coindcx_balances()
    assert res_err2["ok"] is False
    assert res_err2["status"] == "AUTH_ERROR"
    assert "mock_key_abc" not in res_err2["error"]
    assert "mock_secret_xyz" not in res_err2["error"]
