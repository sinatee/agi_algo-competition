# Experiment Results

All tick runs cover the full window `2026-09-09 -> 2026-09-30` (16 trading days).
Raw reports live in `research/results/<Name>.json`, written by
`python tools/backtest.py --file research/<Name>.py --days all --team <team> --json-out research/results/<Name>.json`.

`result/` is git-ignored. The JSON files here are the tracked record.

## Tick backtest comparison (16 days)

| Strategy | Gates Passed | Alpha Eligible | Total Return | Excess Return | Max DD | Calmar Ratio | Avg Exposure | Stocks | Round-Trips | Expected Payoff | max_day_seconds | Conclusion / Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| DefensiveCore (V1) | 5 / 5 | false | -2.5324% | +1.5671% | 2.54% | -0.9976 | 0.6160 | 7 | 24 | 1404.77 | 19.18 | Equal-weight calm basket. Beats the benchmark by 1.57%. Win rate 70.8%, 0 error log entries. |
| DefensiveCoreV2 | 5 / 5 | false | -2.4658% | +1.6337% | 2.55% | -0.9685 | 0.6111 | 7 | 26 | 1150.79 | 16.53 | Same basket, inverse-vol sizes. Slightly better return, excess and Calmar than V1. Lower payoff and slightly higher DD. 0 error log entries. |
| BaselineLowVolSwing | 4 / 5 | false | -4.4151% | -0.3156% | 4.42% | -1.0000 | 0.7332 | 13 | 29 | -3320.15 | 32.89 | Rejected: fails `expected_payoff_gt_0`. Win rate 27.6%. 2 error log entries: TISCO buy orders skipped on the daily volume cap. |

Benchmark over the window: SET50 -4.0995%, Max DD 4.10%. Max DD limit is 1.5x benchmark = 6.1492%.

**V1 vs V2 on 16 days:** V2 is ahead by 0.07% of return and by 0.03 of Calmar. That gap is small enough to be noise on 16 days. The daily screen below is the real evidence for the upgrade.

## Daily screen (628 days, 2023-09-21 -> 2026-11-06)

Made by `python tools/screen_daily.py --out research/results/screen_daily.md`.
The full output, with all regime tables, is in `research/results/screen_daily.md`.

Setup: daily bars from `marketInfo/daily_history` (benchmark is `daily_history/SET50.csv`, which has 758 rows, not the 16-row `benchmark/SET50.csv`). Weekly rebalance, 1% NAV no-trade band, 0.35% cost per full round trip, decisions use bars strictly before the decision day.
Regime: SET50 60-day return, Bull > +5%, Bear < -5%, else Sideways (257 / 277 / 94 days).

| Design | Total Return | Benchmark | Excess | Max DD | Calmar | Avg Exposure | Ann. Turnover (x NAV) | Verdict |
|---|---|---|---|---|---|---|---|---|
| A equal weight (V1 rules) | +8.98% | +18.17% | -9.19% | 14.31% | +0.25 | 0.605 | 9.97 | reference |
| B low-vol + RS vs SET50 | -0.33% | +18.17% | -18.50% | 14.67% | -0.01 | 0.608 | 22.99 | discard: loses in Sideways (-8.15%), doubles churn |
| C inverse-vol + vol target 55-75% | +13.65% | +18.17% | -4.53% | 15.80% | +0.33 | 0.681 | 9.13 | discard: worse than A in Bear (-1.64pp) with DD 10.37 vs 9.03 |
| **E inverse-vol + 55%/65% (V2)** | **+10.45%** | +18.17% | **-7.72%** | **12.27%** | **+0.33** | 0.603 | 8.98 | **winner** |
| D lookback 10d | +4.23% | +18.17% | -13.95% | 12.29% | +0.14 | 0.604 | 25.59 | discard: worst return, 25.6x turnover |
| D lookback 20d | +2.24% | +18.17% | -15.93% | 13.17% | +0.07 | 0.604 | 16.18 | discard: worst return |
| D lookback 60d (= A) | +8.98% | +18.17% | -9.19% | 14.31% | +0.25 | 0.605 | 9.97 | keep 60d |

### Regime detail (excess return vs SET50)

| Design | Bull (257 d) | Sideways (277 d) | Bear (94 d) | Bear Max DD |
|---|---|---|---|---|
| A equal weight | -49.79% | +8.66% | +16.64% | 9.03% |
| B low-vol + RS | -50.38% | -3.74% | +20.69% | 7.55% |
| C inverse-vol + vol target | -42.93% | +8.74% | +15.00% | 10.37% |
| E inverse-vol + 55%/65% | -49.67% | +8.58% | +17.87% | 7.75% |
| D lookback 10d | -53.82% | +6.03% | +18.26% | 7.09% |
| D lookback 20d | -52.26% | +2.48% | +18.46% | 9.25% |

### What the screen decided

1. **Lookback: 60 days.** 10d and 20d lose in every regime and trade 1.6x to 2.6x more. This question is closed.
2. **Relative strength filter: no.** Design B loses money in Sideways, the regime we care about most.
3. **Vol-targeted exposure up to 75%: no.** Design C earns more but takes a bigger bear drawdown (10.37% vs 9.03%) and is worse than V1 in the bear regime.
4. **Inverse-vol sizing: yes.** Design E beats V1 on total return (+1.47pp), Calmar (0.33 vs 0.25), max DD (12.27% vs 14.31%), bear loss (-6.09% vs -7.31%) and turnover (8.98x vs 9.97x). Sideways is a tie.

A defensive book at ~60% exposure cannot match a full bull run, so the bull column is negative by design. The screen judges designs on Sideways and Bear, and on total return.

Caveat: design E was formed after seeing A, B and C, so its daily-screen edge is partly in-sample. Only the 16-day tick test is out-of-sample, and there the edge is small (0.07% of return). Treat V2 as a modest, well-supported upgrade, not a proven winner.

## How to run

```bash
python tools/screen_daily.py --out research/results/screen_daily.md
python tools/validate_submission.py --file research/DefensiveCoreV2.py --dry-run
python tools/backtest.py --file research/DefensiveCoreV2.py --days all --team def_core_v2 --json-out research/results/DefensiveCoreV2.json
```
