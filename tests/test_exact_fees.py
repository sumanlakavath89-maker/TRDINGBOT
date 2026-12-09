"""Tests verifying exact CoinDCX fee calculations, GST, fill records, and missing-data handling."""
import os
import sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db
import accounting
import risk
import backtester
import cost_model as cm


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_bot.db")
    monkeypatch.setattr(db, "DB", test_db)
    db.init()
    return test_db


def test_no_hardcoded_005_default_fallback(temp_db, monkeypatch):
    monkeypatch.delenv("COINDCX_API_KEY", raising=False)
    monkeypatch.delenv("COINDCX_API_SECRET", raising=False)
    s = db.get_settings()
    assert s["fee_pct"] == ""

    with pytest.raises(cm.FeeDataUnavailableError):
        accounting.open_paper_trade(s, "B-BTC_USDT", "futures", "LONG", 50000.0, 49000.0, 0.1, "test")

    with pytest.raises(ValueError):
        risk.position_size(s, 50000.0, atr=500.0, stop_price=49000.0)

    res = backtester.run_backtest("B-BTC_USDT", "futures", "2026-01-01", "2026-01-10", fee_pct=None)
    assert res["ok"] is False
    assert res["cost_data_complete"] is False
    assert "incomplete" in res["error"].lower()


def test_gst_not_double_counted_and_maker_taker_evidence_required():
    # When gst_included=True (e.g. CoinDCX instrument API 0.0236% / 0.059%), do NOT multiply by 1.18 again
    c1 = cm.compute_exact_trade_costs(
        side="LONG", market_type="futures", entry=10000.0, exit_price=10000.0, qty=1.0,
        entry_execution="maker", exit_execution="taker",
        maker_fee_pct=0.0236, taker_fee_pct=0.059, gst_included=True,
        slippage_pct=0.05, funding_rate_pct=0.01, hold_hours=8.0,
    )
    assert c1["entry_fee"] == pytest.approx(2.36)
    assert c1["exit_fee"] == pytest.approx(5.90)
    assert c1["entry_slippage"] == 0.0
    assert c1["exit_slippage"] == pytest.approx(5.0)
    assert c1["funding"] == pytest.approx(1.0)
    assert c1["tds"] == 0.0

    # When gst_included=False (base rates 0.02% / 0.05%), apply 1.18x once -> identical result
    c2 = cm.compute_exact_trade_costs(
        side="LONG", market_type="futures", entry=10000.0, exit_price=10000.0, qty=1.0,
        entry_execution="maker", exit_execution="taker",
        maker_fee_pct=0.02, taker_fee_pct=0.05, gst_included=False,
    )
    assert c2["entry_fee"] == pytest.approx(2.36)
    assert c2["exit_fee"] == pytest.approx(5.90)

    # Missing maker/taker execution evidence raises FeeDataUnavailableError
    with pytest.raises(cm.FeeDataUnavailableError):
        cm.compute_exact_trade_costs(
            side="LONG", market_type="spot", entry=10000.0, exit_price=10100.0, qty=1.0,
            entry_execution=None, exit_execution="taker",
            maker_fee_pct=0.17, taker_fee_pct=0.17, gst_included=False,
        )


def test_execution_fill_fees_and_separate_tds():
    # Actual execution-fill fee records override rate calculations; TDS kept separate
    c = cm.compute_exact_trade_costs(
        side="LONG", market_type="spot", entry=10000.0, exit_price=11000.0, qty=1.0,
        entry_fill_fee=18.50, exit_fill_fee=21.25,
        entry_execution="taker", exit_execution="taker",
        slippage_pct=0.05, tds_pct=1.0,
    )
    assert c["entry_fee"] == pytest.approx(18.50)
    assert c["exit_fee"] == pytest.approx(21.25)
    assert c["total_fees"] == pytest.approx(39.75)
    assert c["entry_fee_source"] == "execution_fill"
    assert c["exit_fee_source"] == "execution_fill"
    assert c["total_slippage"] == pytest.approx(10.50)
    assert c["tds"] == pytest.approx(110.0)  # 1% of 11000 exit notional, separate from fees


def test_authenticated_account_fee_retrieval(monkeypatch):
    class MockResp:
        def raise_for_status(self):
            return None
        def json(self):
            return {"futures_maker_fee": 0.0236, "futures_taker_fee": 0.059, "spot_maker_fee": 0.2006, "spot_taker_fee": 0.2006, "gst_included": True}

    monkeypatch.setattr(cm.requests, "post", lambda *a, **kw: MockResp())
    res = cm.fetch_account_fee_rates("B-BTC_USDT", "futures", api_key="k", api_secret="s")
    assert res["complete"] is True
    assert res["maker_fee_pct"] == pytest.approx(0.0236)
    assert res["taker_fee_pct"] == pytest.approx(0.059)
    assert res["gst_included"] is True
