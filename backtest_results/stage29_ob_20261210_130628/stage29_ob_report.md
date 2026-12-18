# Stage 29 — Multi-Timeframe Trend + Support/Resistance + Order Block Strategy Report

**Verdict: `REJECT` (All 4 Configurations: BTC Spot, BTC Futures, ETH Spot, ETH Futures)**

## 1. Strategy Configuration & Assumptions
- **Timeframes & Zero Look-Ahead**:
  - **4H Trend**: `EMA50` / `EMA200` on completed 4H bars (`len >= 210`, `h4_open + 13500 <= bar_ts_15m`). `BULLISH` = LONG only; `BEARISH` = SHORT only; `SIDEWAYS`/`WARMUP` = No trades.
  - **1H S/R Zones**: Confirmed 5-bar fractal swing highs/lows (`pivot_n=2`, confirmed at `k+2`, `h1_open + 2700 <= bar_ts_15m`) with `±0.5 * 1H_ATR14` zone width.
  - **15M Order Block Entry**: Last opposing 15M candle before `>= 1.0 * 15M_ATR14` displacement near an active 1H S/R zone; requires price revisit + completed-candle rejection/reclaim + `volume > 1.5 * SMA20(prev 20 completed 15m bars)`.
- **Trading Window (IST)**: Asian session open `05:30 AM IST` -> trading starts `06:30 AM IST` -> mandatory close at `23:30 IST`.
- **Risk Management**: `20,000.00 USDT` initial capital, `1.0%` risk of 00:00 UTC daily capital incl. charges, `1:2` RR (`2R` TP), `+1.8R` breakeven, `8.0%` daily loss limit, one position at a time.
- **Cost Provenance**:
  - **Spot**: `0.59%`/side fee (`VERIFIED` from CoinDCX Spot/Instant exports, incl. 18% GST) + `0.05%`/side slippage (`ESTIMATED`).
  - **Futures**: `0.059%`/side taker fee (`ESTIMATED` from published schedule, incl. 18% GST; actual account Futures fee % is `UNAVAILABLE` in local exports) + `0.05%`/side slippage (`ESTIMATED`) + `0.01%`/8h funding (`ESTIMATED`).
- **Historical Data**: Genuine CoinDCX `15m` (`35,040` bars) & `1h` (`8,760` bars) for `B-BTC_USDT` and `B-ETH_USDT`, `2025-12-08 15:15 UTC` to `2026-12-08 15:00 UTC` (`100.0%` completeness, `0` gaps, `0` duplicates); active post-warmup evaluation `2026-01-11` to `2026-12-08`.

## 2. Overall Performance Summary (`2026-01-11` to `2026-12-08`)

| Config | Trades (W/L/BE_exits) | Win Rate | Gross Profit / Loss | Gross P&L | Fees | Slippage (`EST`) | Funding (`EST`) | Net P&L (%) | PF | Avg Win / Loss | Avg RR | Max DD | Avg / Med Hold (h) | Streaks (W/L) | IS / OOS Net |
|---|---|---:|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---|---|
| `B-BTC_USDT` Spot | 54 (2/52/0) | 3.70% | +933.97 / -1,429.23 | -495.26 | 5,865.01* | 497.03 | 0.00 | **-6,857.31 (-34.29%)** | 0.008 | +28.48 / -132.97 | 0.214 | 34.29% | 3.21 / 2.25 | 1 / 30 | -5,869.42 / -987.88 |
| `B-BTC_USDT` Futures | 137 (39/98/1) | 28.47% | +8,170.51 / -8,552.94 | -382.43 | 3,829.36 | 3,245.22 | 115.70 | **-7,572.71 (-37.86%)** | 0.443 | +154.59 / -138.79 | 1.114 | 43.18% | 2.98 / 2.25 | 5 / 11 | -6,520.89 / -1,051.82 |
| `B-ETH_USDT` Spot | 66 (5/61/5) | 7.58% | +1,828.18 / -1,823.44 | +4.74 | 6,551.04* | 555.17 | 0.00 | **-7,101.47 (-35.51%)** | 0.021 | +31.20 / -118.98 | 0.262 | 35.51% | 3.39 / 2.00 | 2 / 31 | -6,088.71 / -1,012.76 |
| `B-ETH_USDT` Futures | 149 (50/99/7) | 33.56% | +11,019.56 / -9,844.06 | +1,175.50 | 3,645.59 | 3,089.48 | 119.36 | **-5,678.94 (-28.39%)** | 0.604 | +173.27 / -144.87 | 1.196 | 33.87% | 3.37 / 2.25 | 6 / 9 | -3,858.04 / -1,820.89 |

*\*Spot fees `VERIFIED` (`0.59%`/side); Futures fees `ESTIMATED` (`0.059%`/side).*

## 3. LONG vs. SHORT & Spot vs. Futures Comparison

- **LONG vs. SHORT**:
  - `BTC Spot`: `54` LONG (`-6,857.31`), `0` SHORT.
  - `BTC Futures`: `54` LONG (`-4,043.85`), `83` SHORT (`-3,528.86`).
  - `ETH Spot`: `66` LONG (`-7,101.47`), `0` SHORT.
  - `ETH Futures`: `66` LONG (`-3,004.82`), `83` SHORT (`-2,674.11`).
- **Spot vs. Futures**: Both fail heavily after costs. On identical LONG signals (`54` BTC, `66` ETH), Futures loses less (`-4,043.85` vs `-6,857.31` BTC; `-3,004.82` vs `-7,101.47` ETH) because Spot's verified `0.59%`/side fee consumes `~11x` the notional fee of Futures (`0.059%`/side).
- **Weekly & Monthly Returns**: Complete 49-week and 12-month tables are saved in `weekly_returns.csv` and `monthly_returns.csv`.

## 4. Final Verdict (`REJECT`)
- **Profitable after costs?** No (`-5,678.94` to `-7,572.71 USDT` net, `-28.39%` to `-37.86%`).
- **Why it fails**: Tight 15M Order Block structural stops (`1.0%` risk = `$200`/trade) generate massive position notionals (`$25k–$50k`), causing round-trip fees and slippage (`$6,362–$7,190` per config) to destroy even ETH Futures' `+1,175.50 USDT` gross profit.
- **Generalizes out of sample?** No — every configuration is deeply negative in both In-Sample (`-3,858.04` to `-6,520.89`) and Untouched OOS (`-987.88` to `-1,820.89`).
- **Classification**: **`REJECT`** across all four configurations.
