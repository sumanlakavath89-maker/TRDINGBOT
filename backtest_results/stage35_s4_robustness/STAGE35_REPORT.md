# STAGE 35 — S4 Multi-Period Robustness & Cost Validation Report

**Final Verdict: `PROMISING` (ETH Futures) / `REJECTED` (BTC Futures as-is) — Overall: `PROMISING` (Requires Revision in a Future Stage; NOT `VERIFIED`)**

## 1. Continuous 19-Month Evaluation (`2025-05-06` to `2026-12-08`)
- **Dataset**: Genuine CoinDCX `1H` candles merged continuously across `2025-04-01` to `2026-12-08`, evaluated after `4H` warmup (`2025-05-06` to `2026-12-08`, `581` days) at **`20,000.00 USDT`** capital, `0.5%` risk incl. charges, `5%` UTC daily loss limit (`1:2` TP, `+1.8R` BE).
- **Cost Provenance**: All Futures fees (`0.059%`/side taker or `0.0236%` maker), slippage (`0.05%`/side), and funding (`0.01%`/8h) are **`ESTIMATED`** from published CoinDCX schedules (actual account Futures fill-level fee `%` remains unavailable in local exports).

| Pair | Trades (W/L) | WR % | Gross P&L | Fees (`EST`) | Slip (`EST`) | Fund (`EST`) | Net P&L (%) | PF | Exp | Max DD % | Avg MAE / MFE (R) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `B-BTC_USDT` | 87 (33/54) | 37.93% | +1,045.35 | 408.65 | 346.31 | 350.03 | **-59.64 (-0.30%)** | 0.989 | -0.69 | 5.12% | 0.922 / 1.228 |
| `B-ETH_USDT` | 75 (29/46) | 38.67% | +1,299.75 | 231.21 | 195.94 | 228.32 | **+644.28 (+3.22%)** | 1.139 | +8.59 | 5.70% | 0.869 / 1.293 |

## 2. Direction & Entry-Type Breakdown (`1.0x ESTIMATED`)
- **LONG vs. SHORT**:
  - `B-BTC_USDT`: `LONG` (`43` tr, `-119.58`, `PF 0.956`), `SHORT` (`44` tr, `+59.94`, `PF 1.022`).
  - `B-ETH_USDT`: `LONG` (`36` tr, **`+314.84`**, `PF 1.141`), `SHORT` (`39` tr, **`+329.44`**, `PF 1.136`) — balanced across both directions!
- **Entry Type**:
  - `B-BTC_USDT`: `breakout_volume` (`33` tr, `-89.58`, `PF 0.960`), `ema20_pullback` (`54` tr, `+29.94`, `PF 1.009`).
  - `B-ETH_USDT`: `breakout_volume` (`23` tr, **`+550.00`**, `PF 1.426`), `ema20_pullback` (`52` tr, `+94.28`, `PF 1.028`).

## 3. Five-Scenario Cost Sensitivity (`ESTIMATED`)

| Pair | Best-Case (Maker Entry) | Baseline (`1.0x`) | Stress (`1.5x`) | Stress (`2.0x`) | Worst-Case (`2.5x/3xF`) |
|---|---:|---:|---:|---:|---:|
| `B-BTC_USDT` | +271.49 (`PF 1.049`) | **-59.64** (`PF 0.989`) | -595.62 (`PF 0.892`) | -1,067.03 (`PF 0.808`) | -1,636.08 (`PF 0.712`) |
| `B-ETH_USDT` | +834.24 (`PF 1.179`) | **+644.28** (`PF 1.139`) | **+307.92** (`PF 1.066`) | -3.56 (`PF 0.999`) | -396.50 (`PF 0.917`) |

## 4. Quarterly Walk-Forward (`2025Q2` – `2026Q4`)
- `B-BTC_USDT`: `2025Q2 -230.22`, `2025Q3 -278.60`, `2025Q4 -106.41`, `2026Q1 +6.78`, `2026Q2 +436.78`, `2026Q3 -169.44`, `2026Q4 +281.46` (`3/7` profitable quarters).
- `B-ETH_USDT`: `2025Q2 +48.17`, `2025Q3 +600.64`, `2025Q4 -94.75`, `2026Q1 +66.67`, `2026Q2 -438.48`, `2026Q3 -75.07`, `2026Q4 +537.10` (`4/7` profitable quarters).

## 5. Final Verdict & Recommendation
- **Verdict**: **`PROMISING` for ETH Futures** (positive across both `LONG` and `SHORT`, positive in `1.5x` cost stress, `5.70%` max DD), **`REJECTED` for BTC Futures as-is** (net negative `-59.64` over 19 months under `1.0x` estimated costs). Overall S4 is **NOT `VERIFIED`** because `2025Q2–2025Q4` were negative on BTC, `2026Q2` (`-438.48`) was weak on ETH, ETH breaks even at `2.0x` costs, and Futures fee/slippage/funding rates remain `ESTIMATED`.
- **Recommendation**: **Revise in a separately approved future stage** focusing on **ETH Futures** (or `breakout_volume` + `CHOP_TRANSITION` filtering + maker-entry execution) and verify actual CoinDCX Futures fill-level fees before paper/live deployment.
