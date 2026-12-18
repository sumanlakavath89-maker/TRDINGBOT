# Stage 3 — MACD Strategy Improvement Comparison Report

- **Baseline Reproduction Check (`Exp A == Test 4`):** `REPRODUCED` (181 trades, -2011.76 USDT)
- **Trading Window (Exp B–D2):** `06:30 AM IST` to `11:30 PM IST` (`session_cutoff` closes open trades at `23:30 IST`)
- **Volatility Filter (Exp B–D2):** `ATR(14)% > causal rolling 30-day 33rd percentile` (strictly preceding bars only)
- **Costs (ESTIMATED):** `0.059%` fee/side, `0.05%` slippage/side, `0.01%` 8h UTC funding | Capital `20,000 USDT`, Risk `0.5%` incl. charges, `3x` max leverage.

## Overall Comparison
| Experiment | Trades | Filtered (Sess / Vol) | Win Rate | Net P&L | PF | Max DD | Avg Hold | LONG Net | SHORT Net | 95% CI (p-val) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Exp A: Baseline (Test 4 Unchanged) | 181 | 0 / 0 | 31.49% | -2,011.76 | 0.714 | 14.53% | 2.20h | -2,332.29 | +320.53 | [-22.41, +0.18] (p=0.0554) |
| Exp B: SHORT + IST + VolFilter (OppMACD) | 65 | 22 / 18 | 40.00% | +755.92 | 1.393 | 2.38% | 2.07h | +0.00 | +755.92 | [-9.39, +32.65] (p=0.2822) |
| Exp C: LONG+SHORT + IST + VolFilter (OppMACD) | 103 | 44 / 34 | 36.89% | -509.60 | 0.864 | 7.57% | 2.04h | -1,284.27 | +774.67 | [-20.77, +10.88] (p=0.5414) |
| Exp D1: SHORT + IST + VolFilter (SL/TP Only) | 52 | 22 / 17 | 57.69% | +1,828.66 | 2.070 | 1.51% | 4.85h | +0.00 | +1,828.66 | [+5.43, +64.90] (p=0.0245) |
| Exp D2: LONG+SHORT + IST + VolFilter (SL/TP Only) | 90 | 44 / 33 | 45.56% | +122.80 | 1.030 | 7.87% | 4.13h | -1,682.72 | +1,805.52 | [-20.32, +23.05] (p=0.9021) |

## Chronological Train / Validation / Untouched OOS Splits
| Experiment | Train (`<= 2026-05-31`) | Validation (`2026-06..08`) | Untouched OOS (`>= 2026-09-01`) |
|---|---|---|---|
| Exp A: Baseline (Test 4 Unchanged) | 72t / 34.7% / -250.14 | 45t / 31.1% / -415.30 | 64t / 28.1% / -1,346.33 |
| Exp B: SHORT + IST + VolFilter (OppMACD) | 25t / 44.0% / +721.71 | 15t / 53.3% / +466.21 | 25t / 28.0% / -432.00 |
| Exp C: LONG+SHORT + IST + VolFilter (OppMACD) | 34t / 47.1% / +570.30 | 26t / 42.3% / +119.05 | 43t / 25.6% / -1,198.95 |
| Exp D1: SHORT + IST + VolFilter (SL/TP Only) | 19t / 68.4% / +1,087.20 | 13t / 61.5% / +691.46 | 20t / 45.0% / +50.01 |
| Exp D2: LONG+SHORT + IST + VolFilter (SL/TP Only) | 28t / 60.7% / +800.93 | 24t / 45.8% / +214.62 | 38t / 34.2% / -892.75 |

## Exit Breakdown
| Experiment | Stop-Loss | Take-Profit (1:2) | Opposite MACD | Session Cutoff (23:30 IST) | End of Data |
|---|---:|---:|---:|---:|---:|
| Exp A: Baseline (Test 4 Unchanged) | 28 | 34 | 119 | 0 | 0 |
| Exp B: SHORT + IST + VolFilter (OppMACD) | 3 | 16 | 38 | 8 | 0 |
| Exp C: LONG+SHORT + IST + VolFilter (OppMACD) | 14 | 18 | 57 | 14 | 0 |
| Exp D1: SHORT + IST + VolFilter (SL/TP Only) | 13 | 21 | 0 | 18 | 0 |
| Exp D2: LONG+SHORT + IST + VolFilter (SL/TP Only) | 36 | 24 | 0 | 30 | 0 |