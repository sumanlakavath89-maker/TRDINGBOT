"""Unit Tests for Isolated LONG Breakout-Quality Experiment."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import backtester_breakout_quality_long as bq


def test_breakout_quality_module_callable():
    assert callable(bq.run_breakout_quality_long)
