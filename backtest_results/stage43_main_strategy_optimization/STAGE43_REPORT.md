# Stage 43 — Main Strategy Optimization and Robustness Improvement

**Date:** 2026-12-15  
**Mode:** Strictly Read-Only Research (Stage 42, Original S4.4, `strategy.py`, `backtester.py`, and `bot.db` untouched)  
**Stage 42 Baseline:** `B-BTC_USDT` Futures, `2025-05-06..2026-12-08`, `20,000.00 USDT` capital, `0.5%` risk/trade incl. charges, `1:3 RR`, Breakeven `Disabled`, `5%` UTC daily loss limit.  
- Net PnL: **`+1,198.45 USDT`**, PF **`1.266`**, MaxDD **`3.60%`**, LONG **`+29.82 USDT`** (`38` tr, PF `1.011`), SHORT **`+1,168.63 USDT`** (`27` tr, PF `1.669`).

---

## 1. IS/OOS Audit & Cost Breakdown (`ESTIMATED`)

- **IS/OOS Reconciliation Audit:**
  - **Continuous-equity attribution** (assigning all `65` closed trades from the single `2025-05-06..2026-12-08` run by entry year): `IS_2025` (`33` tr, **`+281.63 USDT`**) + `OOS_2026` (`32` tr, **`+916.82 USDT`**) = **`+1,198.45 USDT`** (**100% exact reconciliation**; every cost counted once).
  - **Why Stage 42's independent reset runs summed to `+1,295.64` (`+391.56` + `+904.08`):** Resetting equity to `20,000.00` flat on `2026-01-01` dropped the 1 boundary-crossing trade (`32 + 32 = 64` vs `65`) and reset compounding equity.
- **Separated `ESTIMATED` Trading Costs (Stage 42 `1.0x`):**
  - Base Trading Fees (`0.05%`/side): **`362.91 USDT`**
  - GST (`18%` of fee = `0.009%`/side): **`65.32 USDT`** (`428.23` total fees)
  - Slippage (`0.05%`/side): **`362.84 USDT`**
  - Funding (`0.01%`/8h): **`299.57 USDT`**
  - **Cost Sensitivity (`1.0x` / `1.5x` / `2.0x` `ESTIMATED`):** `+1,198.45` (`PF 1.266`, `DD 3.60%`) -> `+596.85` (`PF 1.132`, `DD 4.21%`) -> `+83.49` (`PF 1.018`, `DD 4.96%`).

---

## 2. Stage 42 LONG Forensic Analysis (`38` Trades: `12` Wins vs `26` Losses) & `WF1`/`WF4` Root Causes

- **LONG Win vs. Loss Means:**
  - `body_ratio`: Winners **`0.621`** vs Losers **`0.448`** (stronger bullish confirmation candles on wins).
  - `h4_ema50_200_sep_pct`: Winners **`2.568%`** vs Losers **`4.104%`** (losses occurred in more extended/mature 4H trends).
  - `h4_ema50_slope_5b_pct`: Winners `0.526%` vs Losers `0.692%`.
  - `ema20_dist_atr` (`0.587` vs `0.546`), `pullback_depth_atr` (`0.892` vs `0.918`), and `ema20_slope_3b_pct` (`0.035%` vs `0.035%`) were nearly identical.
- **Why `WF1` (`-273.84`) and `WF4` (`-196.26`) Lost:**
  - `WF1 (2025-05..09)`: `SHORT` lost `-187.15` (`5` tr) and `LONG` lost `-86.69` (`17` tr, `29.41%` WR, `3` exhausted-trend losses = `$309.97`).
  - `WF4 (2026-08..12)`: `SHORT` was profitable (`+231.00`, `5` tr), while **`LONG` collapsed to `-427.26 USDT` (`11` tr, `2` wins, `18.18%` WR, `PF 0.533`)**.

---

## 3. Single-Change LONG Experiments (`L1`–`L7`) vs. Stage 42 Control (`L0`)

| Experiment | LONG Tr | LONG WR | LONG Net | LONG PF | Standalone LONG Net (PF) | SHORT Net | Overall Net | Overall PF | Max DD | WF +Folds |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `L0_Stage42_Control` | 38 | 31.58% | +29.82 | 1.011 | -276.90 (0.908) | +1,168.63 | **+1,198.45** | 1.266 | 3.60% | 2 / 4 |
| `L1_Body_ge_040` | 34 | 32.35% | +140.90 | 1.058 | -177.64 (0.934) | +1,164.22 | +1,305.12 | 1.313 | 4.59% | 3 / 4 |
| `L2_Vol_ge_090` | 27 | 29.63% | -83.40 | 0.957 | -410.53 (0.816) | +1,133.63 | +1,050.23 | 1.288 | 5.17% | 3 / 4 |
| `L3_1H_EMA20_Slope_Pos` | 34 | 32.35% | +97.67 | 1.040 | -205.79 (0.925) | +1,176.44 | +1,274.11 | 1.301 | 3.95% | 2 / 4 |
| `L4_4H_EMA50_Slope_Pos` | 37 | 32.43% | +139.36 | 1.053 | -172.68 (0.941) | +1,171.09 | +1,310.45 | 1.298 | 3.42% | 2 / 4 |
| `L5_Pullback_Depth_le_1ATR` | 30 | 33.33% | +211.84 | 1.099 | -97.00 (0.960) | +1,179.19 | +1,391.03 | 1.358 | 4.31% | 2 / 4 |
| `L6_Min_SL_ge_1_2pct` | 28 | 28.57% | -104.68 | 0.951 | -309.21 (0.865) | +1,160.78 | +1,056.10 | 1.273 | 3.62% | 1 / 4 |
| `L7_ADX_lt_25_Only` | 37 | 29.73% | -219.16 | 0.919 | -534.46 (0.819) | +1,140.74 | +921.58 | 1.210 | 6.16% | 2 / 4 |

### Why No Experiment Passed Stage 43 Validation Targets
1. **Standalone LONG remained negative in EVERY variant (`L0`–`L7`):** Even the best single modification (`L5` `-97.00`, `L4` `-172.68`, `L1` `-177.64`) failed to turn standalone LONG positive (`PF 0.934–0.960`). Stage 42's `+29.82` combined LONG result relies on SHORT positions blocking some losing LONG signals.
2. **Stage 43 Targets Not Met:** Zero variants achieved `LONG PF > 1.15` (max `1.099` combined / `0.960` standalone), and zero variants achieved `4/4` positive walk-forward folds (`L1`/`L2` `3/4` still lost `-416.55` / `-893.05` in `WF1`; `L4` still lost `-273.84` in `WF1` and `-91.61` in `WF4`).
3. **Only `L4_4H_EMA50_Slope_Pos` beat Stage 42 on MaxDD (`3.42%` vs `3.60%`)**, and its `1`-trade difference (`37` vs `38` LONGs) is too small to justify altering the frozen Stage 42 baseline without overfitting.

---

## 4. Final Decision: **Retain Stage 42 Unchanged**

Per Stage 43 governance (*"If no experiment genuinely improves robustness, retain Stage 42 unchanged"*), **Stage 42 (`+1,198.45 USDT`, `PF 1.266`, `MaxDD 3.60%`) remains the main research benchmark** for paper testing only (no live deployment).
