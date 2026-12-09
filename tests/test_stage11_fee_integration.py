"""Stage 11 — Read-Only Integration Audit Tests for Exact CoinDCX Fee System."""
import os
import sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db
import cost_model as cm
import accounting
import risk
import backtester
import ui_components as ui


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_bot.db")
    monkeypatch.setattr(db, "DB", test_db)
    db.init()
    return test_db


def test_spot_and_futures_account_fee_retrieval_separately(monkeypatch):
    class MockResp:
        def raise_for_status(self):
            return None
        def json(self):
            return {
                "spot_maker_fee": 0.17,
                "spot_taker_fee": 0.17,
                "futures_maker_fee": 0.0236,
                "futures_taker_fee": 0.059,
                "gst_included": True,
            }

    monkeypatch.setattr(cm.requests, "post", lambda *a, **kw: MockResp())

    spot = cm.fetch_account_fee_rates("B-BTC_USDT", "spot", api_key="k", api_secret="s")
    fut = cm.fetch_account_fee_rates("B-BTC_USDT", "futures", api_key="k", api_secret="s")

    assert spot["complete"] is True
    assert spot["maker_fee_pct"] == pytest.approx(0.17)
    assert spot["taker_fee_pct"] == pytest.approx(0.17)

    assert fut["complete"] is True
    assert fut["maker_fee_pct"] == pytest.approx(0.0236)
    assert fut["taker_fee_pct"] == pytest.approx(0.059)


def test_error_and_missing_field_handling(monkeypatch):
    monkeypatch.delenv("COINDCX_API_KEY", raising=False)
    monkeypatch.delenv("COINDCX_API_SECRET", raising=False)

    # 1. Missing credentials
    r_missing = cm.fetch_account_fee_rates("B-BTC_USDT", "futures")
    assert r_missing["complete"] is False
    assert r_missing["source"] == "unavailable"

    # 2. Invalid credentials / HTTP 401
    class Mock401:
        def raise_for_status(self):
            raise cm.requests.HTTPError("401 Unauthorized")

    monkeypatch.setattr(cm.requests, "post", lambda *a, **kw: Mock401())
    r_401 = cm.fetch_account_fee_rates("B-BTC_USDT", "futures", api_key="bad", api_secret="bad")
    assert r_401["complete"] is False
    assert r_401["source"] == "coindcx_account_api_error"

    # 3. Missing fee fields in API response
    class MockIncomplete:
        def raise_for_status(self):
            return None
        def json(self):
            return {"email": "user@example.com"}

    monkeypatch.setattr(cm.requests, "post", lambda *a, **kw: MockIncomplete())
    r_fields = cm.fetch_account_fee_rates("B-BTC_USDT", "spot", api_key="k", api_secret="s")
    assert r_fields["complete"] is False
    assert "did not include" in r_fields["reason"]

    # 4. Unknown execution type
    with pytest.raises(cm.FeeDataUnavailableError):
        cm.compute_exact_trade_costs(
            side="LONG", market_type="futures", entry=1000.0, exit_price=1050.0, qty=1.0,
            entry_execution="unknown_order_type", exit_execution="taker",
            maker_fee_pct=0.0236, taker_fee_pct=0.059, gst_included=True,
        )


def test_consistent_incomplete_fee_handling_across_all_modules(temp_db, monkeypatch):
    monkeypatch.delenv("COINDCX_API_KEY", raising=False)
    monkeypatch.delenv("COINDCX_API_SECRET", raising=False)
    s = db.get_settings()

    # 1. Position sizing blocks
    with pytest.raises(ValueError):
        risk.position_size(s, 50000.0, atr=500.0, stop_price=49000.0)

    # 2. Accounting open/close block
    with pytest.raises(cm.FeeDataUnavailableError):
        accounting.open_paper_trade(s, "B-BTC_USDT", "futures", "LONG", 50000.0, 49000.0, 0.1, "test")

    # 3. Enrich open position & dashboard formatting return None / "Unavailable"
    dummy_open = {
        "id": 1, "market": "B-BTC_USDT", "market_type": "futures", "side": "LONG",
        "entry": 50000.0, "stop": 49000.0, "initial_stop": 49000.0, "qty": 0.1,
        "opened_at": 1700000000.0, "fees": 0.0, "entry_fee": 0.0, "slippage": 0.0,
    }
    enriched = accounting.enrich_open_position(dummy_open, 50500.0, s)
    assert enriched["est_exit_fee"] is None
    assert enriched["unrealized_net"] is None
    assert ui.fmt_usd(enriched["unrealized_net"]) == "Unavailable"

    # 4. Backtester refuses to produce an exact net profitability report
    bt = backtester.run_backtest("B-BTC_USDT", "futures", "2026-01-01", "2026-01-10", fee_pct=None)
    assert bt["ok"] is False
    assert bt["cost_data_complete"] is False
    assert "net_profit" not in bt
