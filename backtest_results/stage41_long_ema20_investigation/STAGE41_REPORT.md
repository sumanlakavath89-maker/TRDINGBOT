# Stage 41 — Forensic Investigation of Original S4.4 LONG EMA20 Pullback

**Date:** 2026-12-13  
**Mode:** Strictly Read-Only Investigation (Zero strategy, parameter, or prior-artifact modifications)  
**Confirmed Baseline (`D_Adaptive_Combined` LONG slice):** `33` trades (`9` wins, `24` losses, `27.27%` WR), Gross PnL **`+204.50 USDT`**, Fees `197.63`, Slippage `167.50`, Funding `176.27`, Net PnL **`-336.87 USDT`**, Profit Factor `0.870`, Max Consecutive Losses `6`.

---

## 1. Gross Edge vs. Trading Cost Drag

- **Crucial finding:** The 33 LONG trades were **gross profitable (`+204.50 USDT`)** before costs.
- **Total `ESTIMATED` costs (`541.37 USDT`)** — `197.63` fees + `167.50` slippage + `176.27` funding (`$16.41`/trade avg) — overwhelmed the `+204.50` gross edge and produced `-336.87 USDT` net.
- Because LONG pullbacks use relatively tight structural stops (`2.318%` avg SL on losses, `1.966%` on wins), the `0.5%` risk cap sizes larger notionals, amplifying fees + slippage (`365.13 USDT` = `$11.06`/trade).

---

## 2. Entry Quality: Winners (`n=9`) vs. Losers (`n=24`)

*(Caution: With only `9` winning trades, observed differences are descriptive and do not establish statistical causation.)*

| Metric (Mean) | Winners (`n=9`) | Losers (`n=24`) | Observation |
|---|---:|---:|---|
| `ema20_dist_atr` | 1.180 | 1.185 | Identical — distance from EMA20 does not separate wins/losses. |
| `pullback_depth_atr` | 0.710 | 0.723 | Identical — pullback depth does not separate wins/losses. |
| `candle_body_ratio` | **0.576** | **0.387** | Winners closed with stronger bullish bodies; losses had weaker/wicky candles. |
| `vol_ratio_sma20` | 1.056 | 1.182 | Volume ratio slightly higher on losses (no volume edge). |
| `sl_dist_pct` | 1.966% | 2.318% | Losses had slightly wider stops. |
| `adx14` | **24.257** | **33.075** | Losses clustered at elevated ADX (`33.1` vs `24.3`). |
| `di_spread` (`+DI - -DI`) | 7.823 | 10.040 | Higher DI spread on losses reflects late-stage overextension. |
| `h4_ema50_200_sep_pct` | 3.329% | 3.679% | Slightly wider 4H EMA separation on losses (mature trends). |
| `h4_ema50_slope_5b_pct` | 0.485% | 0.713% | Steeper prior 4H slope on losses (late-cycle entries). |
| `hold_hrs` | 234.8h | 111.5h | Winners held ~2.1x longer to reach 3R. |
| `mae_r` / `mfe_r` | 0.475 / 3.334 | 1.169 / 0.654 | Losses averaged only `0.654R` MFE; `10/24` exited after 4H left `Bullish`. |

---

## 3. ADX(14) & Loss Pattern Breakdown

| ADX Band | Trades | Wins | Win Rate | Net PnL | Avg R | Avg MFE (R) | Avg DI Spread | Avg Hold |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `20–25` | 15 | 7 | 46.67% | **+905.47** | +0.59 | 1.94 | 5.91 | 55.7h |
| `25–30` | 4 | 1 | 25.00% | **-61.74** | -0.13 | 0.98 | 6.30 | 56.0h |
| `30–35` | 4 | 0 | 0.00% | **-429.76** | -1.02 | 0.37 | 10.62 | 36.5h |
| `35+` | 10 | 1 | 10.00% | **-750.84** | -0.72 | 1.12 | 15.50 | 358.3h |

| Loss Category (`n=24`) | Losses | Gross PnL | Funding | Net PnL | Avg Hold | Avg MFE | Avg ADX |
|---|---:|---:|---:|---:|---:|---:|---:|
| `exhausted_trend_adx_ge25` | 13 | -1,227.08 | 27.63 | **-1,387.11** | 44.2h | 0.37 R | 35.12 |
| `immediate_failed_pullback_lt0_5r` | 4 | -362.11 | 2.49 | **-410.47** | 12.8h | 0.20 R | 23.49 |
| `trend_reversal_ge1_0r` | 3 | -282.35 | 49.70 | **-356.72** | 573.7h | 1.36 R | 41.06 |
| `high_mfe_reversal_ge1_5r` | 2 | -184.96 | 13.28 | **-219.45** | 116.0h | 2.21 R | 38.51 |
| `mid_move_reversal_0_5_1_0r` | 2 | -181.09 | 6.65 | **-215.70** | 48.5h | 0.77 R | 21.53 |

---

## 4. Shared Portfolio (`D`: 33 LONG) vs. Standalone (`B`: 36 LONG)

- Every one of the `33` `D` LONG trades is an exact subset of Standalone `B` (`0` trades unique to `D`).
- Standalone `B` took **`3` extra losing trades** (`B-26` `2026-07-19` `-103.05`, `B-27` `2026-07-20` `-107.76`, `B-28` `2026-08-07` `-105.42`, totaling **`-316.23 USDT`**) that were blocked in `D` by an open SHORT position. Those 3 blocked losses explain nearly the entire `-336.87` vs `-627.27` difference.

---

## 5. Final Conclusions (4 Required Questions)

1. **Main evidence-supported causes of LONG losses:**
   - **Trading cost drag on tight-stop pullbacks:** Gross PnL was `+204.50 USDT`, but `541.37 USDT` in estimated fees, slippage, and funding flipped LONG net negative (`-336.87 USDT`).
   - **Late-stage / high-ADX entries (`ADX >= 25`):** `13/24` losses (`-1,387.11 USDT`) occurred at `ADX >= 25` with `0.37R` avg MFE, and `10/24` losses saw 4H leave `Bullish` before exit.
   - **Weak confirmation candles & high-MFE reversals:** Losses had weak candle bodies (`0.387` vs `0.576`), and `5/24` losses reached `>= 1.0R` MFE (including `2` reaching `2.21R` avg) before stopping out with breakeven disabled.
2. **Entry characteristics distinguishing winners from losers (descriptive, `n=9` vs `n=24`):**
   - Stronger bullish confirmation candle body (`0.576` vs `0.387` `body/range`).
   - Lower entry ADX (`24.26` vs `33.08`) and shallower prior 4H EMA50 slope (`0.485%` vs `0.713%`).
   - EMA20 distance and pullback depth did **not** distinguish winners from losers.
3. **Timing, trend quality, stop placement, or trading costs:**
   - Primarily **entry timing / trend maturity** (entering after 1H ADX `>= 25` and 4H slope accelerated) and **trading costs** (`$16.41`/trade vs `+$6.20`/trade gross).
4. **What to investigate in a future LONG entry model:**
   - Requiring **strong bullish candle-body confirmation** (e.g. `body/range >= 0.50`) on EMA20 pullbacks rather than weak wicky closes, which avoids the slot-unblocking trap seen in Stage 39/40 when simply capping ADX.
