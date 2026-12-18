# BTC Futures MACD (12, 26, 9) — Four-Way Comparison Report

## Data Completeness (Genuine CoinDCX BTC-USDT Futures)
- **5M (`B-BTC_USDT_5m.csv`):** 105118 bars | `2025-12-08 15:15:00+00:00` -> `2026-12-08 15:00:00+00:00` | completeness `100.0%` | missing `0`
- **15M (`B-BTC_USDT_15m.csv`):** 35040 bars | `2025-12-08 15:15:00+00:00` -> `2026-12-08 15:00:00+00:00` | completeness `100.0%` | missing `0`
- **4H (Resampled from `B-BTC_USDT_1h.csv`):** 2192 bars | `2025-12-07 20:00:00+00:00` -> `2026-12-08 00:00:00+00:00` | completeness `100.0%`

## Four-Way Comparison Table
| Metric | Test 1: 5M No 4H | Test 2: 15M No 4H | Test 3: 5M With 4H | Test 4: 15M With 4H |
|---|---|---|---|---|
| Total trades | 1449 | 487 | 482 | 181 |
| Win rate | 20.36% | 28.34% | 21.37% | 31.49% |
| Net P&L | -18,161.99 USDT | -7,549.97 USDT | -10,222.18 USDT | -2,011.76 USDT |
| Profit factor | 0.266 | 0.525 | 0.311 | 0.714 |
| Maximum drawdown | 18,174.00 (90.87%) | 7,928.50 (39.33%) | 10,385.41 (51.74%) | 3,001.16 (14.53%) |
| Average holding time | 0.83h | 2.39h | 0.84h | 2.20h |
| Funding costs (EST.) | 73.31 USDT | 124.10 USDT | 39.96 USDT | 48.53 USDT |
| Fees + Slippage (EST.) | 18,157.46 | 8,991.36 | 11,087.40 | 3,806.41 |
| LONG Net P&L | -9,770.20 | -4,751.08 | -5,254.99 | -2,332.29 |
| SHORT Net P&L | -8,391.79 | -2,798.89 | -4,967.18 | +320.53 |

## Comparative Findings
- **Best Overall Configuration:** Test 4: 15M With 4H
- **Best LONG Configuration:** Test 4: 15M With 4H
- **Best SHORT Configuration:** Test 4: 15M With 4H
- **Best Risk-Adjusted Configuration (Net P&L / Max DD):** Test 4: 15M With 4H