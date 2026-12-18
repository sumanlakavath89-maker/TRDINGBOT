# Stage 38 — Long vs. Short Losing Trade Analysis (S4.4 Forensics)

**Date:** 2026-12-13  
**Source:** `backtest_results/s4_4_regime_adaptive/s4_4_trade_forensics.csv` (Read-only; no strategy, parameters, or existing files modified.)

---

## 1. Entry Type & 4H Market Regime Breakdown

*(In `D_Adaptive_Combined`, `B_Bullish_LONG_Pullback`, and `C_Bearish_SHORT_Breakout`, entry type and regime are coupled by design; `A_Original_S4` shows all combinations.)*

| Config | Side | Entry Type | Regime | Trades | Win Rate | Net PnL | PF | Avg R | Avg Hold | Avg MFE (R) |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| `A_Original_S4` | LONG | `breakout_volume` | Bullish/Sideways | 2 | 0.00% | -230.56 | 0.000 | -1.135 R | 605.0h | 0.601 |
| `A_Original_S4` | LONG | `ema20_pullback` | Bullish/Sideways | 10 | 30.00% | -44.64 | 0.939 | -0.045 R | 248.6h | 1.526 |
| `A_Original_S4` | SHORT | `breakout_volume` | Bearish/Sideways | 9 | 44.44% | +499.59 | 1.890 | +0.566 R | 399.1h | 2.120 |
| `A_Original_S4` | SHORT | `ema20_pullback` | Bearish/Sideways | 5 | 40.00% | +143.15 | 1.366 | +0.294 R | 1,231.2h | 2.201 |
| `B_Bullish_LONG_Pullback` | LONG | `ema20_pullback` | Bullish | 36 | 25.00% | **-627.27** | 0.778 | -0.171 R | 140.9h | 1.338 |
| `C_Bearish_SHORT_Breakout` | SHORT | `breakout_volume` | Bearish | 27 | 40.74% | **+1,163.66** | 1.668 | +0.427 R | 227.7h | 1.732 |
| `D_Adaptive_Combined` | LONG | `ema20_pullback` | Bullish | 33 | 27.27% | **-336.87** | 0.870 | -0.091 R | 145.1h | 1.385 |
| `D_Adaptive_Combined` | SHORT | `breakout_volume` | Bearish | 28 | 39.29% | **+1,062.88** | 1.569 | +0.378 R | 196.0h | 1.694 |

- In `A_Original_S4` by regime: `LONG Bullish` (`9` tr, `22.22%` WR, `-270.50`, `PF 0.638`, `-0.295 R`), `LONG Sideways` (`3` tr, `33.33%` WR, `-4.70`, `PF 0.977`, `-0.021 R`), `SHORT Bearish` (`8` tr, `50.00%` WR, `+540.17`, `PF 2.028`, `+0.688 R`), `SHORT Sideways` (`6` tr, `33.33%` WR, `+102.57`, `PF 1.240`, `+0.176 R`).

---

## 2. ADX(14) Strength Breakdown

| Config | Side | ADX Band | Trades | Win Rate | Net PnL | PF | Avg R | Avg Hold | Avg MFE (R) |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| `D_Adaptive_Combined` | LONG | `20-25 (Weak)` | 15 | 46.67% | **+905.47** | 2.072 | +0.586 R | 55.7h | 1.940 |
| `D_Adaptive_Combined` | LONG | `25-35 (Moderate)` | 8 | 12.50% | **-491.50** | 0.344 | -0.574 R | 46.2h | 0.672 |
| `D_Adaptive_Combined` | LONG | `35+ (Strong)` | 10 | 10.00% | **-750.84** | 0.246 | -0.721 R | 358.3h | 1.123 |
| `D_Adaptive_Combined` | SHORT | `20-25 (Weak)` | 8 | 37.50% | +234.86 | 1.434 | +0.302 R | 110.8h | 1.709 |
| `D_Adaptive_Combined` | SHORT | `25-35 (Moderate)` | 11 | 45.45% | **+657.76** | 2.027 | +0.585 R | 90.8h | 1.860 |
| `D_Adaptive_Combined` | SHORT | `35+ (Strong)` | 9 | 33.33% | +170.26 | 1.248 | +0.192 R | 400.4h | 1.477 |
| `B_Bullish_LONG_Pullback` | LONG | `20-25 (Weak)` | 16 | 43.75% | **+774.58** | 1.838 | +0.483 R | 56.5h | 1.856 |
| `B_Bullish_LONG_Pullback` | LONG | `25-35 (Moderate)` | 10 | 10.00% | **-676.32** | 0.271 | -0.668 R | 58.4h | 0.723 |
| `B_Bullish_LONG_Pullback` | LONG | `35+ (Strong)` | 10 | 10.00% | **-725.53** | 0.253 | -0.721 R | 358.3h | 1.123 |
| `C_Bearish_SHORT_Breakout` | SHORT | `20-25 (Weak)` | 6 | 50.00% | +439.52 | 2.349 | +0.736 R | 183.8h | 2.139 |
| `C_Bearish_SHORT_Breakout` | SHORT | `25-35 (Moderate)` | 10 | 50.00% | +756.95 | 2.436 | +0.743 R | 99.4h | 1.999 |
| `C_Bearish_SHORT_Breakout` | SHORT | `35+ (Strong)` | 11 | 27.27% | **-32.81** | 0.963 | -0.028 R | 368.3h | 1.267 |

---

## 3. Exit Reason Breakdown (`stop` vs. `take_profit`)

Every closed trade in S4.4 exited via `stop` (`100%` of losses) or `take_profit` (`100%` of wins):
- **`D_Adaptive_Combined`:**
  - `LONG stop`: `24` trades (`0%` WR, `-2,589.45 USDT`, `-1.040 R` avg, `111.5h` avg hold, `0.654 R` avg MFE, `$99.75` funding).
  - `LONG take_profit`: `9` trades (`100%` WR, `+2,252.58 USDT`, `+2.440 R` avg, `234.8h` avg hold, `3.334 R` avg MFE).
  - `SHORT stop`: `17` trades (`0%` WR, `-1,869.00 USDT`, `-1.056 R` avg, `256.9h` avg hold, `0.669 R` avg MFE, `$100.22` funding).
  - `SHORT take_profit`: `11` trades (`100%` WR, `+2,931.88 USDT`, `+2.594 R` avg, `101.9h` avg hold, `3.277 R` avg MFE).

---

## 4. Worst-Performing Setups & Common Reasons They Lose

1. **Worst LONG Setups:**
   - **`Bullish 4H + ema20_pullback + ADX 35+ (Strong)`** (`D`: `10` tr, `10.0%` WR, **`-750.84 USDT`**, `PF 0.246`, `-0.721 R`; `B`: `10` tr, `-725.53`).
   - **`Bullish 4H + ema20_pullback + ADX 25-35 (Moderate)`** (`D`: `8` tr, `12.5%` WR, **`-491.50 USDT`**, `PF 0.344`, `-0.574 R`; `B`: `10` tr, `-676.32`).
   - **Combined `ADX >= 25` on Bullish LONG pullbacks** lost **`16/18` trades (`11.1%` WR, `-1,242.34 USDT`) in `D`**, whereas `ADX 20-25` won `7/15` (`+905.47 USDT`, `PF 2.072`).
   - In `A_Original_S4`, `LONG breakout_volume` lost `2/2` (`-230.56`, `-1.135 R`).
2. **Worst SHORT Setups:**
   - **`Bearish 4H + breakout_volume + ADX 35+ (Strong)`** in `C_Bearish_SHORT_Breakout` (`11` tr, `27.27%` WR, **`-32.81 USDT`**, `PF 0.963`, `-0.028 R`, `368.3h` avg hold, `$82.31` funding).
   - In `A_Original_S4`: `SHORT Sideways ema20_pullback ADX 35+` (`2` tr, `0%` WR, `-209.39`, `-1.045 R`) and `SHORT ADX 20-25` (`2` tr, `0%` WR, `-221.97`, `-1.111 R`).
3. **Common Path Reasons Losing Trades Fail (`stage38_losing_patterns.csv`):**
   - **Immediate entry rollover (`MFE < 0.5R`):** `14/24` (`58.3%`) of `D` LONG losses and `8/17` (`47.1%`) of `D` SHORT losses failed almost immediately without reaching `+0.5R`.
   - **Exhaustion / late-trend entries (`ADX >= 25` on LONG pullbacks, `ADX 35+` on SHORT breakouts):** Entering after 1H ADX is already elevated led to low MFE (`0.672R`–`1.267R`) and multi-week holds (`358h–400h`) with heavy funding drag (`$105.12` on `D` LONG `ADX 35+`).
   - **High-MFE reversals with breakeven disabled:** `5/24` `D` LONG losses and `3/17` `D` SHORT losses reached `>= 1.0R` MFE (including `1` LONG and `1` SHORT that reached `>= 2.0R` MFE) before reversing to full `-1.04R` / `-1.06R` stop-outs.

---

## 5. Deliverables (`backtest_results/stage38_s4_4_long_short_losses/`)
- `STAGE38_REPORT.md`
- `stage38_by_entry_type.csv`, `stage38_by_regime.csv`, `stage38_by_adx_band.csv`, `stage38_by_reason.csv`
- `stage38_setup_matrix.csv`, `stage38_losing_patterns.csv`
