# Stage 45 — Improve LONG Entry Strategy (SHORT Model Completely Locked)

**Date:** 2026-12-15  
**Mode:** Strictly Read-Only Research (SHORT Volume Breakout 100% locked; Stage 42–44, Original S4.4, `strategy.py`, `backtester.py`, and `bot.db` untouched; paper test only)  
**Benchmark:** `B-BTC_USDT` Futures, `2025-05-06` to `2026-12-08`, `20,000.00 USDT` capital, `0.5%` risk/trade incl. charges, `1:3 RR`, Breakeven `Disabled`, `5%` UTC daily loss limit, `ESTIMATED` costs (`0.059%`/side fee, `0.05%`/side slip, `0.01%`/8h funding).  
**Locked SHORT-Only Benchmark (`A` from Stage 44):** `27` trades, `40.74%` WR, **`+1,163.66 USDT`**, `PF 1.668`, `MaxDD 2.94%`.

---

## 1. LONG Entry Models (`A`–`H`) vs. Stage 42 Baseline

*(All models keep `Bullish 4H + ema20_pullback + ADX Momentum + Ext <= 1.5 ATR` as `Base_S42_LONG`, and are tested both Standalone LONG and Combined with the locked SHORT model.)*

| Model | Standalone LONG Tr (WR) | Standalone LONG Net (PF, DD) | `IS_2025` / `OOS_2026` | WF +Folds | Combined Net (PF, DD) | SHORT Blocked |
|---|---:|---:|---:|---:|---:|---:|
| `Base_S42_LONG` | 41 (29.27%) | -276.90 (0.908, 4.01%) | -26.57 / -250.33 | 2 / 4 | +1,198.45 (1.266, 3.60%) | 0 |
| **`A_Strong_Candle_Body050`** | 31 (35.48%) | **+444.38** (1.210, 3.29%) | +139.54 / +304.84 | 2 / 4 | +1,973.66 (1.550, 3.60%) | 0 |
| **`B_Fresh_Trend_4HSep_le_4pct`** | 25 (40.00%) | **+691.00** (1.429, 2.56%) | **+360.95 / +330.05** | **3 / 4** | **+2,238.75** (1.725, 3.20%) | 0 |
| `C_Bullish_Rejection_Wick030` | 29 (27.59%) | -323.36 (0.849, 4.36%) | -705.57 / +382.21 | 2 / 4 | +926.98 (1.246, 5.14%) | 0 |
| `D_Confirmed_Higher_Low` | 36 (30.56%) | -4.32 (0.998, 3.51%) | +90.43 / -94.75 | 2 / 4 | +1,490.64 (1.363, 3.27%) | 0 |
| `E_ADX_Mom_plus_EMA20_Slope` | 37 (29.73%) | -205.79 (0.925, 4.36%) | +111.51 / -317.30 | 2 / 4 | +1,274.11 (1.301, 3.95%) | 0 |
| `F_Vol_Confirmed_ge_1_1x` | 19 (31.58%) | -40.67 (0.970, 3.15%) | -487.55 / +446.88 | 2 / 4 | +1,447.63 (1.523, 3.54%) | 0 |
| **`G_4H_Slope_gt_025_PB_le_1ATR`** | 23 (34.78%) | **+261.14** (1.167, 3.04%) | +133.79 / +127.35 | 2 / 4 | +1,551.51 (1.479, 3.36%) | 0 |
| `H_Combined_Validated (A+B+G)` | **9** (66.67%) | +1,062.82 (4.399, 1.42%) | +182.70 / +880.12 | 4 / 4 | +2,404.27 (2.220, 2.71%) | 0 |

- **SHORT Exact-Match Verification:** **`0` SHORT signals were blocked** by LONG in any model (`A`–`H`). All `27` SHORT trades matched Stage 44 `SHORT-Only` identically.

---

## 2. LONG Entry Timing Comparison (`Bullish 4H + ADX Mom + Ext <= 1.5 ATR`, Standalone)

| Timing Mode | Trades | Win Rate | Net PnL | PF | Avg R | Max DD |
|---|---:|---:|---:|---:|---:|---:|
| **`T1_Touch`** (`low <= ema20` & `close > ema20`) | 43 | 32.56% | **+144.00** | **1.048** | +0.039 R | 4.22% |
| `T2_Rejection` (`T1` + `lower_wick >= 0.30`) | 33 | 27.27% | -338.39 | 0.862 | -0.098 R | 4.70% |
| `T3_ConfirmClose` (`Base` 4-bar touch + `close > prev_close`) | 42 | 30.95% | -8.45 | 0.997 | +0.004 R | 3.37% |
| `T4_BreakPullbackHigh` (`close > high[i-1]`) | 36 | 27.78% | -376.36 | 0.859 | -0.100 R | 4.18% |

- Earlier entry on the EMA20 touch-and-reclaim bar (`T1_Touch`) outperformed delayed confirmation (`T4_BreakPullbackHigh` lost `-376.36 USDT`).

---

## 3. Cost Sensitivity (`ESTIMATED` Costs: `1.0x` / `1.5x` / `2.0x`)

- **`SHORT_Only_Bench`:** `+1,163.66` (`PF 1.668`, `DD 2.94%`) -> `+920.68` (`PF 1.517`, `DD 3.10%`) -> `+701.20` (`PF 1.386`, `DD 3.29%`).
- **`H_Combined_Validated` (Standalone `n=9`):** `+1,062.82` -> `+892.07` -> `+749.36` (`DD 1.37%`).
- **`H_Combined_Validated_COMB`:** `+2,404.27` -> `+1,969.19` -> `+1,591.81` (`PF 1.781`, `DD 2.80%`).

---

## 4. Final Decision: **Retain `SHORT-Only` as Primary Benchmark; Paper-Test `B_Fresh_Trend_4HSep_le_4pct` (`n=25`)**

1. **Why `H_Combined_Validated` (`A+B+G`) is NOT selected despite `+2,404.27`:** It only produced **`9` standalone LONG trades** over 19 months—far too small a sample to rule out overfitting.
2. **Strongest Genuine Single-Rule LONG Discovery (`B_Fresh_Trend_4HSep_le_4pct`):** Restricting LONG pullbacks to **fresh 4H bull trends (`4H EMA50/EMA200 separation <= 4.0%`)** turned standalone LONG from `-276.90` (`PF 0.908`) to **`+691.00 USDT` (`PF 1.429`, `MaxDD 2.56%`, `IS +360.95`, `OOS +330.05`, `3/4` positive WF folds, `n=25` trades)**, while blocking `0` SHORTs and lifting combined PnL to `+2,238.75 USDT` (`PF 1.725`).
3. **Why `SHORT-Only` remains primary for now:** `B`'s combined drawdown (`3.20%`) still exceeds Stage 44 `SHORT-Only`'s `2.94%`, and `B` has `1` negative WF fold (`3/4`). Therefore, **retain `SHORT-Only` as the main strategy**, and advance **`B_Fresh_Trend_4HSep_le_4pct`** (and `A_Strong_Candle_Body050`, `n=31`, `+444.38`, `PF 1.210`) for **forward paper testing only**.
