# S4.1 — BTC Futures Directional Performance Investigation (1:3 RR, No Breakeven)

**Date:** 2026-12-13  
**Instrument:** `B-BTC_USDT` Futures (CoinDCX genuine 1H & resampled 4H candles, `2025-05-06` to `2026-12-08`)  
**Configuration:** Initial Capital `20,000.00 USDT`, Risk `0.5%` per trade incl. charges, Target `3R`, Breakeven `Disabled`, Daily Loss Limit `5%` UTC  
**Cost Classification (`ESTIMATED`):** `0.059%`/side taker fee (incl. 18% GST), `0.05%`/side slippage, `0.01%`/8h funding.

---

## 1. LONG vs. SHORT Performance Summary (Combined & Standalone)

| Run / Direction | Trades | Wins / Losses | Win Rate | Gross PnL | Fees | Slippage | Funding | Net PnL | PF | Avg R (Net) | Expectancy | Avg Hold | Avg SL Dist | Max DD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Combined LONG** | 12 | 3 / 9 | 25.00% | -42.99 | 66.32 | 56.21 | 109.70 | **-275.20** | 0.712 | -0.227 R | -22.93 | 308.0h | 2.796% | 3.58% |
| **Combined SHORT** | 14 | 6 / 8 | 42.86% | +928.38 | 47.89 | 40.60 | 197.13 | **+642.74** | 1.674 | +0.469 R | +45.91 | 696.3h | 3.937% | 2.67% |
| **Combined All** | 26 | 9 / 17 | 34.62% | +885.39 | 114.21 | 96.81 | 306.83 | **+367.54** | 1.192 | +0.148 R | +14.14 | 517.1h | 3.411% | 4.18% |
| **Standalone LONG** | 23 | 7 / 16 | 30.43% | +401.70 | 102.47 | 86.86 | 217.38 | **-4.96** | 0.997 | +0.004 R | -0.22 | 354.1h | 3.464% | 4.01% |
| **Standalone SHORT** | 16 | 5 / 11 | 31.25% | +402.66 | 46.80 | 39.67 | 224.88 | **+91.28** | 1.076 | +0.064 R | +5.70 | 618.9h | 4.267% | 3.87% |

### Critical Discovery: Combined vs. Standalone Divergence
- In the combined run, SHORT appears strong (`+642.74 USDT`, `PF 1.674`) and LONG appears weak (`-275.20 USDT`, `PF 0.712`).
- **When tested independently without cross-direction slot blocking:**
  - `Standalone LONG` (`23` trades) generated `+401.70 USDT` gross and broke even net (`-4.96 USDT`, `PF 0.997`).
  - `Standalone SHORT` (`16` trades) dropped from `+642.74` down to **`+91.28 USDT` (`PF 1.076`)**!
- **Why:** In the combined run, an open LONG trade happened to block losing SHORT entries in 2025, while open SHORTs in 2026 blocked LONG entries. Neither direction exhibits strong standalone edge once position-blocking luck is removed.

---

## 2. Chronological Out-of-Sample (OOS) Validation (IS 2025 vs. OOS 2026)

| Period | Side | Trades | Wins | Win Rate | Gross PnL | Total Costs | Net PnL | Avg Hold (h) | Avg MFE (R) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **IS (2025)** | LONG | 8 | 3 | 37.50% | +326.33 | 184.37 | **+141.97** | 392.75 | 1.86 |
| **IS (2025)** | SHORT | 8 | 2 | 25.00% | -10.05 | 136.28 | **-146.34** | 338.12 | 1.62 |
| **OOS (2026)** | LONG | 4 | 0 | 0.00% | -369.32 | 47.84 | **-417.17** | 138.50 | 0.39 |
| **OOS (2026)** | SHORT | 6 | 4 | 66.67% | +938.43 | 149.35 | **+789.08** | 1,173.83 | 2.85 |

- **Regime-flip instability:** In 2025 (IS), LONG was profitable (`+141.97`) and SHORT lost money (`-146.34`). In 2026 (OOS), LONG lost every trade (`0/4`, `-417.17`) while SHORT won `4/6` (`+789.08`) during the BTC selloff. Neither direction is consistently profitable across both periods.

---

## 3. Regime, Entry-Type, Session & Weekday Breakdown (Combined Run)

- **By Market Regime (Causal 4H EMA50/EMA200):**
  - `BEAR_TREND` (SHORT only): `8` trades, `4` wins (`50.0%`), `+730.48` gross, **`+540.17` net**, avg hold `1,033.0h`.
  - `BULL_TREND` (LONG only): `9` trades, `2` wins (`22.22%`), `-99.78` gross, **`-270.50` net**, avg MFE `1.16R`.
  - `CHOP_TRANSITION`: LONG `3` trades (`1` win, `-4.70` net); SHORT `6` trades (`2` wins, `+102.57` net).
- **By Entry Type:**
  - `breakout_volume`: LONG `2` trades (`0` wins, `-230.56` net, avg MFE `0.60R`); SHORT `9` trades (`4` wins, `44.44%`, `+499.59` net).
  - `ema20_pullback`: LONG `10` trades (`3` wins, `30.0%`, `+147.42` gross, **`-44.64` net** after `192.05` costs); SHORT `5` trades (`2` wins, `40.0%`, `+143.15` net, avg hold `1,231.2h`).
- **By IST Trading Session:**
  - `NY (18:30–02:30 IST)`: SHORT `5` trades (`4` wins, `80.0%`, **`+865.85` net**); LONG `7` trades (`2` wins, `-29.24` net).
  - `Asia (05:30–13:30 IST)`: LONG `2` trades (`0` wins, `-230.56` net); SHORT `7` trades (`2` wins, `-15.20` net).
  - `London (13:30–18:30 IST)`: LONG `3` trades (`1` win, `-15.40` net); SHORT `1` trade (`0` wins, `-100.10` net).
  - `Off-Hours (02:30–05:30 IST)`: SHORT `1` trade (`0` wins, `-107.81` net).
- **By Weekday (IST Entry):**
  - LONG: `Wednesday` (`5` trades, `0` wins, `-520.19` net) and `Monday` (`2` trades, `0` wins, `-211.00` net) drove losses, while `Thursday` (`3` trades, `3` wins, `+681.29` net) accounted for all LONG winners.
  - SHORT: `Friday` (`3` trades, `2` wins, `+437.40` net) was strongest; `Sunday` (`2` trades, `0` wins, `-282.35` net, avg hold `2,794.0h`) was worst.

---

## 4. Losing Trades, Stop Distance, Holding Duration & Cost Sensitivity

- **Why LONG lost (`-275.20 USDT` combined):**
  1. **Tighter stops = larger notionals = higher fee/slippage drag:** LONG avg SL distance was `2.796%` vs `3.937%` for SHORT, so LONG paid **`122.53 USDT` in fees+slippage** on 12 trades (vs `88.49 USDT` on 14 SHORT trades) — turning a nearly flat `-42.99` gross into `-275.20` net.
  2. **`BULL_TREND` follow-through failure:** `9` LONG entries in `BULL_TREND` had only `22.22%` WR (`-99.78` gross, `-270.50` net).
  3. **`Wednesday` & `2026 OOS` sweep losses:** `5/5` Wednesday LONGs lost (`-520.19`), and `4/4` 2026 OOS LONGs lost (`-417.17`, avg MFE `0.39R`).
- **Why SHORT lost on losing trades:**
  - `8` losing SHORTs averaged `3.937%` SL distance and extreme holds (including a `5,582h` Sunday SHORT that paid `~$80` funding after reaching `2.96R` MFE without BE).
- **Cost Sensitivity (`ESTIMATED` Multipliers):**

| Cost Mult | Combined Net | LONG Net | SHORT Net |
|---:|---:|---:|---:|
| `0.0x` (Gross) | +999.88 | -13.84 | +1,013.72 |
| `0.5x` (`ESTIMATED`) | +666.58 | -154.26 | +820.84 |
| `1.0x` (`ESTIMATED`) | +367.54 | -275.20 | +642.74 |
| `1.5x` (`ESTIMATED`) | +96.10 | -381.27 | +477.37 |
| `2.0x` (`ESTIMATED`) | -152.52 | -475.63 | +323.11 |
| `2.5x` (`ESTIMATED`) | -381.84 | -560.53 | +178.69 |

---

## 5. S4.1 Validation Verdict & Recommendations

- **Verdict:** **`INCONCLUSIVE`**
  - **Insufficient sample size:** Only `12` LONG and `14` SHORT trades (`26` total) over 19 months.
  - **IS/OOS directional instability:** LONG was profitable in 2025 IS (`+141.97`) while SHORT lost (`-146.34`), and the exact opposite occurred in 2026 OOS (LONG `-417.17`, SHORT `+789.08`).
  - **Slot-blocking artifact:** Standalone SHORT drops from `+642.74` (`PF 1.674`) to `+91.28 USDT` (`PF 1.076`), while standalone LONG improves from `-275.20` to `-4.96 USDT` (`PF 0.997`).
- **Recommendation:** **Do NOT disable LONG trades** and **do NOT deploy SHORT-only live** based on these 26 trades. Evidence does not yet support a repeatable directional edge in either direction without addressing `500+ hr` holding times and low trade frequency.

---

## 6. Deliverables (`backtest_results/s4_1_btc_directional/`)
- `S4_1_REPORT.md`
- `s4_1_summary.json`
- `s4_1_btc_forensic_trades.csv`
- `s4_1_monthly_directional.csv`
- `s4_1_by_period.csv`, `s4_1_by_regime.csv`, `s4_1_by_entry_type.csv`, `s4_1_by_session_ist.csv`, `s4_1_by_weekday.csv`
- `s4_1_cost_sensitivity.csv`
- `s4_1_equity_and_drawdown.png`
