# Stage 4F Configuration A (Baseline LONG) — Stop-Loss MFE Forensic Report (Read-Only)

- **Source CSV:** `backtest_results/macd_stage4f/stage4f_a_baseline.csv` (38 baseline LONG trades, 27 losing trades, 23 `stop_loss` trades)
- **Ordering Rule:** Bars strictly prior to the SL exit bar establish **confirmed** favorable movement before SL. If a threshold was touched only on the SL exit bar itself, it is marked **AMBIGUOUS** (never assumed).

## Summary of Pre-SL Favorable Excursion (23 Stop-Loss Trades)
| Threshold | Confirmed Before SL | Ambiguous (Exit Bar Only) | % of 23 SL Trades (Confirmed) | % of 27 Losers (Confirmed) | % of 38 Baseline (Confirmed) |
|---|---:|---:|---:|---:|---:|
| MFE > 0 | 22 | 0 | 95.7% | 81.5% | 57.9% |
| >= +0.25R | 11 | 1 | 47.8% | 40.7% | 28.9% |
| >= +0.50R | 3 | 0 | 13.0% | 11.1% | 7.9% |
| >= +0.75R | 0 | 0 | 0.0% | 0.0% | 0.0% |
| >= +1.00R | 0 | 0 | 0.0% | 0.0% | 0.0% |
| >= +1.50R (Near 2R TP) | 0 | 0 | 0.0% | 0.0% | 0.0% |

- **Average Confirmed MFE before SL:** `0.252R`
- **Median Confirmed MFE before SL:** `0.201R`

## Trade-by-Trade Table (All 23 Stop-Loss Trades)
| ID | Entry | SL | TP (2R) | Max Fav Px (Conf.) | Max Fav R (Conf.) | Reversal to SL ($) | Exit Bar Ambig? | Exit Reason | Hold (h) | Net PnL |
|---:|---:|---:|---:|---:|---:|---:|:---:|---|---:|---:|
| 2 | 97139.27 | 96571.55 | 98274.71 | 97164.95 | 0.045R | 593.40 | No | stop_loss | 0.50 | -100.14 |
| 3 | 95592.59 | 95085.23 | 96607.30 | 95871.47 | 0.550R | 786.24 | No | stop_loss | 9.50 | -100.97 |
| 5 | 75197.93 | 74407.22 | 76779.35 | 75267.85 | 0.088R | 860.63 | No | stop_loss | 7.50 | -99.64 |
| 8 | 79769.43 | 78232.54 | 82843.21 | 80635.51 | 0.564R | 2402.97 | No | stop_loss | 8.50 | -99.42 |
| 10 | 64294.39 | 63728.59 | 65425.98 | 64354.00 | 0.105R | 625.41 | No | stop_loss | 0.50 | -98.64 |
| 12 | 66786.00 | 66114.24 | 68129.52 | 66956.15 | 0.253R | 841.91 | No | stop_loss | 4.00 | -99.17 |
| 13 | 65668.20 | 64802.54 | 67399.51 | 65718.00 | 0.058R | 915.46 | No | stop_loss | 1.00 | -97.87 |
| 14 | 64605.99 | 64251.53 | 65314.92 | 64744.81 | 0.392R | 493.28 | No | stop_loss | 3.25 | -97.38 |
| 15 | 65189.32 | 64636.27 | 66295.43 | 65225.74 | 0.066R | 589.47 | No | stop_loss | 0.75 | -96.89 |
| 17 | 78470.00 | 77720.65 | 79968.69 | 78828.15 | 0.478R | 1107.50 | No | stop_loss | 2.25 | -97.15 |
| 21 | 81267.65 | 80763.87 | 82275.21 | 81275.58 | 0.016R | 511.71 | No | stop_loss | 2.00 | -96.50 |
| 22 | 81048.29 | 80462.35 | 82220.18 | 81423.03 | 0.640R | 960.68 | No | stop_loss | 4.00 | -96.01 |
| 23 | 79405.25 | 78685.59 | 80844.58 | 79678.84 | 0.380R | 993.25 | No | stop_loss | 2.75 | -95.53 |
| 24 | 78141.57 | 77554.24 | 79316.24 | 78167.87 | 0.045R | 613.63 | No | stop_loss | 3.25 | -95.06 |
| 27 | 80554.48 | 80270.73 | 81121.97 | 80634.14 | 0.281R | 363.41 | No | stop_loss | 1.25 | -95.69 |
| 29 | 86346.01 | 85725.81 | 87586.42 | 86470.58 | 0.201R | 744.77 | No | stop_loss | 0.75 | -95.05 |
| 30 | 84358.00 | 83894.74 | 85284.52 | 84563.99 | 0.445R | 669.25 | No | stop_loss | 2.25 | -94.58 |
| 33 | 86432.00 | 85797.83 | 87700.33 | 86725.12 | 0.462R | 927.29 | No | stop_loss | 0.75 | -95.01 |
| 34 | 86595.60 | 85901.20 | 87984.39 | 86698.99 | 0.149R | 797.79 | No | stop_loss | 1.00 | -95.46 |
| 35 | 84112.75 | 83419.94 | 85498.36 | 84352.00 | 0.345R | 932.06 | No | stop_loss | 4.75 | -94.96 |
| 36 | 84168.00 | 83535.17 | 85433.66 | 84168.00 | 0.000R | 632.83 | No | stop_loss | 1.00 | -93.58 |
| 37 | 83922.47 | 83291.04 | 85185.33 | 83966.01 | 0.069R | 674.97 | No | stop_loss | 1.25 | -93.11 |
| 38 | 83830.00 | 83345.57 | 84798.87 | 83911.38 | 0.168R | 565.82 | AMBIGUOUS | stop_loss | 0.50 | -92.65 |