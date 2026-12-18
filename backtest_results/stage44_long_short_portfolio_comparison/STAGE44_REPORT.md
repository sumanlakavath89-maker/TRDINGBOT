# Stage 44 — SHORT-Only vs. LONG + SHORT Portfolio Investigation

**Date:** 2026-12-15  
**Mode:** Strictly Read-Only Research (Stage 42, Stage 43, Original S4.4, `strategy.py`, `backtester.py`, and `bot.db` untouched; paper research only)  
**Common Configuration:** `B-BTC_USDT` Futures, `2025-05-06` to `2026-12-08`, `20,000.00 USDT` capital, `0.5%` risk/trade incl. charges, `1:3 RR`, Breakeven `Disabled`, `5%` UTC daily loss limit, `ESTIMATED` Futures costs (`0.059%`/side fee incl. 18% GST, `0.05%`/side slippage, `0.01%`/8h funding).

---

## 1. Portfolio & Standalone Comparison (`A` vs. `B` vs. `C`)

| Configuration | Trades (L / S) | WR | Gross PnL | Fees / Slip / Fund (`EST`) | LONG Net | SHORT Net | Overall Net | PF | Avg R | Max DD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **A. `SHORT Only`** | 27 (0 / 27) | 40.74% | +1,504.54 | 101.04 / 85.63 / 154.14 | — | +1,163.66 | **+1,163.66** | **1.668** | **+0.427 R** | **2.94%** |
| **B. `SHORT + S42 LONG`** | 65 (38 / 27) | 35.38% | +2,289.06 | 428.23 / 362.84 / 299.57 | +29.82 | +1,168.63 | +1,198.45 | 1.266 | +0.186 R | 3.60% |
| **C. `SHORT + S43 L5 LONG`** | 57 (30 / 27) | 36.84% | +2,314.82 | 350.57 / 297.09 / 276.11 | +211.84 | +1,179.19 | +1,391.03 | 1.358 | +0.243 R | 4.31% |
| `Standalone S42 LONG` | 41 (41 / 0) | 29.27% | +526.38 | 351.85 / 298.15 / 153.29 | -276.90 | — | **-276.90** | 0.908 | -0.062 R | 4.01% |
| `Standalone S43 L5 LONG` | 33 (33 / 0) | 30.30% | +531.48 | 270.70 / 229.41 / 128.37 | -97.00 | — | **-97.00** | 0.960 | -0.024 R | 4.71% |

### Key Structural Findings
1. **Zero SHORT Signals Blocked:** All `27` `A_SHORT_Only` trades executed identically in `B` and `C` (`0` SHORT trades blocked by LONG).
2. **Standalone LONG is Net Negative in Both `B` and `C`:** `Standalone_S42_LONG` lost **`-276.90 USDT`** (`PF 0.908`) and `Standalone_S43_L5_LONG` lost **`-97.00 USDT`** (`PF 0.960`). LONG only appeared slightly positive inside `B` (`+29.82`) and `C` (`+211.84`) because open SHORT trades blocked `3` losing LONG entries (`41 -> 38` in `B`; `33 -> 30` in `C`).
3. **Risk-Adjusted & Drawdown Degradation:** Adding LONG increased Max Drawdown (`2.94% -> 3.60%` in `B`; `2.94% -> 4.31%` in `C`), cut Profit Factor (`1.668 -> 1.266 / 1.358`), halved Avg R (`+0.427 R -> +0.186 / +0.243 R`), and multiplied fees + slippage by `3.5x–4.2x`.

---

## 2. Continuous IS/OOS Reconciliation, Walk-Forward & Cost Sensitivity

### Continuous IS (`2025`) + OOS (`2026`) Reconciliation (100% Exact)
| Configuration | `IS_2025` (Trades, Net) | `OOS_2026` (Trades, Net) | `IS + OOS == Full Net` |
|---|---:|---:|---:|
| **A. `SHORT Only`** | 14 tr, **+308.60** | 13 tr, **+855.06** | **+1,163.66** (Exact) |
| **B. `SHORT + S42 LONG`** | 33 tr, +281.63 | 32 tr, +916.82 | **+1,198.45** (Exact) |
| **C. `SHORT + S43 L5 LONG`** | 29 tr, +356.30 | 28 tr, +1,034.73 | **+1,391.03** (Exact) |
| `Standalone S42 LONG` | 19 tr, -26.57 | 22 tr, **-250.33** | -276.90 (Exact) |
| `Standalone S43 L5 LONG` | 15 tr, +46.96 | 18 tr, **-143.96** | -97.00 (Exact) |

### 4-Fold Chronological Walk-Forward
| Window | A. `SHORT Only` | B. `SHORT + S42 LONG` | C. `SHORT + S43 L5 LONG` |
|---|---:|---:|---:|
| `WF1 (2025-05-06..2025-09-30)` | -187.97 (5 tr, DD 1.27%) | -273.84 (22 tr, DD 3.42%) | -304.23 (19 tr, DD 3.41%) |
| `WF2 (2025-10-01..2026-02-28)` | +1,297.88 (12 tr, DD 2.37%) | +1,523.80 (16 tr, DD 2.68%) | +1,747.35 (14 tr, DD 2.37%) |
| `WF3 (2026-03-01..2026-07-31)` | -140.77 (5 tr, DD 2.46%) | +97.47 (12 tr, DD 2.72%) | +251.39 (11 tr, DD 2.71%) |
| `WF4 (2026-08-01..2026-12-08)` | **+240.03** (5 tr, DD 1.85%) | **-196.26** (16 tr, DD 3.97%) | **-341.77** (14 tr, DD 4.68%) |

### Cost Sensitivity (`ESTIMATED` Costs)
| Configuration | `1.0x` Net (PF, DD) | `1.5x` Net (PF, DD) | `2.0x` Net (PF, DD) |
|---|---:|---:|---:|
| **A. `SHORT Only`** | **+1,163.66** (1.668, 2.94%) | **+920.68** (1.517, 3.10%) | **+701.20** (1.386, 3.29%) |
| **B. `SHORT + S42 LONG`** | +1,198.45 (1.266, 3.60%) | +596.85 (1.132, 4.21%) | +83.49 (1.018, 4.96%) |
| **C. `SHORT + S43 L5 LONG`** | +1,391.03 (1.358, 4.31%) | +844.61 (1.216, 4.51%) | +373.93 (1.095, 4.70%) |

---

## 3. Final Decision: **Recommend `A. SHORT Only` (Paper Research Candidate)**

- **`A. SHORT Only`** is genuinely the strongest, cleanest, and most cost-resilient configuration:
  - Highest Profit Factor (**`1.668`**), highest Avg R (**`+0.427 R`**), lowest Max Drawdown (**`2.94%`**), and highest `2.0x`-cost net profit (**`+701.20 USDT`**, `PF 1.386`) — outperforming both `B` (`+83.49`) and `C` (`+373.93`) under stressed costs.
  - Both `B` and `C` rely on standalone-negative LONG systems (`-276.90` and `-97.00 USDT`) that increase drawdown (`3.60%` / `4.31%`), drag down `WF1` and `WF4`, and erode cost resilience.
- **Paper research only** (`27` SHORT trades over 19 months still warrants forward paper-testing on unseen data, not immediate live deployment).
