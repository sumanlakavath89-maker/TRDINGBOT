"""Unit Tests for Isolated F2 LONG + Stage 4C SHORT Portfolio."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import backtester_f2_4c_portfolio as port


def test_f2_4c_portfolio_callable():
    assert callable(port.run_f2_4c_portfolio)
