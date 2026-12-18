# Stage 41 — Reduce LONG Exhausted Trend Losses (`ADX >= 25`)

**Date:** 2026-12-15  
**Mode:** Strictly Read-Only Research (Original S4.4, Stage 38–40, `strategy.py`, `backtester.py`, and `bot.db` untouched)  
**Benchmark:** `B-BTC_USDT` Futures, `2025-05-06` to `2026-12-08`, `20,000.00 USDT` capital, `0.5%` risk/trade incl. charges, `5%` UTC daily loss limit, `ESTIMATED` Futures costs (`0.059%`/side fee, `0.05%`/side slip, `0.01%`/8h funding). Experiments A–F use `1:2 RR, +1.8R BE` per Stage 41 spec; `Original S4.4 (1:3 No-BE)` is shown alongside for full transparency.

---

## 1. Forensic Analysis of the 13 `exhausted_trend_adx_ge25` LONG Losses (`-1,387.11 USDT`)

Extracted from `s4_4_regime_adaptive` (`stage41_exhausted_13_forensics.csv`):
- **ADX Direction:** **`10 of 13` (`76.9%`) had FALLING ADX** (`adx_slope_3b < -0.5`, mean `adx_slope_3b = -1.564`), and only `3` had rising ADX.
- **Means across the 13 trades:** `adx14 = 35.12`, `ema20_dist_atr = 1.041`, `pullback_depth_atr = 0.547`, `candle_body_ratio = 0.359` (weak/wicky), `vol_ratio = 1.108x`, `hold_hrs = 44.15h`, `mae_r = 1.141`, `mfe_r = 0.373`, `net_pnl = -106.70 USDT` (`-1,387.11 USDT` total).
- **Root Cause:** These losses were **not** caused by high ADX alone—they occurred when ADX was already peaking and **rolling over downward** (`falling ADX`) with weak candle bodies (`0.359`), leading to immediate reversal (`0.373R` avg MFE).

---

## 2. Experiment Comparison Table (A–F at `1:2 RR, +1.8R BE` vs. Original S4.4 `1:3 No-BE`)

| Metric | Orig S4.4 (`1:3 No-BE`) | Exp A (`1:2 BE18` Base) | Exp B (`ADX Mom`) | Exp C (`Ext<=1.5ATR`) | Exp D (`Body>=0.45`) | Exp E (`EMA20 Slope>0`) | Exp F (`B + C`) |
|---|---:|---:|---:|---:|---:|---:|---:|
| **LONG trades** | 33 | 38 | 40 | 49 | 43 | 40 | **42** |
| **LONG win rate** | 27.27% | 31.58% | 32.50% | 34.69% | 30.23% | 30.00% | **40.48%** |
| **LONG net PnL** | -336.87 | -764.52 | -742.23 | -514.55 | -999.30 | -857.22 | **+165.54** |
| **LONG profit factor** | 0.870 | 0.715 | 0.733 | 0.833 | 0.673 | 0.692 | **1.071** |
| **Exhausted losses (`cnt / $`)** | 13 / 1,387.11 | 13 / 1,319.80 | 9 / 926.36 | 21 / 2,112.39 | 15 / 1,520.65 | 14 / 1,419.10 | **5 / 524.14** |
| **SHORT trades / net PnL** | 28 / +1,062.88 | 38 / +8.73 | 38 / +7.89 | 39 / -86.96 | 39 / -89.04 | 38 / +8.09 | 39 / -86.56 |
| **Overall net PnL** | **+726.01** | -755.79 | -734.34 | -601.51 | -1,088.34 | -849.13 | **+78.98** |
| **Maximum drawdown** | 4.10% | 6.01% | 5.90% | 5.27% | 7.93% | 6.47% | **4.49%** |

- **SHORT Model Verification:** SHORT entry logic, indicators, SL/TP, and sizing were untouched. Standalone SHORT is 100% identical across `A–F`; in the shared portfolio, changing LONG entries shifted `1` SHORT slot (`38` vs `39` trades) between `A/B/E` and `C/D/F`. Notice also that `1:2 +1.8R BE` reduced SHORT net PnL from `+1,062.88` (`1:3 No-BE`) to `+8.73 / -86.56 USDT`.

---

## 3. Out-of-Sample Validation (`IS 2025` vs. `OOS 2026`)

| Experiment | `IS 2025` LONG Net (PF) | `OOS 2026` LONG Net (PF) | `IS 2025` Overall | `OOS 2026` Overall |
|---|---:|---:|---:|---:|
| `Orig_S4_4_1to3_NoBE` | +185.51 (1.338) | -507.14 (0.744) | +712.26 | +121.79 |
| `A_Baseline_1to2_BE18` | -102.01 (0.903) | -670.42 (0.594) | -128.93 | -525.94 |
| `B_ADX_Momentum` | -278.62 (0.793) | -473.42 (0.675) | -307.18 | -327.81 |
| `C_EMA20_Ext_1_5ATR` | -122.47 (0.893) | -397.14 (0.798) | -148.39 | -350.54 |
| `D_Pullback_Body045` | -106.26 (0.899) | -903.87 (0.553) | -133.35 | -858.16 |
| `E_EMA20_Slope_Pos` | -97.68 (0.907) | -768.42 (0.563) | -124.56 | -624.63 |
| **`F_Combined_Best (B+C)`** | **+197.91 (1.188)** | **-32.27 (0.975)** | **+172.87** | **+14.83** |

---

## 4. Final Decision: **`RESEARCH FURTHER` (Do NOT Deploy Live)**

- **Within `1:2 +1.8R BE`**, **Experiment F (`B_ADX_Momentum + C_EMA20_Ext_1_5ATR`)** clearly outperformed Experiment A:
  - Cut `exhausted_trend_adx_ge25` losses by **`60.3%`** (`1,319.80 -> 524.14 USDT`, `13 -> 5` trades).
  - Improved LONG net PnL from `-764.52` (`PF 0.715`) to **`+165.54 USDT` (`PF 1.071`, `40.48%` WR)** and cut OOS 2026 LONG losses from `-670.42` to **`-32.27 USDT` (`PF 0.975`)**.
- **Why not recommend deployment yet:** `F` is still slightly negative on LONG in OOS 2026 (`-32.27 USDT`, `PF 0.975`), and switching the shared portfolio from `1:3 No-BE` to `1:2 +1.8R BE` wiped out SHORT's `+1,062.88` edge (`+8.73 / -86.56`). Next research step should test `F`'s LONG filter (`B + C`) under `1:3 No-BE` (keeping SHORT at `1:3 No-BE`).
