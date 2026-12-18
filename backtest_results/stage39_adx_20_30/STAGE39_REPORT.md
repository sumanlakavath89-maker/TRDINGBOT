# Stage 39 — ADX 20–30 Filtered S4.4 BTC Futures Backtest

**Date:** 2026-12-13  
**Mode:** Strictly Read-Only Research Backtest  
**Rule Change Tested:** Restrict BOTH LONG (`Bullish 4H + ema20_pullback`) and SHORT (`Bearish 4H + breakout_volume`) entries to **`20.0 <= ADX(14) <= 30.0`** on closed 1H candles (zero look-ahead). All other S4.4 settings (`20,000 USDT`, `0.5%` risk incl. charges, `3R` TP, Breakeven `Disabled`, `5%` UTC daily loss limit, `2025-05-06..2026-12-08`, `ESTIMATED` costs: `0.059%`/side fee, `0.05%`/side slip, `0.01%`/8h funding) remain identical.

---

## 1. Original S4.4 (`ADX > 20`) vs. Stage 39 (`ADX 20–30`)

| Configuration | Trades (L / S) | Wins | Win Rate | Gross PnL | Fees | Slippage | Funding | Net PnL | PF | Expectancy | Max DD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **S4.4 Original (`ADX > 20`)** | 61 (33 / 28) | 20 | 32.79% | +1,608.87 | 306.00 | 259.34 | 317.55 | **+726.01** | 1.163 | +11.90 | 4.10% |
| ↳ `S4.4 LONG slice` | 33 (33 / 0) | 9 | 27.27% | +204.50 | 197.63 | 167.50 | 176.27 | **-336.87** | 0.870 | -10.21 | — |
| ↳ `S4.4 SHORT slice` | 28 (0 / 28) | 11 | 39.29% | +1,404.37 | 108.37 | 91.84 | 141.28 | **+1,062.88** | 1.569 | +37.96 | — |
| **Stage 39 (`ADX 20–30`)** | 78 (50 / 28) | 22 | 28.21% | +806.34 | 507.32 | 429.93 | 297.04 | **-427.92** | 0.926 | -5.49 | 7.77% |
| ↳ `S39 LONG slice` | 50 (50 / 0) | 11 | 22.00% | -521.53 | 381.47 | 323.27 | 168.06 | **-1,394.29** | 0.652 | -27.89 | — |
| ↳ `S39 SHORT slice` | 28 (0 / 28) | 11 | 39.29% | +1,327.87 | 125.85 | 106.66 | 128.98 | **+966.37** | 1.538 | +34.51 | — |
| `S39 Standalone LONG` | 51 (51 / 0) | 11 | 21.57% | -604.92 | 376.41 | 319.00 | 173.86 | **-1,474.19** | 0.632 | -28.91 | 8.32% |
| `S39 Standalone SHORT` | 28 (0 / 28) | 11 | 39.29% | +1,389.48 | 130.93 | 110.98 | 134.08 | **+1,013.51** | 1.542 | +36.20 | 4.09% |

### Why `ADX 20–30` Performed Worse
- Filtering out `ADX > 30` (`247` signals rejected) removed slow-moving `ADX > 30` positions that previously kept the single-position slot occupied (`blocked_open_position_or_same_bar` dropped from `543` to `279`).
- Freed from slot blocking, the strategy entered **`17` additional `ADX 20–30` LONG pullbacks** (`50` vs `33`), causing LONG net PnL to collapse from `-336.87` to **`-1,394.29 USDT`** (`22.00%` WR, `PF 0.652`) and nearly doubling combined fees + slippage (`937.25` vs `565.34 USDT`).

---

## 2. Reconciliation & Signal Log

- **S4.4 Original:** `33` LONG (`-336.87`) + `28` SHORT (`+1,062.88`) = `61` closed trades, **`+726.01 USDT`** (`62` executed, `1` open at end-of-backtest).
- **Stage 39 (`ADX 20–30`):** `50` LONG (`-1,394.29`) + `28` SHORT (`+966.37`) = `78` closed trades, **`-427.92 USDT`** (`79` executed, `1` open at end-of-backtest).
- **Signal Log:** `247` `rejected_adx_gt_30`, `584` `rejected_bearish_SHORT_ema20_pullback`, `123` `rejected_bullish_LONG_breakout_volume`, `303` `rejected_sideways_regime`, `279` `blocked_open_position_or_same_bar`, `79` `executed`.

---

## 3. Walk-Forward & Cost Sensitivity

| Window | S4.4 Original Net (Trades, WR, PF) | Stage 39 `ADX 20–30` Net (Trades, WR, PF) |
|---|---|---|
| `WF1 (2025-05-06..2025-09-30)` | +208.57 (11 tr, 36.4%, PF 1.273) | **-490.48** (21 tr, 23.8%, PF 0.704) |
| `WF2 (2025-10-01..2026-02-28)` | +1,015.99 (18 tr, 44.4%, PF 1.959) | **+905.19** (19 tr, 42.1%, PF 1.784) |
| `WF3 (2026-03-01..2026-07-31)` | -6.86 (17 tr, 29.4%, PF 0.994) | **+38.88** (16 tr, 31.3%, PF 1.034) |
| `WF4 (2026-08-01..2026-12-08)` | -542.04 (16 tr, 18.8%, PF 0.591) | **-734.92** (21 tr, 19.1%, PF 0.568) |

| Cost Multiplier (`ESTIMATED`) | S4.4 Original Net (PF, DD) | Stage 39 `ADX 20–30` Net (PF, DD) |
|---|---|---|
| `1.0x` | +726.01 (1.163, 4.10%) | **-427.92** (0.926, 7.77%) |
| `1.5x` | +237.96 (1.053, 4.92%) | **-961.94** (0.834, 8.10%) |
| `2.0x` | -194.07 (0.957, 5.66%) | **-1,422.48** (0.755, 9.35%) |

---

## 4. Final Verdict: **`REJECT`**

Applying `ADX 20–30` to both LONG and SHORT degraded net PnL (`+726.01 -> -427.92 USDT`), profit factor (`1.163 -> 0.926`), win rate (`32.79% -> 28.21%`), and maximum drawdown (`4.10% -> 7.77%`), while increasing trade turnover and transaction costs.
