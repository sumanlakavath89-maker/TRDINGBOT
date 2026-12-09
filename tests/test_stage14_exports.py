"""Tests for genuine CoinDCX XLSX, TDS CSV, and Form 16A PDF export importers."""
import os
import sys
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import fee_reconciliation as fr

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(BASE_DIR, "data_cache")


def test_genuine_coindcx_exports_deduplication_and_separation():
    xlsx_files = [
        os.path.join(CACHE_DIR, "Sumanlakavath_1208202610461920261208-7-1yt33ik.xlsx"),
        os.path.join(CACHE_DIR, "Sumanlakavath_1208202610475720261208-7-1wwkpon.xlsx"),
    ]
    tds_csvs = [
        os.path.join(CACHE_DIR, "DownloadQuarter_3_TDS.csv"),
        os.path.join(CACHE_DIR, "DownloadQuarter_4_TDS.csv"),
        os.path.join(CACHE_DIR, "DownloadTotal_TDS.csv"),
    ]
    pdfs = [
        os.path.join(CACHE_DIR, "DownloadCoinDCX_Quarter_2_TDS_01_Jul_2025-30_Sep_2025.pdf"),
    ]
    if not all(os.path.exists(p) for p in xlsx_files + tds_csvs + pdfs):
        pytest.skip("Genuine CoinDCX export files not present in data_cache/")

    rep = fr.reconcile_coindcx_exports(xlsx_files, tds_csvs, pdfs, db_trades=[])
    # Q3 (4) + Q4 (2) + Total (6) = 12 raw rows -> 6 unique, 6 duplicates removed
    assert rep["unique_tds_csv_records"] == 6
    assert rep["duplicate_tds_csv_records_removed"] == 6
    assert rep["deduplicated_tds_csv_total_inr"] == pytest.approx(66.171407, abs=1e-5)

    # Fees, funding, and TDS must remain separated
    assert rep["total_fees_inr"] > 0
    assert rep["total_funding_inr"] != 0
    assert rep["total_tds_xlsx_inr"] > 0
    assert len(rep["missing_fields"]) >= 1  # Futures INR-M lacks price/qty/maker_taker
