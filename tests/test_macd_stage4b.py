"""Unit Tests for Stage 4B — Exp D1 with 5% IST Daily Loss Limit."""
import os
import sys
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import backtester_macd_stage4b as s4b


def test_ist_calendar_day_boundary_does_not_reset_at_utc_midnight():
    # 2026-06-01 18:29 UTC = 2026-06-01 23:59 IST
    # 2026-06-01 18:30 UTC = 2026-06-02 00:00 IST (new IST day)
    # 2026-06-02 00:00 UTC = 2026-06-02 05:30 IST (still 2026-06-02 IST!)
    t_before_ist_mid = pd.Timestamp("2026-06-01 18:29:00+00:00").timestamp()
    t_at_ist_mid = pd.Timestamp("2026-06-01 18:30:00+00:00").timestamp()
    t_utc_mid = pd.Timestamp("2026-06-02 00:00:00+00:00").timestamp()

    assert str(s4b._ist_date(t_before_ist_mid)) == "2026-06-01"
    assert str(s4b._ist_date(t_at_ist_mid)) == "2026-06-02"
    assert str(s4b._ist_date(t_utc_mid)) == "2026-06-02"
