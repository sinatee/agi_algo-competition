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

The adaptive-bull study below tested 22 more designs against E on the same 628
days. None passed. See that section before changing the exposure rule.

## Adaptive-bull study (628 days): no upgrade, keep DefensiveCoreV2

Goal: close the bull gap. E is strong in Sideways (+8.58% excess) and Bear
(+17.87%), but its 628-day overall excess is -7.72% because the bull block
returns only +12.91% against a +62.58% benchmark.

### First, a check on the premise

Cash drag is not the main cause. E's bull block earns +12.91% at 0.622 average
exposure, so the basket alone returns about +21.6%. Even at 95% exposure the
same basket gives about +15.5%, against a +62.6% benchmark. **Exposure alone
recovers about 3 of the 49.7 lost points. The basket is the bigger problem.**

### Designs tested (`tools/screen_daily.py`)

All use inverse-vol weights. "Bull" here means a slow confirmation, not the
SMA20 rule: F = close > SMA60 and SMA20 > SMA50; S = close > SMA60 and 60-day
index return > 5% (the same rule that labels the Bull block).

| Design | What changed | Excess | Max DD | Turnover | H1 excess | H2 excess | Verdict |
|---|---|---|---|---|---|---|---|
| E (V2) | reference | -7.72% | 12.27% | 8.98x | -1.39% | -6.46% | current |
| R_ramp80/90/95 | exposure ramps 0.55 -> 0.80/0.90/0.95 on index vs SMA60 | -8.51% / -8.54% / -8.36% | 13.6-14.6% | 8.9-10.0x | -3.0% to -3.8% | -3.9% to -5.2% | worse than E in both halves |
| F_conf85/90/95 | exposure 0.55/0.65/0.85-0.95 on slow confirmed bull | -2.53% / -1.63% / **-0.61%** | 15.0-16.0% | 10.6-11.5x | -3.02% / -3.16% / -3.35% | +1.41% / +2.61% / +4.02% | fails: worse than E in H1 by 1.6-2.0pp |
| S_strict85/90/95 | exposure 0.85-0.95 on strict bull gate | -5.49% / -5.32% / -5.15% | 14.3-15.1% | 10.5-11.4x | -3.9% to -4.7% | -0.7% to +0.9% | fails: worse than E in H1 |
| S_size90/95 | as S, but hold the 6 most traded names in bull | -3.72% / -2.96% | 12.9-13.2% | **13.4-13.7x** | -1.52% / -1.75% | -1.95% / -0.82% | fails: turnover > 12x, Sideways +4.24% vs +8.58% |
| HS_size90/85 | S_size with hysteresis (on 5%, off 2%) | -3.72% / -4.23% | 12.8-12.9% | 11.1-11.5x | -1.52% / -1.41% | -1.95% / -2.66% | fails: Sideways falls to +1.62% / +2.34% |
| G_mom60/120, H_* | risk-adjusted momentum ranking in bull | -7.53% / -4.98% | 16.5% / 12.2% | **18.7-21.8x** | -6.33% / -0.95% | +0.53% / -4.09% | reject: buys tops, Sideways -11.16% / -6.59% |

Split halves: H1 = 314 days, benchmark -6.45%; H2 = 314 days, benchmark +26.31%.

### Why each idea failed

1. **Momentum ranking in bull: dead.** 60d and 120d risk-adjusted momentum
   bought the tops of short rallies. Sideways excess fell to -11.16% and -6.59%
   and turnover doubled. This idea is closed.
2. **Smooth exposure ramp: no gain.** A gradient on index distance from SMA60
   never reaches high exposure fast enough to matter, and it makes H1 worse.
3. **Higher exposure alone (F): pure beta, not alpha.** At 0.95 it turns the
   overall excess from -7.72% to -0.61%, but *all* of the gain sits in H2 (the
   +26% benchmark half). In H1 (a -6.45% market) it is 2pp worse than E, and max
   DD rises from 12.27% to 16.02%. It is a leveraged bet on one regime, so it
   fails the both-halves rule.
4. **Market-like sleeve in bull (S_size): fragile.** It looked like the best
   idea, but it dies under three small changes:
   - bull gate at 8% instead of 5% -> H2 excess -5.90% (was -1.95%);
   - bull gate at 10% -> H2 excess -5.72%;
   - 12 names instead of 6 -> overall excess -9.67%, worse than E.
   A result that lives only at one cutoff and one basket size is noise. It also
   breaks the 12x turnover cap (13.35x) and gives up the Sideways edge.
5. **Hysteresis: helps churn, breaks the edge.** Turnover fell to 11.5x, but
   Sideways excess collapsed from +8.58% to +1.62%.

### Decision

**No adaptive design passed. `research/AdaptiveCoreV1.py` was not created.**
DefensiveCoreV2 stays the candidate, with the same 0.55/0.65 exposure rule.

This is a real limit, not a missing parameter: a long-only, low-vol, cash-heavy
book cannot reach a +62% bull run with 6 calm names. On this data the bull gap
can only be bought with beta, and that beta loses in the flat and falling halves.

### Next best directions (in order)

1. **Keep V2 and aim at Risk Control, not Alpha.** Best Alpha needs Excess >= 0.
   A defensive book gets that in Sideways and Bear, not in Bull. Risk Control
   ranks by Calmar, where V2 is the best of all tested designs.
2. **Only chase bull beta with a much longer history.** Any bull sleeve test
   should run on 10+ years, so several real bull markets decide it. The current
   data has one bull (2024-2026) and the gain came from that single run.
3. **Do not add parameters from this screen.** Every serious attempt already
   failed the split-half or turn-ver rule.

## How to run

```bash
python tools/screen_daily.py --out research/results/screen_daily.md
python tools/validate_submission.py --file research/DefensiveCoreV2.py --dry-run
python tools/backtest.py --file research/DefensiveCoreV2.py --days all --team def_core_v2 --json-out research/results/DefensiveCoreV2.json
```
