# Stage 46 — Combined LONG Model B + Original SHORT Strategy Backtest

**Date:** 2026-12-15  
**Mode:** Strictly Read-Only Research (Stage 42–45, Original S4.4, `strategy.py`, `backtester.py`, and `bot.db` untouched; paper testing only)  
**Configuration:** `B-BTC_USDT` Futures, `2025-05-06` to `2026-12-08`, `20,000.00 USDT` capital, `0.5%` risk/trade incl. charges, `1:3 RR`, Breakeven `Disabled`, `5%` UTC daily loss limit, `ESTIMATED` costs (`0.05%`/side base fee + `18%` GST = `0.059%`/side, `0.05%`/side slippage, `0.01%`/8h funding).  
- **LONG (Model B — Fresh Trend):** `Bullish 4H` + `ema20_pullback` + `ADX Momentum` + `EMA20 Ext <= 1.5 ATR` + `4H EMA50/EMA200 sep <= 4.0%`.
- **SHORT (Locked Original S4.4):** `Bearish 4H` + `breakout_volume` + `ADX > 20` (100% unchanged).

---

## 1. Portfolio Comparison (`A` vs. `B` vs. `C`)

| Metric | A. `SHORT Only` (Stage 44) | B. `Model B LONG + SHORT` | C. `Model B LONG Standalone` |
|---|---:|---:|---:|
| **Total Trades (L / S)** | 27 (0 / 27) | **49** (22 / 27) | 25 (25 / 0) |
| **Overall Win Rate** | 40.74% | **42.86%** | 40.00% |
| **Gross PnL (USDT)** | +1,504.54 | **+3,070.12** | +1,234.54 |
| **Base Fee / GST (18%) (`EST`)** | 85.63 / 15.41 | 261.17 / 47.01 | 197.42 / 35.53 |
| **Slippage / Funding (`EST`)** | 85.63 / 154.14 | 261.13 / 262.08 | 197.39 / 113.16 |
| **Net PnL (USDT)** | +1,163.66 (+5.82%) | **+2,238.75** (+11.19%) | +691.00 (+3.46%) |
| **Profit Factor** | 1.668 | **1.725** | 1.429 |
| **Average R** | +0.427 R | **+0.441 R** | +0.279 R |
| **Maximum Drawdown** | **2.94%** | 3.20% | 2.56% |
| **LONG Slice (Tr / WR / Net / PF)** | — | 22 / 45.45% / **+1,031.62** / 1.792 | 25 / 40.00% / +691.00 / 1.429 |
| **SHORT Slice (Tr / WR / Net / PF)** | 27 / 40.74% / +1,163.66 / 1.668 | 27 / 40.74% / **+1,207.13** / 1.676 | — |
| **Continuous `IS_2025` / `OOS_2026`** | +308.60 / +855.06 | **+675.16 / +1,563.59** | +360.95 / +330.05 |

---

## 2. Signal-Blocking & Accounting Reconciliation

- **SHORT blocked by LONG:** **`0`** — All `27` SHORT trades from `A_SHORT_Only` executed identically in `B`.
- **LONG blocked by SHORT:** **`3`** losing LONG trades (`2026-07-19` `-106.64`, `2026-07-21` `-107.98`, `2026-08-07` `-109.70`, totaling `-324.32 USDT`) were blocked by open SHORT positions in `B`.
- **Accounting Reconciliation:** In `B`, `LONG net (+1,031.62) + SHORT net (+1,207.13) = +2,238.75 USDT` (exact), `base_fee (261.17) + gst_18pct (47.01) = 308.18`, and `IS_2025 (+675.16) + OOS_2026 (+1,563.59) = +2,238.75 USDT` (exact).

---

## 3. 4-Fold Walk-Forward & Cost Sensitivity

| Window | A. `SHORT Only` | B. `Model B LONG + SHORT` | C. `Model B LONG Standalone` |
|---|---:|---:|---:|
| `WF1 (2025-05-06..2025-09-30)` | -187.97 (5 tr, DD 1.27%) | **+108.90** (15 tr, PF 1.103, DD 2.31%) | +299.67 (10 tr, DD 1.50%) |
| `WF2 (2025-10-01..2026-02-28)` | +1,297.88 (12 tr, DD 2.37%) | **+1,523.80** (16 tr, PF 3.032, DD 2.68%) | +212.16 (4 tr, DD 1.91%) |
| `WF3 (2026-03-01..2026-07-31)` | -140.77 (5 tr, DD 2.46%) | **+305.88** (10 tr, PF 1.490, DD 2.72%) | +240.58 (7 tr, DD 1.90%) |
| `WF4 (2026-08-01..2026-12-08)` | +240.03 (5 tr, DD 1.85%) | **+171.03** (9 tr, PF 1.277, DD 2.19%) | -68.20 (4 tr, DD 1.13%) |

| Cost Multiplier (`ESTIMATED`) | A. `SHORT Only` | B. `Model B LONG + SHORT` | C. `Model B LONG Standalone` |
|---|---:|---:|---:|
| `1.0x` | +1,163.66 (PF 1.668, DD 2.94%) | **+2,238.75** (PF 1.725, DD 3.20%) | +691.00 (PF 1.429, DD 2.56%) |
| `1.5x` | +920.68 (PF 1.517, DD 3.10%) | **+1,673.39** (PF 1.536, DD 3.25%) | +394.79 (PF 1.243, DD 2.60%) |
| `2.0x` | +701.20 (PF 1.386, DD 3.29%) | **+1,189.86** (PF 1.377, DD 3.30%) | +147.36 (PF 1.090, DD 2.63%) |

---

## 4. Answers to Section 7 & Final Decision

- **Does adding Model B LONG improve net profit, PF, and returns?** **Yes** — net PnL nearly doubled (`+1,163.66 -> +2,238.75 USDT`, `+11.19%` vs `+5.82%`), PF rose (`1.668 -> 1.725`), Avg R rose (`+0.427 -> +0.441 R`), and **all 4 walk-forward folds turned positive (`4/4` vs `2/4`)**.
- **Does it reduce or increase drawdown?** MaxDD increased slightly (`2.94% -> 3.20%`, `+0.26%`), while remaining well below `3.60%` and holding at `3.30%` even at `2.0x` costs.
- **Does LONG interfere with SHORT?** **No (`0` SHORTs blocked).**
- **Final Decision:** **Promote `B. LONG Model B + Original SHORT` as the new Paper-Test Portfolio Candidate** (paper testing only; no live orders, as `4H <= 4.0%` was identified in Stage 45 and needs forward paper validation on unseen live data).
