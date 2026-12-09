"""Stage 13 Tests — Actual CoinDCX Trade-Fee Reconciliation (CSV, duplicates, partials, currencies, missing)."""
import os
import sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db
import accounting
import fee_reconciliation as fr


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    test_db = str(tmp_path / "test_bot.db")
    monkeypatch.setattr(db, "DB", test_db)
    db.init()
    db.set_setting("fee_pct", 0.059)
    return test_db


def test_csv_parsing_duplicates_partial_fills_and_fee_currencies(tmp_path):
    csv_path = tmp_path / "coindcx_fills.csv"
    csv_path.write_text(
        "trade_id,order_id,symbol,market_type,side,leg,price,quantity,timestamp,is_maker,fee_amount,fee_currency,gst,tds,funding\n"
        "f1,ord_entry_1,B-BTC_USDT,futures,LONG,ENTRY,50000,0.05,1700000000,false,1.475,USDT,0.225,0,0\n"
        "f2,ord_entry_1,B-BTC_USDT,futures,LONG,ENTRY,50010,0.05,1700000005,false,1.4753,USDT,0.225,0,0\n"
        "f2,ord_entry_1,B-BTC_USDT,futures,LONG,ENTRY,50010,0.05,1700000005,false,1.4753,USDT,0.225,0,0\n"  # duplicate
        "f3,ord_exit_1,B-BTC_USDT,futures,SHORT,EXIT,51000,0.10,1700028800,true,100.5,INR,15.33,51.0,0.50\n"
    )
    parsed = fr.parse_coindcx_trade_csv(str(csv_path))
    assert parsed["status"] == "COMPLETE"
    assert parsed["duplicate_fills_removed"] == 1
    assert len(parsed["fills"]) == 3

    orders = fr.aggregate_partial_fills(parsed["fills"])
    assert len(orders) == 2
    entry_ord = next(o for o in orders if o["order_id"] == "ord_entry_1")
    assert entry_ord["fill_count"] == 2
    assert entry_ord["total_qty"] == pytest.approx(0.10)
    assert entry_ord["fees_by_currency"]["USDT"] == pytest.approx(2.9503)

    exit_ord = next(o for o in orders if o["order_id"] == "ord_exit_1")
    assert exit_ord["fees_by_currency"]["INR"] == pytest.approx(100.5)
    assert exit_ord["tds"] == pytest.approx(51.0)


def test_missing_fee_records_report_incomplete(tmp_path):
    csv_path = tmp_path / "missing_fees.csv"
    csv_path.write_text(
        "trade_id,order_id,symbol,market_type,side,leg,price,quantity,timestamp,is_maker,fee_amount,fee_currency\n"
        "f1,ord_1,B-ETH_USDT,spot,LONG,ENTRY,2000,1.0,1700000000,true,,USDT\n"
    )
    parsed = fr.parse_coindcx_trade_csv(str(csv_path), default_market_type="spot")
    assert parsed["status"] == "INCOMPLETE"
    assert parsed["missing_fee_records"] == 1

    rec = fr.reconcile_fills_with_db(parsed["fills"], db_trades=[])
    assert rec["status"] == "INCOMPLETE"
    assert rec["missing_fee_records"] == 1


def test_reconciliation_against_bot_db_and_discrepancies(temp_db, tmp_path):
    s = db.get_settings()
    tid = accounting.open_paper_trade(s, "B-BTC_USDT", "futures", "LONG", 50000.0, 49000.0, 0.1, "test")
    t = db.get_trade_by_id(tid)
    accounting.close_paper_trade(s, t, 51000.0, "take_profit")
    db_trade = db.get_trade_by_id(tid)

    csv_path = tmp_path / "reconcile.csv"
    csv_path.write_text(
        "trade_id,order_id,symbol,market_type,side,leg,price,quantity,timestamp,is_maker,fee_amount,fee_currency,tds,gst,funding\n"
        f"f1,ord_e,B-BTC_USDT,futures,LONG,ENTRY,50000,0.1,{db_trade['opened_at']},false,3.00,USDT,0,0.45,0\n"
        f"f2,ord_x,B-BTC_USDT,futures,SHORT,EXIT,51000,0.1,{db_trade['closed_at']},false,3.10,USDT,0,0.47,0.20\n"
    )
    parsed = fr.parse_coindcx_trade_csv(str(csv_path))
    rec = fr.reconcile_fills_with_db(parsed["fills"], db_trades=[db_trade], duplicate_fills_removed=parsed["duplicate_fills_removed"])
    assert rec["status"] == "COMPLETE"
    assert len(rec["matched_orders"]) == 1
    assert rec["entry_fees_by_currency"]["USDT"] == pytest.approx(3.00)
    assert rec["exit_fees_by_currency"]["USDT"] == pytest.approx(3.10)
    assert rec["fee_totals_by_currency"]["USDT"] == pytest.approx(6.10)
    assert rec["funding_total"] == pytest.approx(0.20)
    assert len(rec["discrepancies"]) == 1
    assert rec["discrepancies"][0]["actual_fill_fees"] == pytest.approx(6.10)
