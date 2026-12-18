# STAGE 33 — S4 Futures Deep Validation & Condition Analysis Report

**Final Verdict: `PROMISING` (for `S4` `1:2` / `1:3` Futures SHORTs; NOT `VERIFIED` for live deployment)**

## 1. Scope & Safeguards
- **Strategy Preserved**: `S4` (`strategy.py`: `4H EMA50/EMA200` directional filter + `1H ADX(14) > 20` + `1H EMA20/EMA50` alignment + `EMA20 pullback` OR `20-bar breakout + 1.2x volume` + `20-bar structural swing SL`).
- **Markets**: `B-BTC_USDT` Futures & `B-ETH_USDT` Futures only (Spot excluded).
- **Period & Capital**: `2026-01-11` to `2026-12-08`, `20,000.00 USDT` initial capital, `0.5%` risk/trade incl. fees & slippage, `5%` UTC daily loss limit.
- **Cost Provenance**: Futures taker fee (`0.059%`/side incl. 18% GST), slippage (`0.05%`/side), and funding (`0.01%`/8h) are **`ESTIMATED`** (actual account Futures fill-level fee `%` and slippage remain unavailable in local CoinDCX exports).

## 2. LONG vs. SHORT Analysis (`V1_1to2_BE18` & `V2_1to3_BE25`)
S4 profitability on **both** BTC and ETH Futures is **100% driven by `SHORT` trades**, while `LONG` trades lose money on every single configuration:

| Pair | Variant | Side | Trades | WR % | Net PnL (USDT) | PF | Max DD % | Avg MAE (R) | Avg MFE (R) |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| `B-BTC_USDT` | `V1_1to2_BE18` | `LONG` | 25 | 36.00% | **-171.85** | 0.898 | 3.22% | 0.950 | 1.122 |
| `B-BTC_USDT` | `V1_1to2_BE18` | `SHORT` | 21 | 52.38% | **+894.29** | 1.825 | 2.15% | 0.845 | 1.509 |
| `B-BTC_USDT` | `V2_1to3_BE25` | `LONG` | 27 | 22.22% | **-693.78** | 0.681 | 5.12% | 0.993 | 1.171 |
| `B-BTC_USDT` | `V2_1to3_BE25` | `SHORT` | 19 | 31.58% | **+480.24** | 1.428 | 5.09% | 0.759 | 1.789 |
| `B-ETH_USDT` | `V1_1to2_BE18` | `LONG` | 21 | 33.33% | **-248.52** | 0.828 | 3.60% | 0.971 | 1.321 |
| `B-ETH_USDT` | `V1_1to2_BE18` | `SHORT` | 29 | 41.38% | **+438.00** | 1.253 | 4.51% | 0.861 | 1.236 |
| `B-ETH_USDT` | `V2_1to3_BE25` | `LONG` | 22 | 27.27% | **-51.42** | 0.969 | 3.62% | 1.045 | 1.365 |
| `B-ETH_USDT` | `V2_1to3_BE25` | `SHORT` | 20 | 35.00% | **+596.57** | 1.443 | 4.00% | 0.865 | 1.463 |

## 3. Entry Types (`V1_1to2_BE18`) — Asset Divergence
- **BTC Futures**: `ema20_pullback` (`n=29`, `48.28%` WR, **`+826.77`**, `PF 1.532`) drives all profits, while `breakout_volume` (`n=17`, `35.29%` WR, `-104.33`, `PF 0.914`) loses.
- **ETH Futures**: Opposite pattern — `breakout_volume` (`n=17`, `47.06%` WR, **`+485.72`**, `PF 1.514`) drives all profits, while `ema20_pullback` (`n=33`, `33.33%` WR, `-296.25`, `PF 0.868`) loses.

## 4. Market Regime x Direction (`V1_1to2_BE18`, Zero Look-Ahead)
- **`DOWNTREND` + `SHORT`**: BTC (`n=15`, `60.00%` WR, **`+983.81`**, `PF 2.487`); ETH (`n=26`, `42.31%` WR, **`+460.81`**, `PF 1.301`).
- **`UPTREND` + `LONG`**: BTC (`n=22`, `36.36%` WR, `-144.15`, `PF 0.903`); ETH (`n=13`, `38.46%` WR, `+15.89`, `PF 1.019`).
- **`CHOP_TRANSITION`**: Loses on every asset and direction (`-27.70` & `-89.52` BTC; `-264.42` & `-22.82` ETH).

## 5. Investigation of Stage 32 BTC Trade-Count Anomaly (`46` vs. `12` Trades)
- **Root Cause Proven**: Both `V2_1to3_BE25` (`46` trades) and `V3_1to3_NoBE` (`12` trades) take the **exact same first 5 trades** (`opened_at` identical).
- **Exact Divergence at Trade #5 (`opened_at = 1769886000.0`)**:
  - In `V2_1to3_BE25`, Trade #5 reached `+2.5R` and exited at **`breakeven`** (`closed_at = 1776434400.0`, `1,819.0h`, `-28.84 USDT`), freeing `open_pos = None` so `V2` entered **41 more trades**.
  - In `V3_1to3_NoBE`, Trade #5 never moved SL to breakeven and stayed open for **`5,582.0 hours` (232.6 days)** before hitting its original `stop` at `closed_at = 1789981200.0` (`-183.68 USDT`), **blocking 42+ subsequent signals** (`1,005` blocked bar signals vs. `963` in `V2`) under the single-open-position rule!
- Therefore, `V3`'s `12`-trade result is an artifact of one 232-day open trade blocking Q2 and Q3 (`val_n = 0`).

## 6. Cost Sensitivity (`V1_1to2_BE18`, `ESTIMATED` Costs) & Walk-Forward
- **Cost Sensitivity**:
  - BTC Futures remains net positive across `0.5x` (`+1,051.72`, `PF 1.384`), `1.0x` (`+722.44`, `PF 1.260`), `1.5x` (`+426.31`, `PF 1.152`), and `2.0x` (`+157.67`, `PF 1.055`).
  - ETH Futures is positive at `0.5x` (`+427.19`, `PF 1.135`) and `1.0x` (`+189.47`, `PF 1.060`), but turns negative at `1.5x` (`-30.88`, `PF 0.990`) and `2.0x` (`-235.94`, `PF 0.927`).
- **Walk-Forward (`V1_1to2_BE18`)**:
  - BTC: `Q1 +152.11 (12)`, `Q2 +453.92 (11)`, `Q3 -431.40 (7)`, `Q4/OOS +547.81 (16)`.
  - ETH: `Q1 -37.35 (17)`, `Q2 -225.03 (13)`, `Q3 -73.41 (14)`, `Q4/OOS +525.26 (6)`.

## 7. Final Verdict: **`PROMISING`** *(Not Ready for Live Deployment)*
- S4 (`1:2` `V1` on BTC and `1:2`/`1:3` on ETH) demonstrates genuine structural edge in **`DOWNTREND` + `SHORT`** trades (`+983.81` BTC, `+460.81` ETH) and survives `1.0x` estimated Futures costs with low drawdowns (`4.40%`–`6.37%`).
- However, it cannot be classified `VERIFIED` because:
  1. `LONG` trades lose on both assets across all variants (`-171.85` to `-693.78` BTC; `-51.42` to `-248.52` ETH).
  2. `CHOP_TRANSITION` loses across all configurations.
  3. ETH Futures fails `1.5x` cost stress (`-30.88`) and has only `6` OOS trades (`Q1–Q3` all negative).
  4. Entry-type consistency diverges between BTC (`ema20_pullback` wins) and ETH (`breakout_volume` wins).
  5. Futures fee `%` and slippage remain `ESTIMATED` pending fill-level CoinDCX verification.
