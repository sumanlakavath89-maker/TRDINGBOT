# S4.4 — 4H Regime-Adaptive Entry Model Backtest (BTC Futures)

**Date:** 2026-12-13  
**Mode:** Strictly Read-Only Research Backtest  
**Frozen Configuration:** `B-BTC_USDT` Futures, `2025-05-06` to `2026-12-08`, `20,000.00 USDT` initial capital, `0.5%` risk/trade incl. charges, `3R` target, Breakeven `Disabled`, `5%` UTC daily loss limit.  
**Cost Assumptions (`ESTIMATED`):** `0.059%`/side taker fee (incl. 18% GST), `0.05%`/side slippage, `0.01%`/8h funding.

---

## 1. Configuration Comparison (A, B, C, D)

| Config | Trades (L / S) | Wins / Losses | Win Rate | Gross PnL | Fees | Slippage | Funding | Net PnL | PF | Expectancy | Avg R | Avg Hold | Max DD | Avg MAE / MFE (R) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **A. Original S4 Control** | 26 (12 / 14) | 9 / 17 | 34.62% | +885.39 | 114.21 | 96.81 | 306.83 | **+367.54** | 1.192 | +14.14 | +0.148 R | 517.1h | 4.18% | 0.994 / 1.790 |
| **B. Bullish 4H + EMA20 LONG** | 36 (36 / 0) | 9 / 27 | 25.00% | -44.28 | 213.75 | 181.16 | 188.00 | **-627.27** | 0.778 | -17.42 | -0.171 R | 140.9h | 5.64% | 1.006 / 1.338 |
| **C. Bearish 4H + Breakout SHORT** | 27 (0 / 27) | 11 / 16 | 40.74% | +1,504.54 | 101.04 | 85.63 | 154.14 | **+1,163.66** | 1.668 | +43.10 | +0.427 R | 227.7h | 2.94% | 0.910 / 1.732 |
| **D. Adaptive Combined (B+C)** | 61 (33 / 28) | 20 / 41 | 32.79% | +1,608.87 | 306.00 | 259.34 | 317.55 | **+726.01** | 1.163 | +11.90 | +0.124 R | 168.5h | 4.10% | 0.954 / 1.527 |

---

## 2. Signal Log & Trade-Count Reconciliation

- **Why `D` (`61` closed trades) != `B + C` (`36 + 27 = 63`):** In shared-portfolio simulation `D`, an open LONG/SHORT position blocks overlapping entries across regime transitions (`543` raw signals blocked by an open position/same bar, `303` rejected in `Sideways`, `123` rejected as `Bullish` `breakout_volume`, `584` rejected as `Bearish` `ema20_pullback`), leaving `62` executed trades (`61` closed + `1` still open at `2026-12-08`).
- **End-of-backtest open trades:** `A` executed `27` (`26` closed), `B` executed `36` (`36` closed), `C` executed `28` (`27` closed), `D` executed `62` (`61` closed). Zero trades were blocked by the 5% daily loss limit (`0` breaches).

---

## 3. Nested Chronological Walk-Forward Validation (4 Folds)

> **Data-Leakage Note:** Because `2026 H2` was already examined in S4.3, **no part of `2025-05-06` to `2026-12-08` is claimed as a newly untouched OOS period**. The 4 chronological folds below test temporal stability across the dataset.

| Fold | A. Original S4 | B. Bullish LONG Pullback | C. Bearish SHORT Breakout | D. Adaptive Combined |
|---|---:|---:|---:|---:|
| `WF1 (2025-05-06..2025-09-30)` | +136.22 (8 tr, 37.5% WR) | +297.38 (7 tr, 42.9% WR) | -187.97 (5 tr, 20.0% WR) | +208.57 (11 tr, 36.4% WR) |
| `WF2 (2025-10-01..2026-02-28)` | +663.97 (4 tr, 75.0% WR) | -264.71 (6 tr, 16.7% WR) | +1,297.88 (12 tr, 58.3% WR) | +1,015.99 (18 tr, 44.4% WR) |
| `WF3 (2026-03-01..2026-07-31)` | -857.95 (19 tr, 15.8% WR) | -75.66 (14 tr, 28.6% WR) | -140.77 (5 tr, 20.0% WR) | **-6.86** (17 tr, 29.4% WR) |
| `WF4 (2026-08-01..2026-12-08)` | +5.98 (14 tr, 28.6% WR) | **-581.60** (9 tr, 11.1% WR) | +240.03 (5 tr, 40.0% WR) | **-542.04** (16 tr, 18.8% WR) |

*(Note: Walk-forward sub-window trade counts differ slightly from full-period counts because trades open across fold boundaries are not carried across independent fold resets.)*

---

## 4. Cost Sensitivity (`ESTIMATED` Costs)

| Config | `1.0x` Net (PF) | `1.5x` Net (PF) | `2.0x` Net (PF) |
|---|---:|---:|---:|
| **A. Original S4 Control** | +367.54 (1.192) | +96.10 (1.048) | **-152.52** (0.926) |
| **B. Bullish 4H + EMA20 LONG** | -627.27 (0.778) | -871.84 (0.694) | **-1,089.10** (0.621) |
| **C. Bearish 4H + Breakout SHORT** | +1,163.66 (1.668) | +920.68 (1.517) | **+701.20** (1.386) |
| **D. Adaptive Combined (B+C)** | +726.01 (1.163) | +237.96 (1.053) | **-194.07** (0.957) |

---

## 5. Final Verdict: **`INCONCLUSIVE`**

- **Why `INCONCLUSIVE`:**
  1. **Asymmetric legs:** `B_Bullish_LONG_Pullback` is clearly negative (`-627.27 USDT`, `PF 0.778`, `MaxDD 5.64%`, losing in 3 of 4 folds), dragging down `D_Adaptive_Combined` in `WF3` (`-6.86`) and `WF4` (`-542.04`) and causing `D` to fail `2.0x` cost stress (`-194.07 USDT`).
  2. **`C_Bearish_SHORT_Breakout` is strong in-sample (`+1,163.66 USDT`, `PF 1.668`, survives `2.0x` costs at `+701.20`)**, but has only `27` trades (losing in `WF1` and `WF3`) and lacks a genuinely unseen post-`2026-12-08` out-of-sample holdout.
- **Deliverables (`backtest_results/s4_4_regime_adaptive/`):** `S4_4_REPORT.md`, `s4_4_summary.json`, `s4_4_trade_forensics.csv`, `s4_4_signal_log.csv`, `s4_4_monthly.csv`, `s4_4_regime_comparison.csv`, `s4_4_walkforward.csv`, `s4_4_cost_sensitivity.csv`, `s4_4_equity_and_drawdown.png`.
