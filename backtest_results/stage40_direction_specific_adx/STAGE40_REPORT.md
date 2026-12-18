# Stage 40 — Direction-Specific ADX Filter Backtest

**Date:** 2026-12-13  
**Mode:** Strictly Read-Only Research Backtest  
**Entry Rules Tested:**
- **LONG:** `Bullish 4H` + `ema20_pullback` + **`20 <= ADX(14) <= 27`**
- **SHORT:** `Bearish 4H` + `breakout_volume` + **`25 <= ADX(14) <= 35`**
- All S4.4 settings preserved (`B-BTC_USDT` Futures, `2025-05-06..2026-12-08`, `20,000 USDT`, `0.5%` risk incl. charges, `3R` TP, Breakeven `Disabled`, `5%` UTC daily loss limit, `ESTIMATED` costs: `0.059%`/side fee, `0.05%`/side slip, `0.01%`/8h funding).

---

## 1. Comparison: S4.4 Original vs. Stage 39 vs. Stage 40

| Configuration | Trades (L / S) | Wins | Win Rate | Gross PnL | Fees | Slippage | Funding | Net PnL | PF | Expectancy | Max DD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **S4.4 Original (`ADX > 20`)** | 61 (33 / 28) | 20 | 32.79% | +1,608.87 | 306.00 | 259.34 | 317.55 | **+726.01** | 1.163 | +11.90 | 4.10% |
| **Stage 39 (`ADX 20–30`)** | 78 (50 / 28) | 22 | 28.21% | +806.34 | 507.32 | 429.93 | 297.04 | **-427.92** | 0.926 | -5.49 | 7.77% |
| **Stage 40 Combined** | 77 (47 / 30) | 20 | 25.97% | +137.62 | 470.46 | 398.70 | 247.80 | **-979.34** | 0.830 | -12.72 | 6.86% |
| ↳ `S40 Combined LONG slice` | 47 (47 / 0) | 12 | 25.53% | +38.91 | 363.09 | 307.72 | 156.61 | **-788.53** | 0.778 | -16.78 | — |
| ↳ `S40 Combined SHORT slice` | 30 (0 / 30) | 8 | 26.67% | +98.71 | 107.37 | 90.98 | 91.19 | **-190.81** | 0.914 | -6.36 | — |
| `S40 Standalone LONG (20–27)` | 47 (47 / 0) | 12 | 25.53% | +36.56 | 364.01 | 308.48 | 156.78 | **-792.69** | 0.777 | -16.87 | 5.38% |
| `S40 Standalone SHORT (25–35)` | 30 (0 / 30) | 8 | 26.67% | +103.03 | 110.35 | 93.53 | 93.50 | **-194.33** | 0.914 | -6.48 | 3.95% |

---

## 2. Reconciliation, Rejected Signals & Open Positions at End

- **Standalone vs. Combined Reconciliation:**
  - `S40_Standalone_LONG` (`47` tr, `-792.69`) + `S40_Standalone_SHORT` (`30` tr, `-194.33`) = `77` closed trades (`-987.02`).
  - `S40_Combined` = `47` LONG (`-788.53`) + `30` SHORT (`-190.81`) = `77` closed trades (**`-979.34 USDT`**; `$7.68` difference is solely equity compounding on position sizing).
- **Signal Log:** `185` `rejected_LONG_adx_out_of_range`, `127` `rejected_SHORT_adx_out_of_range`, `584` `rejected_bearish_SHORT_ema20_pullback`, `123` `rejected_bullish_LONG_breakout_volume`, `303` `rejected_sideways_regime`, `215` `blocked_open_position_or_same_bar`, `78` `executed`.
- **Open Positions at End (`2026-12-08 04:00 UTC`, Mark `47,033.53`, Separate from Closed PnL):**
  - `S40_Combined`: `1` open `SHORT` (opened `2026-12-03 09:00 UTC` @ `53,039.40`, `0.012747 BTC`): unrealized gross `+76.56`, est. fees/slip/funding `2.36`, **unrealized net `+74.20 USDT`**.
  - `S4_4_Orig_Combined`: `1` open `SHORT` @ `53,039.40` (`0.01389 BTC`): unrealized net **`+80.85 USDT`**.
  - `S39_ADX_20_30_Combined`: `1` open `SHORT` @ `49,005.20` (`0.018974 BTC`): unrealized net **`+34.47 USDT`**.

---

## 3. Walk-Forward & Cost Sensitivity

| Window | S4.4 Original Net (Trades, WR, PF) | Stage 40 Combined Net (Trades, WR, PF) |
|---|---|---|
| `WF1 (2025-05-06..2025-09-30)` | +208.57 (11 tr, 36.4%, PF 1.273) | **-904.27** (22 tr, 18.2%, PF 0.509) |
| `WF2 (2025-10-01..2026-02-28)` | +1,015.99 (18 tr, 44.4%, PF 1.959) | **+519.41** (22 tr, 36.4%, PF 1.359) |
| `WF3 (2026-03-01..2026-07-31)` | -6.86 (17 tr, 29.4%, PF 0.994) | **+184.92** (15 tr, 33.3%, PF 1.175) |
| `WF4 (2026-08-01..2026-12-08)` | -542.04 (16 tr, 18.8%, PF 0.591) | **-760.73** (18 tr, 16.7%, PF 0.498) |

| Cost Multiplier (`ESTIMATED`) | S4.4 Original Net (PF, DD) | Stage 40 Combined Net (PF, DD) |
|---|---|---|
| `1.0x` | +726.01 (1.163, 4.10%) | **-979.34** (0.830, 6.86%) |
| `1.5x` | +237.96 (1.053, 4.92%) | **-1,440.65** (0.749, 8.10%) |
| `2.0x` | -194.07 (0.957, 5.66%) | **-1,836.61** (0.681, 9.88%) |

---

## 4. Final Verdict: **`REJECT`**

Direction-specific ADX filtering (`LONG 20–27`, `SHORT 25–35`) rejected `312` signals (`185` LONG + `127` SHORT), which unblocked the single-position slot and increased total trades (`77` vs `61`) into choppy reversals. Both standalone LONG (`-792.69`) and standalone SHORT (`-194.33`) lost money, and combined net PnL dropped to **`-979.34 USDT`** (`PF 0.830`, `MaxDD 6.86%`).
