# 11-Step KGI SET50 Validation Checklist

This is the reusable validation workflow for KGI 2026 cash-stock strategies.
The runner is `tools/validate_checklist.py`. It uses the real repo data
(`marketInfo/ticks`, `marketInfo/daily_history`) and the repo cost model.

## Quick start

```bash
# Fast checks only (reads cached tick JSON reports, marks missing ones NOT RUN)
python tools/validate_checklist.py \
  --strategy research/DefensiveCoreV3.py --team def_core_v3

# Run a candidate side-by-side with V3
python tools/validate_checklist.py \
  --strategy research/CandX.py --team cand_x \
  --baseline research/DefensiveCoreV3.py

# Also run missing tick backtests (slow; run background jobs in parallel for speed)
python tools/validate_checklist.py --strategy research/DefensiveCoreV3.py \
  --team def_core_v3 --run-missing
```

Tick reports are cached as JSON in `research/results/`:

| Report | Expected file | Purpose |
|---|---|---|
| 64-day full | `<Name>_64d.json` | Real ticks, all 64 days |
| 44-day IS | `<Name>_is44.json` | Diagnosis and candidate selection ONLY |
| 20-day OOS | `<Name>_oos20.json` | Held-out final check (includes 2026-11-16 tick-size change) |
| Fresh process per day | `<Name>_fresh64.json` | One new process per trading day |
| Sensitivity | `<Name>_sens_<PARAM>_<minus|plus>.json` | +/-20% one-key-parameter runs on 64-day ticks |

Result folders follow `result_val_is/<team>/`,
`result_val_oos/<team>/`, `result_val_fresh/<team>/`,
`result_val_sens/<name>_<tag>/<team>/`, and `result/<team>/` for the full run.
Publishable full reports stay in `research/results/`.

## The 11 steps

1. **Trading costs.**
   - Tick model: `CommissionService.comm = 0.157%` plus 7% VAT =
     0.16799% per side, and one SET tick of slippage against the order on
     every market fill. Round-trip commission alone is 0.33598%, plus ticks.
   - Daily model: 0.35% per full round trip (`ROUND_TRIP_COST`).
   - Swap: not applicable. This is long-only cash SET50 stock trading; there
     is no margin borrow or short swap.
   - Pass condition: the runner verifies the cost constants and the one-tick
     fill function directly from `CommissionService`.

2. **In-sample (70-80%).**
   - First 44 of 64 tick days (`2026-09-09 -> 2026-11-12`, 68.75%) for
     diagnosis and candidate selection ONLY.
   - No candidate may be chosen from the last 20 days.

3. **Out-of-sample (20-30%).**
   - Last 20 tick days (`2026-11-13 -> 2026-12-14`, 31.25%).
   - Strictly held out until the final check. It includes the SET tick-size
     table change on 2026-11-16.
   - OOS is a single 20-day path. One window cannot prove statistical
     significance; treat it as a veto check, not an edge estimate.

4. **Parameter sensitivity.**
   - Perturb the changed/key exit parameters by -20% and +20% on the full
     64-day tick run. Default parameters: `TAKE_PROFIT`, `STOP_LOSS`; plus any
     parameter that differs from V3 for the candidate.
   - Reject if any perturbed run breaks any of the 5 gates or flips
     Expected Payoff to non-positive.
   - Caveat: +/-20% on one 64-day path is a fragility screen, not a
     significance test. Small ticks samples have wide confidence intervals.

5. **Sample size.**
   - Daily history: annualized closed round-trip count. Target >= 100 per year
     is a practical heuristic, not a statistical law.
   - Tick windows: round-trips >= 5 in each 20-day window.
   - The runner reports both. A high RT count from many tiny lots does not by
     itself prove independent trades: lots from the same symbol/exit date are
     correlated.

6. **Market regime.**
   - Bull / Sideways / Bear breakdown on updated daily history
     (`2024-04-01 -> 2026-12-14`, 652 trading days).
   - Regime definition: SET50 60-day return > +5% = Bull, < -5% = Bear, else
     Sideways. The sample has only a few regime episodes, not independent
     regime draws.

7. **Yearly performance.**
   - Separate total return, max DD and Calmar for 2024, 2025 and 2026 on daily
     history.
   - 2024 starts in April (partial year), 2026 ends on 2026-12-14 (partial
     year). Only 2025 is a full calendar year. Yearly numbers on this repo
     have 2-3 years of history and are descriptive, not statistically strong.

8. **Real ticks + live VPS simulation.**
   - Full 64-day `tools/backtest.py` run: must pass 5/5 gates, 0 error-log
     entries and round-trip check MATCH.
   - Fresh-process-per-day run: restart the strategy process for every trading
     day, resuming the portfolio. This catches `_plan_cache` class-attribute
     dependence. Must also pass 5/5 gates, 0 errors, round-trip MATCH.
   - VPS limit: max day run time must stay well below 15 minutes; the runner
     reports the daily max day time.

9. **Cost stress test.**
   - Re-run the daily engine at 1.5x (0.55%) and 2.0x (0.70%) round-trip cost.
   - All ticks already pay 0.16799% per side plus one tick; this stress only
     approximates higher commission/spread on the daily model.
   - Report total return, excess, DD, Calmar, payoff and win rate at both
     levels.

10. **Monte Carlo.**
    - 1,000 bootstrap resamples (with replacement) of closed round-trip P&Ls
      from the 20-day OOS sample.
    - Report `P(Expected Payoff > 0)` and 95th-percentile worst drawdown of
      the resampled equity path starting from THB 10,000,000.
    - Caveat: bootstrap assumes trades are independent and identically
      distributed. Real trades share market regimes, symbols and overlapping
      fills, so this overstates independence. A high probability from 30-50
      correlated lots is not proof of live edge.

11. **Walk-forward.**
    - Rolling 20-day gate pass rates from `tools/stress_20d.py` on the full
      daily history (127 overlapping windows, step 5 days; 32 non-overlapping
      windows, step 20 days).
    - Report both overlapping and independent pass rates. Overlapping windows
      reuse days, so treat the overlapping percentage as smooth diagnostic
      only.

## Gate and verdict rules

Common criteria (all must pass):
1. Distinct stocks traded >= 5
2. Portfolio Max DD < 1.5 x Benchmark Max DD
3. Total Round-Trips >= 5
4. Average Portfolio Exposure >= 0.50
5. Expected Payoff > 0

A candidate can replace V3 only if ALL key checks pass:
- 20-day OOS real-tick run passes 5/5.
- Full 64-day real-tick run passes 5/5.
- Fresh-process-per-day 64-day run passes 5/5.
- All +/-20% sensitivity runs pass 5/5 and keep Expected Payoff > 0.
- 0 error-log entries and round-trip check MATCH in tick runs.
- No damage to the updated daily baseline (screen, cost stress, walk-forward).

## Known dataset limits (do not over-read these numbers)

- 64 tick days is one short path (44 IS + 20 OOS).
- 20-day OOS has about 30-50 closed lots, but many come from the same exit
  events and the same market move; effective sample size is much smaller.
- The daily screen has no intraday stops, no tick-volume partial-fill cap and
  no slippage, so it cannot validate exit mechanics. It only ranks designs.
- 2024 and 2026 are partial years; yearly return/DD/Calmar is descriptive.
- 127 rolling 20-day windows overlap heavily; only 32 are independent, and
  even those reuse the same 2024-2026 market history.
- Parameter sensitivity with two levels (+/-20%) on one 64-day path is a
  robustness screen, not a statistical test.
- Monte Carlo from one 20-day sample ignores regime and serial correlation.
