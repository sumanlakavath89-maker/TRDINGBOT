# Stage 47 — Forward Paper Trading Validation (Combined LONG Model B + Original SHORT)

**Date:** 2026-12-15  
**Mode:** Strictly Paper Trading Only (`PAPER_ONLY = True`; zero live orders, zero modifications to Stage 42–46, Original S4.4, `strategy.py`, `backtester.py`, or `bot.db`)  
**Locked Strategies:**
- **LONG:** Stage 45 Model B (`Bullish 4H` + `ema20_pullback` + `ADX Momentum` + `EMA20 Ext <= 1.5 ATR` + `4H EMA50/EMA200 sep <= 4.0%`).
- **SHORT:** Original S4.4 (`Bearish 4H` + `breakout_volume` + `ADX > 20`).
**Configuration:** `B-BTC_USDT` Futures, `20,000.00 USDT` initial paper capital, `0.5%` risk/trade incl. charges, `1:3 RR`, Breakeven `Disabled`, `5%` UTC daily loss limit, `ESTIMATED` costs (`0.05%`/side base fee + `18%` GST, `0.05%`/side slippage, `0.01%`/8h funding).

---

## 1. Forward Observation Window (`2026-12-08 05:00` to `2026-12-15 14:00 UTC`)

| Metric | Forward Paper Result | Stage 46 Historical Benchmark |
|---|---:|---:|
| **Calendar Days Observed** | **7.38 days** (Target: >= 60 days) | 581 days (`2025-05-06..2026-12-08`) |
| **Closed Trades** | **0** (Target: >= 30 trades) | 49 (22 LONG, 27 SHORT) |
| **Open Position (MTM)** | 1 `SHORT` (`+39.67 USDT` unrealized) | — |
| **MTM Final Equity** | **20,039.67 USDT** (+0.20%) | 22,238.75 USDT (+11.19%) |
| **Max Drawdown (MTM)** | **0.54%** | 3.20% |
| **Profit Factor / Win Rate** | N/A (0 closed trades) | 1.725 / 42.86% |

### Active Forward Position & Signal Log (`stage47_signals.csv`)
- **Executed Trade (Open):** `SHORT` opened at **`46,304.68`**, SL **`48,928.34`**, TP **`38,433.70`**, Qty **`0.036664 BTC`**, Risk **`$100.00`** (`0.5%`), unrealized MTM equity **`20,039.67 USDT`** (`MFE = 1.002 R`, `MAE = 0.930 R`).
- **Rejected / Blocked Signals (`16`):**
  - `9` `rejected_bearish_SHORT_ema20_pullback` (locked Original S4.4 SHORT requires `breakout_volume`).
  - `7` `blocked_open_position_or_same_bar` (prevented overlapping/duplicate orders).

---

## 2. Final Decision: **`B. Needs more observation`**

Only **7.38 calendar days** and **0 closed trades** (1 open SHORT) have elapsed since the `2026-12-08` historical cutoff, far short of the **60-day / 30-closed-trade** requirement. Continue running `stage47_paper_validator.py` on new closed CoinDCX `1H` candles until both thresholds are reached. Never switch to live trading automatically.
