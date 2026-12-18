# Stage 36 — S4 BTC & ETH Futures: 1:3 RR, No Breakeven

**Date:** 2026-12-12  
**Period:** 2025-05-06 to 2026-12-08 (matching Stage 35)  
**Instruments:** `B-BTC_USDT` Futures, `B-ETH_USDT` Futures (Spot excluded)  
**Capital:** 20,000.00 USDT per asset independently  
**Risk Rules:** 0.5% capital risk per trade (including fees & slippage), 5% UTC daily loss limit  
**Execution Variant:** Fixed **1:3 Risk-to-Reward** (`tp = 3R`), **Breakeven completely disabled** (`be_r = None`), original S4 entry rules and structural 20-bar swing stop-loss unchanged.

> [!IMPORTANT]
> **Cost Classification (`ESTIMATED`):** Futures taker fees (`0.059%`/side incl. 18% GST), slippage (`0.05%`/side), and funding (`0.01%`/8h) are **ESTIMATED** modeled assumptions, matching Stage 35. They are not verified exchange fill-level charges.

---

## 1. Executive Summary & Comparison vs. Stage 35 Baseline (`1:2` + `+1.8R` BE)

| Metric | BTC Stage 36 (`1:3 No-BE`) | BTC Stage 35 (`1:2 BE18`) | ETH Stage 36 (`1:3 No-BE`) | ETH Stage 35 (`1:2 BE18`) |
|---|---:|---:|---:|---:|
| **Trades** | 31 | 87 | 67 | 75 |
| **Wins / Losses / BE Exits** | 10 / 21 / 0 | — | 20 / 47 / 0 | — |
| **Win Rate (%)** | 32.26% | 37.93% | 29.85% | 38.67% |
| **Gross PnL (USDT)** | +739.86 | +1,045.35 | +1,227.34 | +1,299.75 |
| **Fees (ESTIMATED)** | 123.16 | — | 191.52 | — |
| **Slippage (ESTIMATED)** | 104.37 | — | 162.31 | — |
| **Funding (ESTIMATED)** | 302.80 | — | 253.53 | — |
| **Net PnL (USDT)** | **+209.53** | **-59.64** | **+619.99** | **+644.28** |
| **Return (%)** | +1.05% | -0.30% | +3.10% | +3.22% |
| **Profit Factor** | 1.090 | 0.989 | 1.126 | 1.139 |
| **Max Drawdown (%)** | 4.06% | 5.12% | 6.26% | 5.70% |
| **Avg Win / Avg Loss (USDT)** | +252.49 / -110.26 | — | +277.25 / -104.79 | — |
| **Avg Hold Duration (hrs)** | 425.39 | — | 175.10 | — |
| **Avg MAE / MFE (R)** | 1.019 / 1.607 | — | 0.975 / 1.460 | — |
| **Top 3 Winners Net PnL** | +815.05 | — | +878.40 | — |

### Key Takeaways
1. **BTC benefited more from `1:3 No-BE` than ETH:** BTC flipped from `-59.64 USDT` (`PF 0.989`) in Stage 35 to `+209.53 USDT` (`PF 1.090`), whereas ETH edged slightly lower (`+619.99 USDT`, `PF 1.126`, `Max DD 6.26%`) compared to Stage 35 (`+644.28 USDT`, `PF 1.139`, `Max DD 5.70%`).
2. **Longer holding times drastically reduced BTC trade count & inflated funding:** Holding for `3R` without BE increased BTC average hold duration to `425.39 hrs` (and `635.56 hrs` on BTC SHORTs), blocking new signals while positions stayed open (dropping BTC trades from `87` to `31`) and pushing BTC funding to `302.80 USDT` (`57.1%` of total costs, `40.9%` of gross PnL).
3. **Heavy winner concentration:** Top 3 winners generated `+815.05 USDT` on BTC (vs `+209.53` total net) and `+878.40 USDT` on ETH (vs `+619.99` total net). Excluding the top 3 trades, both assets are net negative (`-605.52 USDT` BTC; `-258.41 USDT` ETH).

---

## 2. Directional Performance (LONG vs. SHORT)

| Pair | Side | Trades | Wins | Win Rate | Net PnL (USDT) | Profit Factor | Avg Hold (hrs) |
|---|---|---:|---:|---:|---:|---:|---:|
| `B-BTC_USDT` | LONG | 15 | 4 | 26.67% | -220.95 | 0.810 | 201.20 |
| `B-BTC_USDT` | SHORT | 16 | 6 | 37.50% | +430.48 | 1.373 | 635.56 |
| `B-ETH_USDT` | LONG | 38 | 11 | 28.95% | +191.94 | 1.068 | 174.92 |
| `B-ETH_USDT` | SHORT | 29 | 9 | 31.03% | +428.05 | 1.205 | 175.34 |

- **BTC:** Profitability remains entirely dependent on SHORT trades (`+430.48 USDT`), while LONG trades lost `-220.95 USDT`.
- **ETH:** Both LONG (`+191.94 USDT`, PF `1.068`) and SHORT (`+428.05 USDT`, PF `1.205`) were net positive.

---

## 3. Cost Sensitivity (`ESTIMATED` Costs: 1.0x to 2.5x)

| Pair | Cost Mult | Trades | Gross PnL | Fees | Slippage | Funding | Net PnL | Profit Factor | Max DD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `B-BTC_USDT` | 1.0x | 31 | +739.86 | 123.16 | 104.37 | 302.80 | +209.53 | 1.090 | 4.06% |
| `B-BTC_USDT` | 1.5x | 31 | +682.31 | 174.96 | 148.27 | 438.52 | -79.45 | 0.967 | 4.62% |
| `B-BTC_USDT` | 2.0x | 31 | +633.15 | 221.81 | 187.97 | 565.71 | -342.34 | 0.862 | 5.27% |
| `B-BTC_USDT` | 2.5x | 31 | +590.59 | 264.50 | 224.15 | 685.41 | -583.48 | 0.772 | 6.27% |
| `B-ETH_USDT` | 1.0x | 67 | +1,227.34 | 191.52 | 162.31 | 253.53 | +619.99 | 1.126 | 6.26% |
| `B-ETH_USDT` | 1.5x | 67 | +1,199.03 | 275.64 | 233.60 | 368.88 | +320.91 | 1.065 | 6.65% |
| `B-ETH_USDT` | 2.0x | 67 | +1,171.07 | 353.40 | 299.50 | 477.73 | +40.44 | 1.008 | 7.01% |
| `B-ETH_USDT` | 2.5x | 67 | +1,143.70 | 425.59 | 360.67 | 580.72 | -223.29 | 0.956 | 7.35% |

*(Note: Gross PnL varies slightly across cost multipliers because the 0.5% risk budget includes entry/exit charges, reducing position size at higher cost multipliers.)*

---

## 4. Quarterly Walk-Forward & Period Summary

| Pair | Quarter | Trades | Win Rate | Net PnL (USDT) | Profit Factor |
|---|---|---:|---:|---:|---:|
| `B-BTC_USDT` | 2025Q2 | 7 | 28.57% | -35.89 | 0.932 |
| `B-BTC_USDT` | 2025Q3 | 7 | 28.57% | -96.51 | 0.824 |
| `B-BTC_USDT` | 2025Q4 | 7 | 28.57% | -26.98 | 0.950 |
| `B-BTC_USDT` | 2026Q1 | 4 | 50.00% | +244.82 | 1.863 |
| `B-BTC_USDT` | 2026Q3 | 1 | 0.00% | -109.99 | 0.000 |
| `B-BTC_USDT` | 2026Q4 | 5 | 40.00% | +234.09 | 1.760 |
| `B-ETH_USDT` | 2025Q2 | 8 | 25.00% | -66.96 | 0.893 |
| `B-ETH_USDT` | 2025Q3 | 7 | 42.86% | +415.59 | 1.950 |
| `B-ETH_USDT` | 2025Q4 | 9 | 22.22% | -174.18 | 0.765 |
| `B-ETH_USDT` | 2026Q1 | 16 | 31.25% | +246.09 | 1.213 |
| `B-ETH_USDT` | 2026Q2 | 11 | 18.18% | -402.81 | 0.572 |
| `B-ETH_USDT` | 2026Q3 | 12 | 33.33% | +255.45 | 1.315 |
| `B-ETH_USDT` | 2026Q4 | 4 | 50.00% | +346.80 | 2.639 |

- **Weekly distribution (84 weeks):** BTC: `9` positive, `16` negative, `59` zero-trade weeks (Best: `+528.66`, Worst: `-224.25`). ETH: `16` positive, `28` negative, `40` zero-trade weeks (Best: `+569.76`, Worst: `-315.98`).
- **Monthly distribution (20 months):** BTC: `6` positive, `6` negative, `8` zero-trade months (Best: `+512.62`, Worst: `-520.40`). ETH: `10` positive, `9` negative, `1` zero-trade month (Best: `+558.41`, Worst: `-457.76`).

---

## 5. Forensic Verification Checks

1. **Breakeven Disabled:** `be_r = None` enforced in `run_stage36_s4_1to3_nobe.py`; **0 breakeven exits** verified across all 31 BTC and 67 ETH trades.
2. **Exit Reasons:** BTC: `10 take_profit`, `21 stop`. ETH: `20 take_profit`, `47 stop`. Zero daily-loss-limit or other forced exits.
3. **Exact 3R Target:** `tp_rr_check` verified at `min = 3.000000`, `max = 3.000000` for every single BTC and ETH trade.
4. **Funding Drag:** Longer `3R` holds drove BTC funding (`302.80 USDT`) above combined fees + slippage (`227.53 USDT`).
5. **Test Suite:** `python -m pytest -v` — **50 passed, 0 failed, 0 skipped**.
6. **Preservation:** `strategy.py`, `backtester.py`, `bot.db`, and all Stage 5–35 artifacts remain untouched.

---

## 6. Final Verdicts (Independent)

- **`B-BTC_USDT` Futures (`1:3 No-BE`):** **`INSUFFICIENT EVIDENCE`**
  - Only `31` trades over 19 months (caused by `425.39 hr` avg hold blocking new entries), `3` consecutive losing quarters in 2025, negative LONG performance (`-220.95 USDT`), immediate failure at `1.5x` estimated costs (`-79.45 USDT`), and `+1.05%` total return completely dependent on the top 3 winners (`+815.05 USDT`).
- **`B-ETH_USDT` Futures (`1:3 No-BE`):** **`PROMISING`**
  - Positive on both LONG (`+191.94`) and SHORT (`+428.05`), `67` trades, `PF 1.126`, survives `1.5x` (`+320.91`) and `2.0x` (`+40.44`) estimated cost stress. Not `VERIFIED` due to heavy reliance on top 3 winners (`+878.40` vs `+619.99` net), alternating losing quarters (`2025Q2`, `2025Q4`, `2026Q2`), `6.26%` max drawdown, and slightly weaker risk-adjusted metrics than Stage 35 `1:2 BE18` (`+644.28`, `PF 1.139`, `Max DD 5.70%`). Neither configuration is recommended for live deployment.
