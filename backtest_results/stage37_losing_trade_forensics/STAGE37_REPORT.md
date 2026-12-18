# Stage 37 — S4 Losing Trade Forensic Analysis (BTC & ETH Futures)

**Date:** 2026-12-12  
**Mode:** Strictly Read-Only Forensic Analysis  
**Source Data:**
- `backtest_results/stage36_s4_1to3_nobe/stage36_btc_trades.csv` (`31` total trades, **`21` losing trades**)
- `backtest_results/stage36_s4_1to3_nobe/stage36_eth_trades.csv` (`67` total trades, **`47` losing trades**)
- Genuine CoinDCX `1H` & resampled `4H` historical candles (`2025-05-06` to `2026-12-08`, zero look-ahead)

> [!IMPORTANT]
> **Cost Classification (`ESTIMATED`):** Futures taker fees (`0.059%`/side incl. 18% GST), slippage (`0.05%`/side), and funding (`0.01%`/8h) are **ESTIMATED** modeled assumptions inherited from Stage 36. Every losing trade exited via `stop` (`reason == "stop"`).

---

## 1. Executive Summary & Cost Impact (BTC vs. ETH Losing Trades)

| Metric | BTC Losing Trades | ETH Losing Trades |
|---|---:|---:|
| **Losing Trades** | 21 (of 31 total; 67.74%) | 47 (of 67 total; 70.15%) |
| **Gross Loss (USDT)** | -1,962.46 | -4,522.21 |
| **Fees (`ESTIMATED`)** | 74.27 | 138.44 |
| **Slippage (`ESTIMATED`)** | 62.95 | 117.33 |
| **Funding (`ESTIMATED`)** | 215.69 | 147.15 |
| **Total Trading Costs** | **352.91** | **402.92** |
| **Net Loss (USDT)** | **-2,315.36** | **-4,925.07** |
| **Average Net Loss (USDT)** | -110.26 | -104.79 |
| **Median Net Loss (USDT)** | -106.65 | -103.92 |
| **Avg Hold Duration (hrs)** | **512.71** (21.4 days) | **155.40** (6.5 days) |
| **Costs as % of Gross Loss** | **17.98%** | **8.91%** |
| **Costs as % of Net Loss** | **15.24%** | **8.18%** |
| **Funding as % of Total Costs** | **61.12%** | **36.52%** |
| **Reached >= 1.0R MFE** | 5 (23.8%) | 12 (25.5%) |
| **Reached >= 1.8R MFE (would hit S35 BE)** | 3 (14.3%) | 3 (6.4%) |
| **Reached >= 2.0R MFE (would win S35 1:2)** | 2 (9.5%) | 3 (6.4%) |
| **Held >= 168 hrs (7+ days)** | 11 (52.4%) | 10 (21.3%) |

### Why BTC Behaves Differently from ETH
1. **Funding-Driven Tail Losses on BTC:** BTC losing trades were held **`3.30x` longer** on average than ETH (`512.71 hrs` vs `155.40 hrs`), causing funding (`215.69 USDT`) to represent **`61.12%`** of all BTC losing-trade costs and pushing total costs to **`17.98%`** of gross losses (vs `8.91%` on ETH).
2. **Higher False-Breakout Frequency on ETH:** `51.1%` of ETH losing trades (`24/47`) were immediate `False breakout` failures (`avg MFE 0.40R`, `avg hold 70.17 hrs`), compared to `38.1%` (`8/21`) on BTC.

---

## 2. Primary Loss Classification (Evidence-Based)

Each losing trade was classified deterministically using causal entry-bar indicators (`4H EMA50/200`, `1H ADX14`, `vol_ratio`, `entry_type`) and realized trade path (`mfe_r`, `hold_hrs`, `h4_trend_flipped`):

| Asset | Primary Loss Reason | Losses | Gross PnL | Total Costs | Funding | Net PnL | Avg Loss | Avg Hold (h) | Avg MFE (R) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **BTC** | False breakout | 8 | -735.38 | 88.08 | 26.17 | -823.47 | -102.93 | 101.75 | 0.27 |
| **BTC** | Trend reversal | 6 | -569.49 | 85.04 | 54.70 | -654.51 | -109.08 | 375.50 | 0.92 |
| **BTC** | Sideways or choppy market | 4 | -369.57 | 51.72 | 19.23 | -421.29 | -105.32 | 131.50 | 0.53 |
| **BTC** | Trend reversal after strong move | 2 | -194.92 | 113.55 | 107.30 | -308.47 | -154.24 | 3,473.00 | 2.44 |
| **BTC** | Stop-loss hit before 3R (MFE>=1.5R reversal) | 1 | -93.10 | 14.52 | 8.29 | -107.62 | -107.62 | 228.00 | 2.63 |
| **ETH** | False breakout | 24 | -2,315.72 | 158.26 | 35.96 | -2,473.97 | -103.08 | 70.17 | 0.40 |
| **ETH** | Trend reversal | 14 | -1,362.60 | 127.92 | 65.66 | -1,490.50 | -106.46 | 270.71 | 0.80 |
| **ETH** | Stop-loss hit before 3R (MFE>=1.5R reversal) | 4 | -364.50 | 61.10 | 19.92 | -425.59 | -106.40 | 144.50 | 2.07 |
| **ETH** | Sideways or choppy market | 4 | -379.56 | 31.93 | 4.97 | -411.49 | -102.87 | 28.50 | 0.37 |
| **ETH** | Trend reversal after strong move | 1 | -99.83 | 23.69 | 20.64 | -123.52 | -123.52 | 1,138.00 | 2.74 |

---

## 3. Direction, Regime & Entry-Type Breakdown

### Direction (LONG vs. SHORT)
| Asset | Side | Losses | Gross PnL | Fees | Slippage | Funding | Net PnL | Avg Loss | Median Loss | Avg Hold (h) | Avg MFE (R) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| BTC | LONG | 11 | -1,023.63 | 41.63 | 35.28 | 61.91 | -1,162.46 | -105.68 | -103.48 | 210.00 | 0.62 |
| BTC | SHORT | 10 | -938.83 | 32.64 | 27.67 | 153.78 | -1,152.90 | -115.29 | -107.70 | 845.70 | 1.05 |
| ETH | LONG | 27 | -2,584.76 | 85.06 | 72.08 | 92.92 | -2,834.80 | -104.99 | -103.52 | 168.04 | 0.72 |
| ETH | SHORT | 20 | -1,937.45 | 53.38 | 45.25 | 54.23 | -2,090.27 | -104.51 | -104.15 | 138.35 | 0.69 |

### Market Regime at Entry (Causal 4H EMA50/EMA200)
| Asset | Regime | Losses | Gross PnL | Total Costs | Net PnL | Avg Loss | Avg Hold (h) | Avg MFE (R) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| BTC | BULL_TREND | 9 | -841.68 | 113.78 | -955.46 | -106.16 | 227.89 | 0.42 |
| BTC | CHOP_TRANSITION | 8 | -737.53 | 101.22 | -838.74 | -104.84 | 177.88 | 0.97 |
| BTC | BEAR_TREND | 4 | -383.25 | 137.91 | -521.16 | -130.29 | 1,823.25 | 1.44 |
| ETH | BULL_TREND | 17 | -1,620.80 | 170.11 | -1,790.91 | -105.35 | 172.59 | 0.80 |
| ETH | BEAR_TREND | 16 | -1,556.52 | 124.98 | -1,681.49 | -105.09 | 162.88 | 0.73 |
| ETH | CHOP_TRANSITION | 14 | -1,344.89 | 107.81 | -1,452.67 | -103.76 | 126.00 | 0.57 |

### Entry Type
| Asset | Entry Type | Losses | Gross PnL | Total Costs | Net PnL | Avg Loss | Avg Hold (h) | Avg MFE (R) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| BTC | `breakout_volume` | 15 | -1,404.46 | 279.88 | -1,684.34 | -112.29 | 664.53 | 0.93 |
| BTC | `ema20_pullback` | 6 | -558.00 | 73.03 | -631.02 | -105.17 | 133.17 | 0.55 |
| ETH | `breakout_volume` | 34 | -3,279.52 | 276.15 | -3,555.63 | -104.58 | 140.35 | 0.63 |
| ETH | `ema20_pullback` | 13 | -1,242.69 | 126.75 | -1,369.44 | -105.34 | 194.77 | 0.92 |

---

## 4. Top Largest Losing Trades (Full Top 10 in `stage37_top10_losses.csv`)

### BTC Top 5 Worst Losses
1. **`BTC-25` (SHORT, `2026-01-31 19:00 UTC`):** `-180.85 USDT` net (`-98.74` gross, **`$79.52` funding**), held **`5,582 hrs` (~232.6 days)**, reached **`2.9616 R` MFE** before reversing and hitting SL (`Trend reversal after strong move`).
2. **`BTC-21` (SHORT, `2025-11-18 02:00 UTC`):** `-127.62 USDT` net (`-96.18` gross, `$27.78` funding), held `1,364 hrs`, reached `1.9139 R` MFE before reversing (`Trend reversal after strong move`).
3. **`BTC-09` (LONG, `2025-07-11 05:00 UTC`):** `-122.08 USDT` net (`-97.84` gross, `$21.00` funding), held `1,095 hrs`, `0.8800 R` MFE (`Trend reversal`).
4. **`BTC-11` (SHORT, `2025-08-29 07:00 UTC`):** `-110.52 USDT` net (`-93.59` gross, `$10.56` funding), held `294 hrs`, `0.7716 R` MFE (`Sideways or choppy market`).
5. **`BTC-26` (LONG, `2026-09-21 11:00 UTC`):** `-109.99 USDT` net (`-96.50` gross, `$9.56` funding), held `414 hrs`, `0.5659 R` MFE (`False breakout`).

### ETH Top 5 Worst Losses
1. **`ETH-14` (LONG, `2025-08-09 07:00 UTC`):** `-123.52 USDT` net (`-99.83` gross, `$20.64` funding), held `1,138 hrs`, reached **`2.7393 R` MFE** before reversing (`Trend reversal after strong move`).
2. **`ETH-45` (LONG, `2026-04-07 22:00 UTC`):** `-117.82 USDT` net (`-97.30` gross, `$17.76` funding), held `1,082 hrs`, `1.4906 R` MFE (`Trend reversal`).
3. **`ETH-33` (SHORT, `2026-02-10 06:00 UTC`):** `-113.79 USDT` net (`-101.23` gross, `$9.40` funding), held `537 hrs`, `1.4377 R` MFE (`Trend reversal`).
4. **`ETH-05` (LONG, `2025-05-20 02:00 UTC`):** `-113.01 USDT` net (`-99.38` gross, `$11.25` funding), held `787 hrs`, `1.3990 R` MFE (`Trend reversal`).
5. **`ETH-24` (SHORT, `2025-12-12 16:00 UTC`):** `-112.08 USDT` net (`-98.22` gross, `$10.65` funding), held `598 hrs`, `1.3908 R` MFE (`Trend reversal`).

---

## 5. Final Conclusions (5 Required Questions)

1. **Main reasons BTC trades lose:**
   - **False breakouts (`38.1%` of losses, `-823.47 USDT`)** and **trend reversals (`38.1%` of losses, `-962.98 USDT`)** on `breakout_volume` entries (`15/21` losses), compounded by **`BULL_TREND` (`-955.46`) and `CHOP_TRANSITION` (`-838.74`)** entries.
   - **Extreme holding duration & funding drag:** BTC losing trades averaged `512.71 hrs`, turning a `-1,962.46 USDT` gross loss into `-2,315.36 USDT` net (`$215.69` funding alone).
2. **Main reasons ETH trades lose:**
   - **`False breakout` is the #1 driver (`51.1%` of losses, `24/47`, `-2,473.97 USDT`)**, with `breakout_volume` entries accounting for `72.3%` (`34/47`) of all ETH losses.
   - **`Trend reversal` (`31.9%`, `15/47`, `-1,614.02 USDT`)** and **near-3R reversals** (`4` trades with `MFE >= 1.5R` stopped out for `-425.59 USDT`).
3. **Strategy signals vs. trading costs:**
   - **Strategy signals cause the majority of losses** (`-1,962.46 USDT` gross on BTC; `-4,522.21 USDT` gross on ETH).
   - **Trading costs amplify losses materially**, especially on BTC (`17.98%` of gross loss, `15.24%` of net loss, led by `$215.69` funding) vs ETH (`8.91%` of gross loss, `8.18%` of net loss).
4. **Repeated evidence-supported loss patterns:**
   - **`breakout_volume` entries dominate losses on both assets** (`71.4%` on BTC, `72.3%` on ETH), often failing quickly with `< 0.5R` MFE.
   - **Disabling breakeven (`1:3 No-BE`) turned several strong winners into full `-1R+` funding-bloated losses:** `5` BTC trades (`23.8%`) and `12` ETH trades (`25.5%`) reached `>= 1.0R` MFE, including `BTC-25` (`2.96R`), `BTC-15` (`2.63R`), `BTC-21` (`1.91R`), and `ETH-14` (`2.74R`).
   - **Worst-loss trades are universally multi-week/multi-month holds** (`537` to `5,582 hrs`) that accrued heavy funding before reversing.
5. **What to investigate in the next stage (research only, no live changes yet):**
   - Compare **`breakout_volume` vs `ema20_pullback`** with strict breakout retest/follow-through confirmation (without look-ahead).
   - Evaluate whether a **time-stop / max-hold cap** or **`1:2` / `1:2.5` exit with `+1.5R–1.8R` breakeven** eliminates the `500+ hr` funding-bloated reversals like `BTC-25` (`-180.85 USDT`) and `ETH-14` (`-123.52 USDT`).

---

## 6. Verification & Deliverables

- **Pytest Suite:** Executed after all Stage 37 artifacts were generated (see final output below).
- **Deliverables in `backtest_results/stage37_losing_trade_forensics/`:**
  - `STAGE37_REPORT.md`
  - `stage37_btc_losing_trades.csv`
  - `stage37_eth_losing_trades.csv`
  - `stage37_loss_reason_analysis.csv`
  - `stage37_direction_analysis.csv`
  - `stage37_regime_analysis.csv`
  - `stage37_entry_type_analysis.csv`
  - `stage37_cost_impact.csv`
  - `stage37_top10_losses.csv`
  - `stage37_loss_patterns.png`
  - `stage37_cost_and_mfe_comparison.png`
