# Experiment Results

For the idea and rules of each strategy, read `research/STRATEGIES.md`.

The first tick window was `2026-09-09 -> 2026-09-30` (16 trading days).
New data arrived on 2026-12-15 and extends the tick set to
`2026-09-09 -> 2026-12-14` (64 trading days, 48 new days).
See the "64-day tick test" section below for the new results.

Raw reports live in `research/results/`. The 16-day reports keep their old
names. The 64-day reports have the suffix `_64d`.

`result/` is git-ignored. The JSON files here are the tracked record.

## Tick backtest comparison (16 days)

| Strategy | Gates Passed | Alpha Eligible | Total Return | Excess Return | Max DD | Calmar Ratio | Avg Exposure | Stocks | Round-Trips | Expected Payoff | max_day_seconds | Conclusion / Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| DefensiveCore (V1) | 5 / 5 | false | -2.5324% | +1.5671% | 2.54% | -0.9976 | 0.6160 | 7 | 24 | 1404.77 | 19.18 | Equal-weight calm basket. Beats the benchmark by 1.57%. Win rate 70.8%, 0 error log entries. |
| DefensiveCoreV2 | 5 / 5 | false | -2.4658% | +1.6337% | 2.55% | -0.9685 | 0.6111 | 7 | 26 | 1150.79 | 16.53 | Same basket, inverse-vol sizes. Slightly better return, excess and Calmar than V1. Lower payoff and slightly higher DD. 0 error log entries. |
| **DefensiveCoreV3** | 5 / 5 | false | **-2.0794%** | **+2.0201%** | **2.08%** | -1.0000 | 0.5864 | 7 | 19 | **1995.08** | 18.14 | Best of the four. V2 plus 7 slots and the rank buffer (#12). Fewer rotation sells (6 vs 14), so the payoff and the win rate jump. Same result if the runner starts a fresh process each day. 0 error log entries. |
| BaselineLowVolSwing | 4 / 5 | false | -4.4151% | -0.3156% | 4.42% | -1.0000 | 0.7332 | 13 | 29 | -3320.15 | 32.89 | Rejected: fails `expected_payoff_gt_0`. Win rate 27.6%. 2 error log entries: TISCO buy orders skipped on the daily volume cap. |

Benchmark over the window: SET50 -4.0995%, Max DD 4.10%. Max DD limit is 1.5x benchmark = 6.1492%.

**V1 vs V2 on 16 days:** V2 is ahead by 0.07% of return and by 0.03 of Calmar. That gap is small enough to be noise on 16 days. The daily screen below is the real evidence for the upgrade.

## 64-day tick test (new data, 2026-09-09 -> 2026-12-14)

Data: `marketInfo/tradeSim_ticks.zip` and `marketInfo/tradeSim_history.zip`,
extracted on top of `marketInfo/` on 2026-12-15.
Ticks: 64 days. Daily history and benchmark: now end 2026-12-14.
The 48 new tick days cover 2026-10-01 -> 2026-12-14, and include the SET
tick-size change on 2026-11-16.
The universe did not change: the same 48 symbols.

Reports: `research/results/<Name>_64d.json`.
Benchmark over 64 days: SET50 -8.7133%, Max DD 10.8563%.
The Max DD limit is 1.5x benchmark = 16.2844%.

| Strategy | Gates Passed | Total Return | Excess Return | Max DD | Calmar Ratio | Avg Exposure | Stocks | Round-Trips | Expected Payoff | Win Rate | Errors |
|---|---|---|---|---|---|---|---|---|---|---|---|
| DefensiveCore (V1) | 4 / 5 | -2.7404% | +5.9729% | 4.24% | -0.6470 | 0.5979 | 12 | 157 | **-1950.52** | 33.12% | 0 |
| DefensiveCoreV2 | 4 / 5 | -2.2609% | +6.4524% | 4.13% | -0.5476 | 0.6616 | 13 | 185 | **-1140.78** | 41.62% | 0 |
| **DefensiveCoreV3** | 4 / 5 | **-1.3354%** | **+7.3778%** | **3.44%** | **-0.3885** | 0.5619 | 11 | 152 | **-988.85** | 53.29% | 0 |
| BaselineLowVolSwing | 4 / 5 | -4.9385% | +3.7747% | 7.33% | -0.6737 | 0.8163 | 29 | 412 | **-1236.34** | 61.65% | 6 |

All four strategies FAIL one gate: `expected_payoff_gt_0`.
All round-trip checks are MATCH.
BaselineLowVolSwing has 6 error log entries (volume-cap skips on TISCO, BH,
SCC and BDMS). The other three have 0 error log entries.

**What the new data says**

1. **V3 is still the best of the four on return, excess, max DD and Calmar.**
   It lost only 1.34% while the benchmark fell 8.71%.
2. **The payoff gate failed for every strategy.** In the first 16 days V3 had
   19 round-trips and a payoff of +1995.08. In the next 48 days the book added
   133 round-trips and the payoff fell to -988.85.
   A +2.5% win against a -5.0% stop needs more than 2 wins per loss.
   Over more days, the losses outweigh the wins.
3. **The first 16 days of the 64-day run match the old 16-day run exactly.**
   The data update did not change old results.
4. **The daily history and daily tools were re-run on 2026-12-15.** The
   updated results (652 days, to 2026-12-14) are in the next section.
   The older 628-day sections below are kept for history.

## 11-step validation worklow (new, 2026-12-15)

Checklist: `research/VALIDATION_CHECKLIST.md`. Runner: `tools/validate_checklist.py`.
Reports: `research/results/validation_DefensiveCoreV3.json` and
`research/results/validation_CandRetry.json`.

### Data split and IS candidate selection

- Tick days: 64 (`2026-09-09 -> 2026-12-14`).
- In-sample: first 44 days (`2026-09-09 -> 2026-11-12`, 68.8%).
- Out-of-sample: last 20 days (`2026-11-13 -> 2026-12-14`, 31.2%). It
  includes the 2026-11-16 SET tick-size change.

IS exit diagnostic for V3 (120 closed lots, 44-day fresh tick run):

| Exit cause | Lots | Win rate | Avg P&L (THB) | Total P&L (THB) |
|---|---|---|---|---|
| Take-profit (+2.5%) | 51 | 100.0% | +1,954.83 | +99,696.32 |
| Stop-loss (-5.0%) | 69 | 0.0% | -3,273.85 | -225,895.56 |
| Rotation (primary) | 0 | - | - | - |

The #1 structural cause is the payoff asymmetry: each stop-loss is larger
than each take-profit and loss lots are bigger. Rotation is not the cause.

Minimal exit fixes tested on the 44-day IS ticks. V3 selection rules
(60-day low vol, inverse-vol sizes, 7 slots, rank buffer #12) are unchanged.

| Candidate | IS Gates | IS Return | IS Excess | IS Max DD | IS Avg Exp | IS RT | IS Win | IS Payoff |
|---|---|---|---|---|---|---|---|---|
| DefensiveCoreV3 | 4/5 | -1.6508% | +4.2353% | 3.44% | 0.5707 | 120 | 42.50% | -1,051.66 |
| TP 5.0% (CandTP50) | 4/5 | -1.7755% | +4.1106% | 3.40% | 0.5756 | 88 | 22.70% | -1,758.65 |
| TP 4.0% (CandTP40) | 4/5 | -1.8505% | +4.0356% | 3.42% | 0.5746 | 97 | 28.87% | -1,589.56 |
| Same-day exit retry (CandRetry) | 4/5 | -2.5177% | +3.3684% | 3.96% | 0.5521 | 253 | 65.60% | **-684.45** |
| TP 5.0% + exit retry | 4/5 | -1.9084% | +3.9777% | 3.84% | 0.5726 | 177 | 43.50% | -1,227.02 |

No candidate passes the IS payoff gate. `CandRetry` has the least-negative IS
payoff and was taken forward as the best IS candidate for the full 11-step
suite. It is not a clear winner: its return is lower and its DD is higher.

### Full 11-step comparison: DefensiveCoreV3 vs CandRetry

| Step | Check | DefensiveCoreV3 | CandRetry |
|---|---|---|---|
| 1 | Costs | PASS: 0.16799%/side + 1 tick; daily 0.35% RT; swap N/A | Same |
| 2 | IS 44d tick | 4/5; ret -1.6508%, excess +4.2353%, DD 3.44%, exp 0.5707, RT 120, payoff -1,051.66 | 4/5; ret -2.5177%, excess +3.3684%, DD 3.96%, exp 0.5521, RT 253, payoff -684.45 |
| 3 | OOS 20d tick | **4/5**; ret -1.1073%, excess +2.4342%, DD 2.62%, exp 0.5442, RT 25, win 0.00%, payoff -2,647.54 | **4/5**; ret -1.9287%, excess +1.6128%, DD 2.69%, exp 0.5249, RT 52, win 21.15%, payoff -2,332.35 |
| 4 | Sensitivity +/-20% (64d ticks) | TP-: 4/5 payoff -1,316.23; TP+: 4/5 -981.11; SL-: 4/5 -694.99; SL+: 4/5 -1,085.47 -> FAIL | TP-: 4/5 -1,044.87; TP+: 4/5 -901.69; SL-: 4/5 -978.64; SL+: 4/5 -753.47 -> FAIL |
| 5 | Sample size | Daily 158.5 RT/yr; tick IS 54.5, OOS 25.0, full 47.5 RT/20d -> PASS | Daily 158.5 RT/yr (daily model ignores retry); tick IS 115.0, OOS 52.0, full 103.8 RT/20d -> PASS |
| 6 | Market regimes (daily) | Bull +18.12% (ex -44.45%), Sideways +5.74% (+10.13%), Bear -6.54% (+18.13%) | Same daily model |
| 7 | Yearly (daily) | 2024 partial -0.68% DD 4.98% Calmar -0.14; 2025 +2.60% DD 8.33% Calmar +0.31; 2026 partial +14.55% DD 4.29% Calmar +3.39 | Same daily model |
| 8 | Full 64d tick | **4/5**; ret -1.3354%, excess +7.3778%, DD 3.44%, exp 0.5619, RT 152, payoff -988.85, err 0, MATCH | **4/5**; ret -4.1710%, excess +4.5423%, DD 4.84%, exp 0.5516, RT 332, payoff -1,175.82, err 0, MATCH |
| 8 | Fresh process/day 64d | **4/5**; ret -2.3894%, excess +6.3239%, DD 3.50%, exp 0.5626, RT 137, payoff -1,770.54, err 0, MATCH | **4/5**; ret -2.9834%, excess +5.7299%, DD 3.94%, exp 0.5539, RT 297, payoff -844.85, err 0, MATCH |
| 9 | Cost stress 1.5x / 2.0x | 1.5x: ret +11.25%, excess -5.72%, payoff 2,799.24; 2.0x: ret +6.05%, excess -10.93%, payoff 1,537.41 | Same daily model |
| 10 | Monte Carlo OOS | 25 trades, P(payoff>0) = 0.0%, mean -2,647.54, p95 worst DD 0.87% | 52 trades, P(payoff>0) = 0.1%, mean -2,332.35, p95 worst DD 1.78% |
| 11 | Walk-forward daily 20d | 127 overlapping: 5/5 58.3%, payoff 63.0%, med Calmar +0.027; 32 independent: 5/5 59.4%, payoff 62.5% | Same daily model |

### Statistical warnings (what is not meaningful on this dataset)

- **20-day OOS is one short path.** V3 OOS has 25 closed lots and a 0% win
  rate. Slice 2 earlier had 45 lots and a 100% win rate. That swing is path
  and boundary effects, not an estimate of edge. The OOS check is a veto, not
  a statistically strong test.
- **The +/-20% sensitivity grid is one 64-day path.** Four runs per strategy
  cannot prove robustness; it only catches fragile parameter cliffs.
- **The 100 RT/year target is a heuristic.** Many round-trips come from small
  refill lots closed by the same exit event, so they are correlated.
- **Daily regime and yearly numbers are descriptive.** 2024 starts in April
  (181 days) and 2026 ends on 2026-12-14 (229 days). Only 2025 is a full
  calendar year; there are only a few regime episodes.
- **Cost stress, daily screen and yearly/regime tables ignore tick mechanics.**
  They have no intraday TP/SL, no partial-fill tick cap and no tick slippage.
  They cannot validate CandRetry: its daily numbers are identical to V3 by
  construction.
- **Monte Carlo assumes independent trades.** The 25-52 OOS lots share the
  same symbols, exits and market regime. The bootstrap probability is not a
  live probability.
- **Walk-forward windows overlap.** 127 rolling windows reuse the same days;
  only 32 are non-overlapping, and even they reuse the same 2024-2026 history.

### Verdict

`CandRetry` fails every key check: OOS 5/5 (4/5), full 64d 5/5 (4/5), fresh
process per day 5/5 (4/5), and all four +/-20% sensitivity runs. No candidate
passes all key checks. **No `research/DefensiveCoreV4.py` was created.** Keep
`research/DefensiveCoreV3.py` as the safest available strategy, with the known
risk that its Expected Payoff is negative on this 64-day tick sample.

## Exit diagnostic: why DefensiveCoreV3 has negative Expected Payoff

Tool: `research/diag_v3_exits.py`. It replays the 64-day transaction log and
classifies each closed lot by the first exit condition that fired on its
closing sell order. The lot totals match the engine exactly (152 lots,
-150,305.19 THB before the engine's public P&L line).

| Exit cause | Lots | Win rate | Avg P&L (THB) | Total P&L (THB) |
|---|---|---|---|---|
| Take-profit (+2.5%) | 81 | 100.0% | +2,479.17 | +200,812.79 |
| Stop-loss (-5.0%) | 71 | 0.0% | -4,945.32 | -351,117.97 |
| Rank rotation (primary) | 0 | - | - | - |
| Trend break (primary) | 0 | - | - | - |
| **All closed lots** | **152** | **53.3%** | **-988.85** | **-150,305.19** |

Findings:

1. **Rotation is not the problem.** No sell was triggered by the rank
   rotation rule. One TP lot also flagged rotation; one SL lot also flagged
   trend break. Both were triggered by TP/SL first.
2. **The payoff ratio is the main cause.** Wins earn +2.5% and losses lose
   -5.0%, so each loss is about twice each win. At a 53.3% win rate the mean
   is negative: 0.533 x 2,479 - 0.467 x 4,945 = -989 THB.
3. **Losses are also larger in size.** Average initial volume is 1,237 shares
   for winning lots and 2,213 shares for losing lots. Losing positions stay
   open longer and receive more refill buys.
4. **Slow partial exits add loss drag.** A market sell fills at most the
   volume of one tick, and V3 tries one sell per symbol per day. 29 loss lots
   closed on a later day than their first exit trigger, with -118,340 THB in
   total. Example: PTT opened 2026-09-09, first stop trigger 2026-10-08,
   closed 2026-11-23 for -100,815 THB (46 days).

### V3 in three fresh 20-day tick slices

Each slice starts from 10,000,000 THB with no holdings. Reports:
`research/results/DefensiveCoreV3_slice{1,2,3}.json`.

| Slice | Dates | Days | Stocks | Return | Excess | Max DD | BM DD | Avg Exp | RT | Win Rate | Payoff | Gates |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 2026-09-09 -> 2026-10-06 | 20 | 7 | -2.4163% | +0.5217% | 2.42% | 4.10% | 0.5857 | 37 | 43.2% | -41.82 | **4/5** (payoff) |
| 2 | 2026-10-07 -> 2026-11-06 | 20 | 9 | -0.0374% | +5.1937% | 1.39% | 6.18% | 0.5236 | 45 | 100.0% | +2,001.78 | **5/5** |
| 3 | 2026-11-09 -> 2026-12-14 | 24 | 8 | +0.0213% | +1.4520% | 2.56% | 5.83% | 0.5476 | 37 | 54.1% | -282.42 | **4/5** (payoff) |

The DD gate, round-trip gate, stock-count gate and exposure gate pass in all
three slices. The payoff gate passes in 1 of 3 slices. In slice 2 the win rate
is 100% only because losing lots that are still open at the end of the window
are not counted as closed round-trips.

## Candidate exit fixes (64-day tick test): no V4

Three minimal fixes were tested on the full 64-day tick run. Files:
`research/CandTP50.py`, `research/CandRetry.py`, `research/CandTP50Retry.py`.
Reports: `research/results/Cand*_64d.json`. All round-trip checks are MATCH,
all runs have 0 error log entries, and all keep Max DD <= 4.0% except the
retry-only run (4.84%).

| Strategy | Gates | Return | Excess | Max DD | Avg Exp | RT | Win Rate | Avg Gain | Avg Loss | Payoff |
|---|---|---|---|---|---|---|---|---|---|---|
| DefensiveCoreV3 (baseline) | 4/5 | -1.3354% | +7.3778% | 3.44% | 0.5619 | 152 | 53.29% | 2,479.17 | 4,945.32 | **-988.85** |
| TP 5.0% (symmetric with SL) | 4/5 | -1.5356% | +7.1776% | 3.40% | 0.5628 | 120 | 42.50% | 3,748.08 | 4,706.25 | **-1,113.16** |
| Same-day exit retry | 4/5 | -4.1710% | +4.5423% | 4.84% | 0.5516 | 332 | 56.93% | 1,404.74 | 4,586.49 | **-1,175.82** |
| TP 5.0% + exit retry | 4/5 | -2.4578% | +6.2554% | 4.06% | 0.5792 | 226 | 46.02% | 2,383.65 | 3,907.08 | **-1,012.23** |

Each fix fails the same gate: `expected_payoff_gt_0`.

1. **TP 5.0%** makes the average win larger (+3,748 vs +2,479), but the win
   rate falls from 53.3% to 42.5%. The mean stays negative, and return falls.
2. **Exit retry** raises the win rate to 56.9%, but partial sells create many
   more small lots (332 round-trips vs 152). Average gain falls to +1,405,
   turnover rises, and return drops to -4.17%. This agrees with the older
   16-day V2 test that rejected repeated same-day sells.
3. **Combining both** is the closest on payoff (-1,012) but still negative,
   with higher drawdown and more churn than V3.

Because no fix passes 5/5 on the 64-day tick run, the slice tests and the
fresh-process-per-day check were not run for the candidates. **Decision: keep
DefensiveCoreV3. No `research/DefensiveCoreV4.py` was created.**

## Rejected final candidate: CandNoAvgDown (2026-12-15)

Rule change tested: same as V3, but skip refill buys when held > 0 and
price < average cost. Test file was deleted after the IS test.

Recheck of V3 on the 44-day IS ticks matches the stored report: 120 closed
lots, payoff -1,051.66, Avg Exposure 0.5707. In that 44-day log, losing lots
averaged 1,920 shares vs 1,465 shares for winning lots. Also, 145 of 196
refill buys occurred while price was below average cost. The claim direction
holds on the 44-day log. The earlier 64-day diagnostic reported 2,213 vs
1,237 shares; that log is no longer on disk after cleanup.

| Candidate (44-day IS) | Gates | Return | Excess | Max DD | Avg Exp | RT | Win | Payoff |
|---|---|---|---|---|---|---|---|---|
| DefensiveCoreV3 | 4/5 | -1.6508% | +4.2353% | 3.44% | 0.5707 | 120 | 42.50% | -1,051.66 |
| CandNoAvgDown | 2/5 (payoff, exposure) | -0.4278% | +5.4583% | 1.61% | **0.3435** | 28 | 46.43% | **+677.73** |

IS payoff improves and drawdown falls, but Avg Exposure drops to 0.3435.
That is below the 54% safety floor and below the 0.50 exposure gate. Many
positions stay open (68 open lots vs 28 closed lots) because the strategy
stops adding to them. Per the rule, the full 11-step suite was not run.
**Decision: delete the candidate. Freeze DefensiveCoreV3 for submission.**

## Updated daily baseline (652 days, 2024-04-01 -> 2026-12-14)

Both tools were re-run on 2026-12-15 on the refreshed daily history.
Outputs: `research/results/screen_daily_2026-12-14.md` and
`research/results/stress_20d_2026-12-14.md`.

### Daily screen (652 days)

| Design | Total Return | Benchmark | Excess | Max DD | Calmar | Avg Exposure | Turnover |
|---|---|---|---|---|---|---|---|
| E_invvol_binary (V2) | +9.47% | +17.09% | -7.62% | 12.27% | +0.29 | 0.601 | 8.99x |
| E_hyst12 (V3-type hysteresis) | +17.53% | +17.09% | +0.44% | 10.20% | +0.63 | 0.601 | 3.87x |
| E_hyst12_s7 (V3 slots) | +12.40% | +17.09% | -4.68% | 12.81% | +0.36 | 0.603 | 4.56x |

The daily screen still supports inverse-vol sizing and rank-buffer
hysteresis. E_hyst12 now beats V2 on total return, excess, max DD, Calmar and
turnover. Regime excess for E_hyst12: Bull -42.28%, Sideways +10.25%,
Bear +16.96% (V2: -49.67%, +8.85%, +17.49%). The Bear cost remains small.

### Rolling 20-day gate stress test (127 windows)

| Design | 5/5 pass | Payoff > 0 | Median Calmar | Full 652d Payoff | Full 652d Total |
|---|---|---|---|---|---|
| V2 | 52.8% | 62.2% | -0.039 | +2,015.68 | +7.37% |
| V2_s7 (V3 slots, no buffer) | 55.9% | 59.8% | -0.113 | +1,728.76 | +7.19% |
| V2_s7_hyst (V3 rules) | 57.5% | 63.0% | +0.015 | +3,619.48 | +14.66% |
| V2_tp20 | 60.6% | 66.1% | +0.066 | +2,069.90 | +8.50% |
| V2_tp40 | 40.9% | 54.3% | +0.050 | +3,792.44 | +11.78% |
| V2_s7_hyst_tp40 | 40.9% | 55.1% | +0.070 | +5,122.78 | +16.91% |

The daily model still gives V3 rules a positive 652-day payoff (+3,619 THB)
and a 57.5% 5/5 window pass rate. The negative 64-day tick payoff is therefore
a short-window tick-execution result, not a failure of the daily rules. Higher
TP lifts payoff in the daily model but lowers the 20-day round-trip pass rate.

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

## Rolling 20-day gate stress test: DefensiveCoreV2 holds

`tools/stress_20d.py` slides a 20-trading-day window (the length of the real
competition) over the same 628 days: 122 windows, step 5 days, 31 of them with
no overlap. Full output: `research/results/stress_20d.md`.

**Model limits (read first).** This is a daily-bar test. Take profit and stop
loss fire on the daily close, not on the first tick that touches the level. The
tick simulator fills intraday, so the number of round-trips, the win rate and
the payoff here are approximations. Use the table to compare designs and to
measure gate risk, not as a tick backtest.

### Gate pass rate, DefensiveCoreV2

| Gate | Overlapping windows (122) | Independent windows (31) |
|---|---|---|
| Stocks traded >= 5 | 100.0% | 100.0% |
| Portfolio Max DD < 1.5x benchmark DD | 96.7% | 96.8% |
| Round-Trips >= 5 | 89.3% | 93.5% |
| Average exposure >= 50% | 100.0% | 100.0% |
| Expected Payoff > 0 | 61.5% | 61.3% |
| **All 5 gates** | **51.6%** | **54.8%** |

Median overlapping window: Calmar -0.05, win rate 70.7%, total return -0.07%,
9 round-trips, exposure 0.595. Median non-overlapping window: Calmar +0.16,
win rate 75.0%, total return +0.20%.

### Which gate fails and why

- **Expected Payoff > 0 is the one real risk.** It is the only blocker in 34.4%
  of windows. The cause is the payoff ratio, not the win rate: a +2.5% win
  against a -5.0% stop needs more than 2 wins per loss to break even. A 20-day
  window holds about 9 round-trips, so one or two stops can turn the average
  negative. Win rate stays near 63-70%, yet the mean still lands below zero in
  about 4 of 10 windows.
- **Round-Trips >= 5 is a mild risk** (10.7% of windows). Quiet weeks produce
  fewer than 5 closed lots. More slots fix it.
- **Stocks >= 5 and exposure >= 50% are safe** (100%). Exposure only looked
  risky until the model refilled to target every day, as the real strategy does.
- **The DD gate is safe** (96.7%). Benchmark DD is often small, so the limit is
  tight, but a 0.55-0.65 book stays under it.
- **By regime:** Bull 64.8%, Sideways 52.9%, Bear 5.9% pass. Bear windows fail
  almost only on payoff: a defensive book still loses money on most 20-day
  slices of a falling market, so its closed lots average negative.

### Hardening tweaks tested

| Variant | 5/5 pass (122) | 5/5 pass (31 indep.) | 628-day Calmar | 628-day Bear DD | Verdict |
|---|---|---|---|---|---|
| DefensiveCoreV2 | 51.6% | 54.8% | +0.55 | 9.34% | baseline |
| 7 slots | 54.9% | 51.6% | +0.55 | 9.03% | no gain |
| 8 slots | 55.7% | 51.6% | +0.42 | 9.97% | worse Calmar |
| Rank buffer (rotate past #12) | 50.0% | 51.6% | +1.85 | 7.87% | RT gate drops |
| 7 slots + rank buffer | 56.6% | 58.1% | +1.21 | 8.62% | 1 window, noise |
| TP 1.5% | 59.0% | 54.8% | +0.24 | 9.32% | worse Calmar |
| TP 1.5% + rank buffer | 62.3% | 58.1% | +0.77 | 8.02% | 1 window, noise |
| TP 2.0% | 59.0% | 54.8% | +0.66 | 9.08% | noise, 628-day return falls to +8.14% |
| Stop -3.5% | 45.1% | 45.2% | +0.05 | 10.02% | worse |
| Stop -6.0% | 51.6% | 54.8% | +0.52 | 9.69% | no gain |
| TP 4.0% | 39.3% | 38.7% | +0.90 | 9.34% | fewer round-trips |

Full 628-day return with this engine: V2 +7.05%, benchmark +18.06%, max DD
12.84%, payoff 2209 THB, win rate 62.9%.

### Findings

1. **No variant clearly improves the 20-day gate pass rate.** The best is 1
   window out of 31 (58.1% vs 54.8%). With 31 windows the standard error is
   about 9 points, so this is noise, not an upgrade.
2. **The failure mode is structural, not a parameter.** Expected Payoff > 0
   fails because of the +2.5% / -5.0% payoff ratio in a 20-day slice. Every
   attempt to fix it by moving TP or SL either left the gate rate flat or hurt
   the 628-day result. A smaller stop triggers more often, so the win rate drops
   and the mean gets worse.
3. **Rank-buffer hysteresis is the only idea with a real edge, but not in
   gates.** It lifts 628-day Calmar from 0.55 to 1.85, drops max DD to 9.55%
   and lifts payoff to 5813 THB, with turnover near 4x. But it lowers the
   Round-Trips >= 5 pass rate to 82.0%. The daily screener also shows a Bear
   cost: bear return -7.76% vs -6.09% for V2, bear excess +16.20% vs +17.87%.
   So it is not a free win, and it fails the screener's "no worse in every
   regime" rule on Bear.
4. **Risk Control is still the realistic award.** Median 20-day Calmar is
   positive for V2 (+0.16) and the DD gate almost never fails.

### Decision

**DefensiveCoreV2 is already our safest version. Freeze it. No V3 was created.**
(This decision is for the 20-day gate test only. The later tick test below
promoted a V3: 7 slots plus the rank buffer.)
The 20-day gate risk is dominated by Expected Payoff > 0, which no minimal
parameter change fixes without a cost on the 628-day run.

If a V3 is wanted later, the only candidate worth one more test is the rank
buffer with 7 slots, checked on the tick backtest and on 10+ years of data to
see if its Calmar gain and its Bear cost are real.

## Tick test (16 days): DefensiveCoreV3 wins, partial sells lose

Final file: `research/DefensiveCoreV3.py`, class `DefensiveCoreV3`. The first copy
was `research/DefensiveCoreV3_test.py` (class `DefensiveCoreV3_test`). That test
file is deleted. The two names give the same results.

Date range 2026-09-09 -> 2026-09-30 (all 16 tick days), `tools/backtest.py --days all`.
Report: `research/results/DefensiveCoreV3.json`.

| Metric | V2 (6 slots) | V3 (7 slots + rank buffer #12) |
|---|---|---|
| Common Criteria | 5/5 PASS | 5/5 PASS |
| Total Return | -2.4658% | **-2.0794%** |
| Excess vs SET50 | +1.6337% | **+2.0201%** |
| Max DD | 2.55% | **2.08%** |
| Calmar | -0.9685 | -1.0000 |
| Win rate | 69.23% | **84.21%** |
| Round-Trips | 26 | 19 |
| Expected Payoff | 1150.79 | **1995.08** |
| Avg exposure | 0.6111 | 0.5864 |
| Buys / Sells | 130 / 14 | 124 / 6 |

Cause of the gain: fewer rotation exits (14 sells -> 6). The basket stops
flipping between near-tied names such as ADVANC and BDMS.

### The decisive check: one fresh process per day

`_plan_cache` is a class attribute. In the local runner the process lives
for all days, so the basket refreshes about weekly. If the live runner starts
a fresh process each day, the basket refreshes daily. V2 loses its edge there:

| Process model | V2 | V3 |
|---|---|---|
| One process, all days | TR -2.4658%, payoff 1150.79, 26 RT | TR -2.0794%, payoff 1995.08, 19 RT |
| Fresh process per day | TR -2.4638%, payoff **-212.36**, gates **FAIL** | TR -2.1384%, payoff 1995.08, gates **PASS** |

V3 keeps the same payoff in both models, because the hysteresis decides the
basket from the real holdings and not from the cache key. So V3 removes the
plan-cadence risk that V2 carries.

### Rejected: repeated IOC sells on the same day

`research/V2PartialSell_test.py` let a sell repeat every 10 minutes while
shares remained, keeping only the same-day re-buy block. It hurts:

| | V2 | Repeat sells |
|---|---|---|
| Total Return | -2.4658% | -2.4353% |
| Sells | 14 | 51 |
| Round-Trips | 26 | 50 |
| Expected Payoff | 1150.79 | **-460.89** |
| Common Criteria | 5/5 PASS | **FAIL** (payoff) |

The fast repeat sells close losing lots at the worst price of the day. The
remainder that V2 carries into the next day is the better outcome. File
deleted.

### Caveat

16 tick days are one path. On the 628-day daily screen the same idea raised
Calmar (0.55 -> 1.21) but cost Bear return (-7.76% vs -6.09%). Treat V3 as the
stronger candidate on the tick sample and on process-model safety, not as a
proven edge in every regime.

## How to run

```bash
# 64-day tick runs (new data, all 64 days)
python tools/backtest.py --file research/DefensiveCore.py --days all --team def_core --json-out research/results/DefensiveCore_64d.json
python tools/backtest.py --file research/DefensiveCoreV2.py --days all --team def_core_v2 --json-out research/results/DefensiveCoreV2_64d.json
python tools/backtest.py --file research/DefensiveCoreV3.py --days all --team def_core_v3 --json-out research/results/DefensiveCoreV3_64d.json
python tools/backtest.py --file research/BaselineLowVolSwing.py --days all --team baseline_lvswing --json-out research/results/BaselineLowVolSwing_64d.json
```
```bash
# Exit diagnostic on the 64-day V3 run
PYTHONPATH=. python research/diag_v3_exits.py

# Updated daily baseline (data to 2026-12-14)
python tools/screen_daily.py --out research/results/screen_daily_2026-12-14.md
python tools/stress_20d.py --out research/results/stress_20d_2026-12-14.md

# Older 628-day outputs
python tools/screen_daily.py --out research/results/screen_daily.md
python tools/stress_20d.py --out research/results/stress_20d.md
python tools/validate_submission.py --file research/DefensiveCoreV2.py --dry-run
python tools/backtest.py --file research/DefensiveCoreV2.py --days all --team def_core_v2 --json-out research/results/DefensiveCoreV2.json

# Candidate for promotion
python tools/validate_submission.py --file research/DefensiveCoreV3.py --team def_core_v3 --dry-run
python tools/backtest.py --file research/DefensiveCoreV3.py --days all --team def_core_v3 --json-out research/results/DefensiveCoreV3.json
```
