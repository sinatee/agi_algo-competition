# Experiment Results

All runs cover the full tick window `2026-09-09 -> 2026-09-30` (16 trading days).
Raw reports live in `research/results/<Name>.json`, written by
`python tools/backtest.py --file research/<Name>.py --days all --team <team> --json-out research/results/<Name>.json`.

`result/` is git-ignored. The JSON files here are the tracked record.

## Comparison

| Strategy | Gates Passed | Alpha Eligible | Total Return | Excess Return | Max DD | Calmar Ratio | Avg Exposure | Stocks | Round-Trips | Expected Payoff | max_day_seconds | Conclusion / Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| DefensiveCore | 5 / 5 | false | -2.5324% | +1.5671% | 2.54% | -0.9976 | 0.6160 | 7 | 24 | 1404.77 | 19.18 | Best candidate. Beats the benchmark by 1.57% with DD 2.54% vs 4.10%. 0 error log entries. Win rate 70.8%. Still negative return and Calmar, so it is a loss-limiter, not a winner. Fixes: no same-day re-entry after an exit, `_last_buy` cleared each new day. |
| BaselineLowVolSwing | 4 / 5 | false | -4.4151% | -0.3156% | 4.42% | -1.0000 | 0.7332 | 13 | 29 | -3320.15 | 32.89 | Rejected: fails `expected_payoff_gt_0`. Win rate 27.6%. Loses to the benchmark. 2 error log entries: TISCO buy orders skipped on the daily volume cap. Higher exposure (0.73) than DefensiveCore, so more downside. |

Benchmark over the window: SET50 -4.0995%, Max DD 4.10%. Max DD limit is 1.5x benchmark = 6.1492%.

## Read the table like this

- `Gates Passed` counts the 5 Common Criteria in `AGENTS.md`. A strategy must pass 5 / 5 to qualify.
- `Alpha Eligible` comes from the simulator, not from us. Both are `false` because total return is negative.
- `max_day_seconds` is the slowest simulated day. The VPS limit is 900 s (15 min), so both are far inside it.
- `Average Exposure` must be `>= 0.50`. DefensiveCore sits at 0.616 with room to spare.
