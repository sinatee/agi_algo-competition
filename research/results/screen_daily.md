# Daily screener: defensive designs across regimes

Data: `marketInfo/daily_history` from 2024-04-01 to 2026-11-06 (628 trading days). Costs: 0.35% per full round trip. Weekly rebalance. Regime: SET50 60-day return, Bull > +5%, Bear < -5%, else Sideways.

> This is a daily-bar screen. It has no intraday stops, so it ranks designs. It does not replace the tick backtest.

## Overall

| Design | Total Return | Benchmark | Excess | Max DD | Calmar | Avg Exposure | Ann. Turnover (x NAV) | Trades |
|---|---|---|---|---|---|---|---|---|
| A_lowvol60_sma20 | +8.98% | +18.17% | -9.19% | 14.31% | +0.25 | 0.605 | 9.97 | 402 |
| B_lowvol60_rs | -0.33% | +18.17% | -18.50% | 14.67% | -0.01 | 0.608 | 22.99 | 707 |
| C_invvol_voltarget | +13.65% | +18.17% | -4.53% | 15.80% | +0.33 | 0.681 | 9.13 | 497 |
| E_invvol_binary | +10.45% | +18.17% | -7.72% | 12.27% | +0.33 | 0.603 | 8.98 | 460 |
| D_lookback10 | +4.23% | +18.17% | -13.95% | 12.29% | +0.14 | 0.604 | 25.59 | 747 |
| D_lookback20 | +2.24% | +18.17% | -15.93% | 13.17% | +0.07 | 0.604 | 16.18 | 542 |
| D_lookback60 | +8.98% | +18.17% | -9.19% | 14.31% | +0.25 | 0.605 | 9.97 | 402 |

## Bull regime

| Design | Days | Total Return | Benchmark | Excess | Max DD | Calmar | Avg Exposure |
|---|---|---|---|---|---|---|---|
| A_lowvol60_sma20 | 257 | +12.79% | +62.58% | -49.79% | 5.77% | +2.17 | 0.625 |
| B_lowvol60_rs | 257 | +12.19% | +62.58% | -50.38% | 10.78% | +1.11 | 0.626 |
| C_invvol_voltarget | 257 | +19.65% | +62.58% | -42.93% | 4.76% | +4.04 | 0.683 |
| E_invvol_binary | 257 | +12.91% | +62.58% | -49.67% | 5.28% | +2.39 | 0.622 |
| D_lookback10 | 257 | +8.76% | +62.58% | -53.82% | 7.77% | +1.10 | 0.622 |
| D_lookback20 | 257 | +10.31% | +62.58% | -52.26% | 7.84% | +1.29 | 0.622 |
| D_lookback60 | 257 | +12.79% | +62.58% | -49.79% | 5.77% | +2.17 | 0.625 |

## Sideways regime

| Design | Days | Total Return | Benchmark | Excess | Max DD | Calmar | Avg Exposure |
|---|---|---|---|---|---|---|---|
| A_lowvol60_sma20 | 277 | +4.25% | -4.41% | +8.66% | 4.26% | +0.91 | 0.599 |
| B_lowvol60_rs | 277 | -8.15% | -4.41% | -3.74% | 10.66% | -0.70 | 0.602 |
| C_invvol_voltarget | 277 | +4.33% | -4.41% | +8.74% | 5.07% | +0.77 | 0.705 |
| E_invvol_binary | 277 | +4.16% | -4.41% | +8.58% | 4.15% | +0.91 | 0.599 |
| D_lookback10 | 277 | +1.62% | -4.41% | +6.03% | 5.27% | +0.28 | 0.599 |
| D_lookback20 | 277 | -1.93% | -4.41% | +2.48% | 6.34% | -0.28 | 0.599 |
| D_lookback60 | 277 | +4.25% | -4.41% | +8.66% | 4.26% | +0.91 | 0.599 |

## Bear regime

| Design | Days | Total Return | Benchmark | Excess | Max DD | Calmar | Avg Exposure |
|---|---|---|---|---|---|---|---|
| A_lowvol60_sma20 | 94 | -7.31% | -23.96% | +16.64% | 9.03% | -2.04 | 0.568 |
| B_lowvol60_rs | 94 | -3.27% | -23.96% | +20.69% | 7.55% | -1.13 | 0.574 |
| C_invvol_voltarget | 94 | -8.95% | -23.96% | +15.00% | 10.37% | -2.14 | 0.609 |
| E_invvol_binary | 94 | -6.09% | -23.96% | +17.87% | 7.75% | -2.00 | 0.560 |
| D_lookback10 | 94 | -5.70% | -23.96% | +18.26% | 7.09% | -2.05 | 0.568 |
| D_lookback20 | 94 | -5.50% | -23.96% | +18.46% | 9.25% | -1.52 | 0.570 |
| D_lookback60 | 94 | -7.31% | -23.96% | +16.64% | 9.03% | -2.04 | 0.568 |

## Verdict rule

A design is stable only if: (1) average exposure >= 0.50, (2) annual turnover no more than 1.2x the current design (no added churn), (3) its regime excess is no worse than the current design in every regime (0.25pp tolerance for noise), and (4) its excess is positive in Sideways and Bear. A ~60% invested defensive book cannot match a full bull run, so positive bull excess is not a fair bar.

## Stable designs ranked (worst regime first)

| Rank | Design | Bear excess | Worst-regime excess | Overall excess | Bear Max DD |
|---|---|---|---|---|---|
| 1 | E_invvol_binary | +17.87% | -49.67% | -7.72% | 7.75% |
| 2 | A_lowvol60_sma20 | +16.64% | -49.79% | -9.19% | 9.03% |
| 3 | D_lookback60 | +16.64% | -49.79% | -9.19% | 9.03% |
