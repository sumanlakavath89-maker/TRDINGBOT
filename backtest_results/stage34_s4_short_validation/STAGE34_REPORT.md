# STAGE 34 — S4 Futures SHORT-Side & Unseen 2025 Validation Report

**Final Verdict: `PROMISING`** *(Combined 2025–2026 Futures net PnL is positive on both BTC `+386.85` and ETH `+962.59 USDT`, **but** direction and entry-type leadership flipped completely between 2025 and 2026, and Futures fees/slippage/funding remain `ESTIMATED`.)*

## 1. Datasets & Cost Provenance
- **Primary 2026 Period**: `2026-01-11` to `2026-12-08` (`data_cache/B-{BTC,ETH}_USDT_1h.csv`).
- **Unseen 2025 Period**: `2025-05-06` to `2025-12-08` (post-4H-warmup inside `6,040` genuine CoinDCX `1H` candles from `2025-04-01` to `2025-12-08`).
- **Configuration**: `S4 V1_1to2_BE18` (`1:2` TP, `+1.8R` BE), `20,000.00 USDT` capital, `0.5%` risk incl. charges, `5%` UTC daily loss limit.
- **Cost Provenance**: Futures taker fee (`0.059%`/side incl. 18% GST), slippage (`0.05%`/side), and funding (`0.01%`/8h) are **`ESTIMATED`** from published schedules. Actual CoinDCX INR-M exports confirm `₹828.27` BTC / `₹119.33` ETH aggregate fees, but lack notional/qty to verify `%` rate.

## 2. Primary 2026 vs. Unseen 2025 Overall Results

| Period | Pair | Trades | WR % | Gross P&L | Fees (`EST`) | Slip (`EST`) | Fund (`EST`) | Net P&L (USDT) | PF | Max DD % |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `PRIMARY_2026` | `B-BTC_USDT` | 46 | 43.48% | +1,308.19 | 216.26 | 183.27 | 186.22 | **+722.44** | 1.260 | 3.77% |
| `PRIMARY_2026` | `B-ETH_USDT` | 50 | 38.00% | +640.00 | 162.77 | 137.94 | 149.82 | **+189.47** | 1.060 | 5.70% |
| `UNSEEN_2025` | `B-BTC_USDT` | 30 | 33.33% | +55.81 | 136.52 | 115.70 | 139.18 | **-335.59** | 0.833 | 3.68% |
| `UNSEEN_2025` | `B-ETH_USDT` | 22 | 45.45% | +944.80 | 59.08 | 50.07 | 62.53 | **+773.12** | 1.725 | 1.56% |

## 3. SHORT vs. LONG Validation (Regime Dependency Exposed)

| Period | Pair | Side | Trades | WR % | Net P&L | PF | Expectancy | Avg MAE (R) | Avg MFE (R) |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| `PRIMARY_2026` | BTC | `LONG` | 25 | 36.00% | -171.85 | 0.898 | -6.87 | 0.950 | 1.122 |
| `PRIMARY_2026` | BTC | `SHORT` | 21 | 52.38% | **+894.29** | 1.825 | +42.59 | 0.845 | 1.509 |
| `PRIMARY_2026` | ETH | `LONG` | 21 | 33.33% | -248.52 | 0.828 | -11.83 | 0.971 | 1.321 |
| `PRIMARY_2026` | ETH | `SHORT` | 29 | 41.38% | **+438.00** | 1.253 | +15.10 | 0.861 | 1.236 |
| `UNSEEN_2025` | BTC | `LONG` | 16 | 37.50% | -13.09 | 0.987 | -0.82 | 0.937 | 1.286 |
| `UNSEEN_2025` | BTC | `SHORT` | 14 | 28.57% | **-322.49** | 0.687 | -23.04 | 0.961 | 1.040 |
| `UNSEEN_2025` | ETH | `LONG` | 13 | 53.85% | **+777.35** | 2.442 | +59.80 | 0.610 | 1.434 |
| `UNSEEN_2025` | ETH | `SHORT` | 9 | 33.33% | **-4.23** | 0.992 | -0.47 | 0.989 | 1.428 |

- **Critical Finding**: In `UNSEEN_2025`, `SHORT` trades **lost** on both BTC (`-322.49`) and ETH (`-4.23`, with `DOWNTREND` SHORTs `-359.71`), whereas ETH `LONG`s earned `+777.35`! Thus, S4's 2026 SHORT dominance was a **macro regime effect**, not a permanent SHORT-only structural edge. Deleting `LONG`s would have destroyed ETH's 2025 profitability.

## 4. Entry-Type Validation (`ema20_pullback` vs. `breakout_volume`)
- **2026 vs. 2025 Reversal**:
  - BTC `ema20_pullback`: `+826.77` (`48.3%` WR) in 2026 → **`-450.36`** (`26.7%` WR) in unseen 2025.
  - ETH `ema20_pullback`: `-296.25` (`33.3%` WR) in 2026 → **`+719.78`** (`50.0%` WR) in unseen 2025.
  - `breakout_volume`: BTC (`-104.33` in 2026, `+114.78` in 2025); ETH (`+485.72` in 2026, `+53.34` in 2025).

## 5. Final Verdict: **`PROMISING`**
- **Positive**: Combined 2025 + 2026 Futures Net P&L is `+386.85 USDT` (BTC) and `+962.59 USDT` (ETH) with low drawdowns (`1.56%`–`5.70%`).
- **Why NOT `VERIFIED`**:
  1. `BTC` Futures was negative (`-335.59 USDT`, `PF 0.833`) across the entire 2025 unseen window.
  2. `SHORT` trades failed in 2025 (`-322.49` BTC, `-4.23` ETH), disproving the hypothesis that SHORT-only S4 is universally profitable.
  3. `ema20_pullback` vs. `breakout_volume` flipped across periods.
  4. Futures fees/slippage/funding remain `ESTIMATED`.
