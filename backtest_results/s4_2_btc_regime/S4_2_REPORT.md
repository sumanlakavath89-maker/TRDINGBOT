# S4.2 — BTC Futures Market Regime & Entry Quality Investigation

**Date:** 2026-12-13  
**Mode:** Strictly Read-Only Research & Validation  
**Frozen Baseline:** `B-BTC_USDT` Futures, `2025-05-06` to `2026-12-08`, `20,000.00 USDT` initial capital, `0.5%` risk/trade incl. charges, `1:3 RR`, Breakeven `Disabled`, `5%` UTC daily loss limit.  
**Cost Assumptions (`ESTIMATED`):** `0.059%`/side taker fee (incl. 18% GST), `0.05%`/side slippage, `0.01%`/8h funding.

---

## 1. Independent LONG, SHORT & Combined Performance

| Run Mode | Trades | Wins / Losses | Win Rate | Gross PnL | Fees | Slippage | Funding | Net PnL | PF | Expectancy | Avg R | Max DD | Avg Hold | Avg SL |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Standalone LONG** | 23 | 7 / 16 | 30.43% | +401.70 | 102.47 | 86.86 | 217.38 | **-4.96** | 0.997 | -0.22 | +0.004 R | 4.01% | 354.1h | 3.464% |
| **Standalone SHORT** | 16 | 5 / 11 | 31.25% | +402.66 | 46.80 | 39.67 | 224.88 | **+91.28** | 1.076 | +5.70 | +0.064 R | 3.87% | 618.9h | 4.267% |
| **Combined (L+S)** | 26 | 9 / 17 | 34.62% | +885.39 | 114.21 | 96.81 | 306.83 | **+367.54** | 1.192 | +14.14 | +0.148 R | 4.18% | 517.1h | 3.411% |

- When tested independently without cross-direction slot blocking, **both directions are near breakeven** over 19 months (`Standalone LONG: -4.96 USDT`, `Standalone SHORT: +91.28 USDT`), demonstrating that the combined `+367.54 USDT` result relies heavily on slot-blocking interactions.

---

## 2. Audit of S4.1 Zero-Cost Calculation (`+999.88` vs `+885.39` Gross)

- **Audit Finding:** **Confirmed mathematically accurate (not a bug).**
  - In the `0.5%` risk-including-charges formula, `qty = min((eq * 0.005) / (r_dist + (entry + stop) * ch_rate), eq * 3.0 / entry)`, where `ch_rate = (fee + slip) / 100`.
  - At `0.0x` cost (`ch_rate = 0`), no risk budget is reserved for fees/slippage, raising average position size across the exact same `26` trades from **`0.037752 BTC`** (`1.0x`) to **`0.043186 BTC`** (`0.0x`, `+14.4%`), and compounding post-win equity slightly higher.
  - Consequently, gross PnL rises from **`+885.39 USDT`** (`1.0x`) to **`+999.88 USDT`** (`0.0x`).

---

## 3. Causal Market Regime & Rolling Volatility Analysis

### A. Causal 4H Regime at Entry (`Bullish`, `Bearish`, `Sideways`)
*(Defined strictly at entry using closed 4H candles: `Bullish` = `C > EMA50 > EMA200`; `Bearish` = `C < EMA50 < EMA200`; `Sideways` = transitional/misaligned `4H EMAs` while `strategy.evaluate` still sees `C` above/below both EMAs.)*

| Run Mode | Regime | Trades | Wins | Win Rate | Gross PnL | Total Costs | Net PnL | PF | Avg Hold | Avg MFE (R) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Standalone LONG** | Bullish | 9 | 2 | 22.22% | -117.42 | 201.50 | **-318.91** | 0.599 | 641.4h | 1.483 |
| **Standalone LONG** | Sideways | 14 | 5 | 35.71% | +519.12 | 205.21 | **+313.95** | 1.338 | 169.4h | 1.439 |
| **Standalone SHORT** | Bearish | 7 | 3 | 42.86% | +491.86 | 138.99 | **+352.86** | 1.858 | 873.3h | 1.627 |
| **Standalone SHORT** | Sideways | 9 | 2 | 22.22% | -89.20 | 172.36 | **-261.58** | 0.666 | 421.1h | 1.383 |
| **Combined** | Bearish | 8 | 4 | 50.00% | +730.48 | 190.29 | **+540.17** | 2.028 | 1,033.0h | 2.389 |
| **Combined** | Bullish | 9 | 2 | 22.22% | -99.78 | 170.73 | **-270.50** | 0.638 | 366.8h | 1.161 |
| **Combined** | Sideways | 9 | 3 | 33.33% | +254.69 | 156.83 | **+97.87** | 1.154 | 208.8h | 1.888 |

### B. Causal Rolling Volatility (`ATR(14)/Close` vs Trailing 720-bar Terciles)
| Run Mode | Volatility | Trades | Wins | Win Rate | Gross PnL | Net PnL | PF | Avg SL | Avg MFE (R) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Standalone LONG** | Low | 8 | 2 | 25.00% | -29.22 | -147.04 | 0.763 | 2.519% | 1.036 |
| **Standalone LONG** | Medium | 9 | 5 | 55.56% | +1,014.69 | **+824.29** | 2.954 | 2.908% | 2.138 |
| **Standalone LONG** | High | 6 | 0 | 0.00% | -583.77 | **-682.21** | 0.000 | 5.556% | 0.993 |
| **Standalone SHORT** | Low | 2 | 0 | 0.00% | -185.64 | -203.45 | 0.000 | 2.904% | 0.435 |
| **Standalone SHORT** | Medium | 5 | 0 | 0.00% | -464.33 | -576.51 | 0.000 | 3.311% | 1.082 |
| **Standalone SHORT** | High | 9 | 5 | 55.56% | +1,052.63 | **+871.24** | 3.105 | 5.102% | 1.950 |

*(Caution: Sample sizes of 2–9 trades per volatility cell are far too small to treat any single cell as a validated deployable filter.)*

---

## 4. Entry Quality: `breakout_volume` vs. `ema20_pullback`

| Run Mode | Entry Type | Trades | Wins | Win Rate | Gross PnL | Net PnL | PF | Avg SL | Avg Hold | Avg MFE (R) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Standalone LONG** | `breakout_volume` | 12 | 3 | 25.00% | -13.32 | **-206.87** | 0.793 | 4.610% | 484.4h | 1.377 |
| **Standalone LONG** | `ema20_pullback` | 11 | 4 | 36.36% | +415.02 | **+201.91** | 1.279 | 2.213% | 211.9h | 1.543 |
| **Standalone SHORT** | `breakout_volume` | 12 | 5 | 41.67% | +775.33 | **+542.17** | 1.730 | 4.641% | 715.4h | 1.667 |
| **Standalone SHORT** | `ema20_pullback` | 4 | 0 | 0.00% | -372.67 | **-450.89** | 0.000 | 3.145% | 329.5h | 0.958 |
| **Combined** | `breakout_volume` | 11 | 4 | 36.36% | +456.88 | +269.03 | 1.340 | 4.040% | 436.5h | 1.844 |
| **Combined** | `ema20_pullback` | 15 | 5 | 33.33% | +428.51 | +98.51 | 1.088 | 2.949% | 576.1h | 1.751 |

---

## 5. 2025 vs. 2026 Reversal & Chronological Walk-Forward

- **Macro 4H Regime Shift:**
  - `2025`: `35.00%` Bullish, `30.28%` Bearish, `34.72%` Sideways.
  - `2026`: `27.02%` Bullish, **`38.98%` Bearish**, `34.00%` Sideways.
- **Chronological Walk-Forward (3 Windows):**

| Window | Standalone LONG | Standalone SHORT | Combined |
|---|---:|---:|---:|
| `WF1 (2025-05-06..2025-10-31)` | **+302.44** (10 tr, 40% WR, PF 1.466) | **-456.45** (4 tr, 0% WR, PF 0.000) | **-392.38** (13 tr, 23.1% WR, PF 0.635) |
| `WF2 (2025-11-01..2026-04-30)` | **-107.84** (8 tr, 25% WR, PF 0.824) | **+519.06** (2 tr, 100% WR) | **+519.06** (2 tr, 100% WR) |
| `WF3 (2026-05-01..2026-12-08)` | **+65.84** (9 tr, 33.3% WR, PF 1.102) | **+544.11** (12 tr, 41.7% WR, PF 1.701) | **+408.15** (27 tr, 33.3% WR, PF 1.212) |

---

## 6. Final Verdict: **`INCONCLUSIVE`**

- **Why `INCONCLUSIVE`:**
  1. **Weak standalone edge:** `Standalone LONG` (`-4.96 USDT`, `PF 0.997`) and `Standalone SHORT` (`+91.28 USDT`, `PF 1.076`) are both near breakeven over 19 months.
  2. **Small sample sizes across regimes:** Sub-regime and volatility slices contain only `2–14` trades, preventing statistically reliable regime selection.
  3. **Macro regime dependence:** `WF1` (2025) favored LONG (`+302.44`) and crushed SHORT (`-456.45`), while `WF2–WF3` (2026) flipped to favor SHORT (`+519.06`, `+544.11`) as Bearish 4H bars rose from `30.28%` to `38.98%`.
- **Deliverables (`backtest_results/s4_2_btc_regime/`):** `S4_2_REPORT.md`, `s4_2_summary.json`, `s4_2_trade_forensics.csv`, `s4_2_regime_comparison.csv`, `s4_2_volatility_comparison.csv`, `s4_2_entry_type_comparison.csv`, `s4_2_monthly.csv`, `s4_2_walkforward.csv`, `s4_2_equity_and_drawdown.png`.
