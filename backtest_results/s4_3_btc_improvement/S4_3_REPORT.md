# S4.3 — Controlled BTC Futures Strategy Improvement

**Date:** 2026-12-13  
**Mode:** Strictly Read-Only Research & Out-of-Sample Validation  
**Frozen Baseline:** `B-BTC_USDT` Futures, `2025-05-06` to `2026-12-08`, `20,000.00 USDT` capital, `0.5%` risk/trade incl. charges, `3R` target, Breakeven `Disabled`, `5%` UTC daily loss limit.  
**Cost Assumptions (`ESTIMATED`):** `0.059%`/side taker fee (incl. 18% GST), `0.05%`/side slippage, `0.01%`/8h funding.

---

## 1. Full-Period Candidate Comparison (`2025-05-06` to `2026-12-08`)

| Candidate | Trades | Wins | Win Rate | Gross PnL | Funding | Net PnL | PF | Max DD | Avg Hold |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `C_Orig_Combined` (Control) | 26 | 9 | 34.62% | +885.39 | 306.83 | **+367.54** | 1.192 | 4.18% | 517.1h |
| `C_Orig_LONG` (Control) | 23 | 7 | 30.43% | +401.70 | 217.38 | **-4.96** | 0.997 | 4.01% | 354.1h |
| `C_Orig_SHORT` (Control) | 16 | 5 | 31.25% | +402.66 | 224.88 | **+91.28** | 1.076 | 3.87% | 618.9h |
| `A1_LONG_PullbackOnly` | 44 | 11 | 25.00% | -80.07 | 241.69 | **-797.87** | 0.768 | 8.00% | 136.0h |
| `A2_LONG_MedVolOnly` | 26 | 10 | 38.46% | +1,220.02 | 184.68 | **+743.33** | 1.427 | 2.00% | 189.6h |
| `A_LONG_Pullback_MedVol_AllReg` | 33 | 10 | 30.30% | +621.04 | 198.75 | **+34.87** | 1.014 | 5.60% | 125.8h |
| `A_LONG_BullishOnly` | 28 | 9 | 32.14% | +707.21 | 144.57 | **+226.46** | 1.111 | 4.92% | 118.9h |
| `A_LONG_SidewaysOnly` | 14 | 4 | 28.57% | +177.85 | 94.48 | **-68.08** | 0.936 | 2.51% | 104.9h |
| `B1_SHORT_BreakoutOnly` | 19 | 6 | 31.58% | +463.96 | 198.73 | **+148.97** | 1.109 | 3.73% | 486.2h |
| `B2_SHORT_HighVolOnly` | 16 | 6 | 37.50% | +754.79 | 203.78 | **+453.50** | 1.424 | 2.85% | 581.6h |
| `B_SHORT_Breakout_HighVol_AllReg` | 14 | 5 | 35.71% | +592.22 | 189.88 | **+329.15** | 1.344 | 3.32% | 649.0h |
| `B_SHORT_BearishOnly` | 16 | 7 | 43.75% | +1,135.08 | 139.78 | **+909.42** | 1.907 | 2.27% | 397.9h |
| `B_SHORT_SidewaysOnly` | 12 | 4 | 33.33% | +376.72 | 100.64 | **+205.76** | 1.244 | 2.75% | 285.0h |
| `AB_Combined_Filtered` | 33 | 12 | 36.36% | +1,424.64 | 284.60 | **+814.92** | 1.361 | 5.54% | 337.6h |

*(Note: `Bearish` 4H has 0 LONG signals and `Bullish` 4H has 0 SHORT signals in S4 because `strategy.evaluate` enforces 4H trend alignment.)*

---

## 2. Chronological Walk-Forward & Untouched OOS (`2026-07-01` to `2026-12-08`)

| Window | Candidate | Trades | Wins | Win Rate | Net PnL | PF | Max DD |
|---|---|---:|---:|---:|---:|---:|---:|
| **Train (`2025-05-06..2025-12-31`)** | `C_Orig_Combined` | 15 | 5 | 33.33% | +124.25 | 1.116 | 4.17% |
| | `A_LONG_Pullback_MedVol_AllReg` | 11 | 6 | 54.55% | **+940.30** | 2.729 | 1.76% |
| | `B_SHORT_Breakout_HighVol_AllReg` | 7 | 1 | 14.29% | **-377.66** | 0.405 | 3.32% |
| | `AB_Combined_Filtered` | 15 | 7 | 46.67% | **+886.68** | 2.032 | 2.56% |
| **Val (`2026-01-01..2026-06-30`)** | `C_Orig_Combined` | 5 | 3 | 60.00% | +569.35 | 3.754 | 1.55% |
| | `A_LONG_Pullback_MedVol_AllReg` | 9 | 2 | 22.22% | **-229.13** | 0.687 | 2.47% |
| | `B_SHORT_Breakout_HighVol_AllReg` | 2 | 2 | 100.00% | **+512.02** | 99.000 | 1.62% |
| | `AB_Combined_Filtered` | 3 | 3 | 100.00% | **+758.91** | 99.000 | 1.62% |
| **Untouched OOS (`2026-07-01..2026-12-08`)** | `C_Orig_Combined` | 23 | 4 | 17.39% | **-892.11** | 0.530 | 7.18% |
| | `A_LONG_Pullback_MedVol_AllReg` | 13 | 2 | 15.38% | **-643.01** | 0.428 | 3.29% |
| | `B_SHORT_Breakout_HighVol_AllReg` | 5 | 2 | 40.00% | **+222.86** | 1.697 | 1.72% |
| | `AB_Combined_Filtered` | 16 | 3 | 18.75% | **-547.30** | 0.582 | 5.54% |

---

## 3. Cost Sensitivity (`ESTIMATED` Costs)

| Candidate | `1.0x` Net (PF) | `1.5x` Net (PF) | `2.0x` Net (PF) |
|---|---:|---:|---:|
| `C_Orig_Combined` | +367.54 (1.192) | +96.10 (1.048) | -152.52 (0.926) |
| `A_LONG_Pullback_MedVol_AllReg` | +34.87 (1.014) | -230.32 (0.908) | -465.74 (0.815) |
| `B_SHORT_Breakout_HighVol_AllReg` | +329.15 (1.344) | +205.30 (1.209) | +87.01 (1.086) |
| `AB_Combined_Filtered` | +814.92 (1.361) | +513.05 (1.225) | +238.25 (1.104) |

---

## 4. Final Verdicts

- **Candidate A (`LONG: EMA20 Pullback + Medium Vol`):** **`REJECT`** — Overfit to 2025 Train (`+940.30`); fails 2026 Val (`-229.13`), collapses in Untouched OOS (`-643.01`, `15.38%` WR), and fails `1.5x` cost stress (`-230.32`).
- **Candidate B (`SHORT: Volume Breakout + High Vol`):** **`INCONCLUSIVE`** — Positive in Val (`+512.02`, `2/2`) and Untouched OOS (`+222.86`, `2/5`) and survives `2.0x` costs (`+87.01`), but failed 2025 Train (`-377.66`, `1/7`) and has only `14` trades total (excessive sample-size reduction).
- **Combined `A + B` (`AB_Combined_Filtered`):** **`REJECT`** — Despite `+814.92` full-period profit, it **collapsed to `-547.30 USDT` (`18.75%` WR, `PF 0.582`) in Untouched OOS**.
- **Candidate C (`Original S4` Control):** **`REJECT`** — Collapses to `-892.11 USDT` (`17.39%` WR, `PF 0.530`, `MaxDD 7.18%`) in Untouched OOS and fails `2.0x` costs.
- **Overall S4.3 Verdict:** **`REJECT`** (for deployment of any tested candidate; `INCONCLUSIVE` on Candidate B alone due to `n=14`). No candidate generalizes cleanly out-of-sample.
