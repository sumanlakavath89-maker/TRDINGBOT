# Stage 42 — Experiment F with Original S4.4 (`1:3 RR`, No Breakeven)

**Date:** 2026-12-15  
**Mode:** Strictly Read-Only Research (Original S4.4, Stage 38–41, `strategy.py`, `backtester.py`, and `bot.db` untouched)  
**Configuration:** `B-BTC_USDT` Futures, `2025-05-06` to `2026-12-08`, `20,000.00 USDT` capital, `0.5%` risk/trade incl. charges, **`1:3 RR`**, **Breakeven `Disabled`**, `5%` UTC daily loss limit, `ESTIMATED` costs (`0.059%`/side fee, `0.05%`/side slip, `0.01%`/8h funding).  
**Entry Rules:**
- **LONG:** `Bullish 4H` + `ema20_pullback` + `ADX Momentum (ADX < 25 or rising ADX)` + `EMA20 Extension <= 1.5 ATR`.
- **SHORT:** Original S4.4 `Bearish 4H` + `breakout_volume` + `ADX > 20` unchanged.

---

## 1. Full-Period Comparison (`2025-05-06` to `2026-12-08`)

| Metric | Original S4.4 (`1:3 No-BE`) | Stage 41 Exp F (`1:2 BE18`) | Stage 42 Exp F (`1:3 No-BE`) |
|---|---:|---:|---:|
| **LONG Trades (W / L)** | 33 (9 / 24) | 42 (17 / 25) | **38 (12 / 26)** |
| **LONG Win Rate** | 27.27% | 40.48% | **31.58%** |
| **LONG Gross / Net PnL** | +204.50 / -336.87 | +944.63 / +165.54 | **+778.11 / +29.82** |
| **LONG Fees / Slip / Fund (`EST`)** | 197.63 / 167.50 / 176.27 | 356.33 / 301.97 / 120.82 | **326.83 / 276.92 / 144.54** |
| **LONG Profit Factor** | 0.870 | 1.071 | **1.011** |
| **Exhausted Trend Losses (`cnt / $`)** | 13 / 1,387.11 | 5 / 524.14 | **5 / 533.27** |
| **SHORT Trades (WR)** | 28 (39.29%) | 39 (35.90%) | **27 (40.74%)** |
| **SHORT Net PnL (PF)** | +1,062.88 (1.569) | -86.56 (0.966) | **+1,168.63 (1.669)** |
| **SHORT Fees / Slip / Fund (`EST`)** | 108.37 / 91.84 / 141.28 | 132.62 / 112.33 / 141.78 | **101.40 / 85.92 / 155.03** |
| **Overall Trades** | 61 | 81 | **65** |
| **Overall Net PnL (PF)** | +726.01 (1.163) | +78.98 (1.016) | **+1,198.45 (1.266)** |
| **Maximum Drawdown** | 4.10% | 4.49% | **3.60%** |

- **SHORT Trade Verification:** Standalone SHORT is **100% identical** (`Standalone SHORT exact match vs S4.4: True`). In the shared portfolio, Stage 42 took `27` SHORTs vs `28` in Original S4.4 (`1` SHORT trade was blocked by an open Stage 42 LONG position).

---

## 2. IS / OOS & 4-Fold Walk-Forward Validation

| Window | Original S4.4 (`1:3 No-BE`) | Stage 41 Exp F (`1:2 BE18`) | Stage 42 Exp F (`1:3 No-BE`) |
|---|---:|---:|---:|
| `IS_2025 (2025-05-06..2025-12-31)` | +712.26 (PF 1.546, DD 2.96%) | +172.87 (PF 1.083, DD 2.77%) | **+391.56** (PF 1.179, DD 3.42%) |
| `OOS_2026 (2026-01-01..2026-12-08)` | +121.79 (PF 1.041, DD 4.10%) | +14.83 (PF 1.006, DD 4.49%) | **+904.08** (PF 1.415, DD 3.60%) |
| `WF1 (2025-05-06..2025-09-30)` | +208.57 (PF 1.273) | -151.61 (PF 0.896) | **-273.84** (PF 0.835) |
| `WF2 (2025-10-01..2026-02-28)` | +1,015.99 (PF 1.959) | +666.77 (PF 1.565) | **+1,523.80** (PF 3.032) |
| `WF3 (2026-03-01..2026-07-31)` | -6.86 (PF 0.994) | -166.24 (PF 0.821) | **+97.47** (PF 1.118) |
| `WF4 (2026-08-01..2026-12-08)` | -542.04 (PF 0.591) | -432.38 (PF 0.700) | **-196.26** (PF 0.839) |

- In `OOS_2026`, **both** Stage 42 LONG (`+56.16`) and SHORT (`+847.92`) were positive (`+904.08` combined, `PF 1.415`).

---

## 3. Recommendation: **Do NOT Deploy Live Yet (`PAPER TEST CANDIDATE / RESEARCH FURTHER`)**

- Stage 42 (`Exp F + 1:3 No-BE`) is the strongest combined variant tested (`+1,198.45 USDT`, `PF 1.266`, `MaxDD 3.60%`, positive in both `IS_2025` `+391.56` and `OOS_2026` `+904.08`).
- **Why not live deployment yet:**
  1. `LONG` itself is only `+29.82 USDT` (`PF 1.011`) after `$748.29` in estimated costs.
  2. `2` of `4` walk-forward folds (`WF1 -273.84`, `WF4 -196.26`) are negative.
  3. All Futures fees, slippage, and funding are `ESTIMATED`, and `2026` data was already inspected in Stage 41 filter selection (requiring fresh forward paper testing on unseen live market data).
