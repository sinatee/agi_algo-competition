---
name: backtest-and-evaluate
description: >-
  Use this skill when running a backtest, evaluating a trading strategy candidate,
  checking KGI Common Criteria qualification gates, or debugging fills and round-trips.
---

# Backtest and Evaluate Strategy

Run headless multi-day simulations using [tools/backtest.py](../../../tools/backtest.py) instead of editing [TradingSimulation.ipynb](../../../TradingSimulation.ipynb).

> See [research/market_notes.md](../../../research/market_notes.md) for observed SET50 regime context, round-trip fee/tick-slippage math, and exposure trade-offs.

## Steps

1. **Prototype safely outside `strategy/`:**
   Keep candidate strategies in `research/<CandidateName>.py` (with `class <CandidateName>(Strategy_template)`).

2. **Run the headless multi-day backtest:**
   ```bash
   python3 tools/backtest.py --file research/<CandidateName>.py --team <team_name> --days all
   ```
   Or for a submitted strategy in `strategy/`:
   ```bash
   python3 tools/backtest.py --strategy <ClassName> --team <team_name> --days all
   ```
   Optional flags: `--start YYYY-MM-DD --end YYYY-MM-DD`, `--json-out research/outputs/<name>.json`, `--resume`.

3. **Check Qualification Gates & Metrics:**
   Verify all 5 gates pass:
   - `distinct_stocks_ge_5`: `>= 5` distinct symbols traded
   - `max_dd_lt_1_5x_benchmark`: `Portfolio Max DD < 1.5 * Benchmark Max DD` (strict `<`)
   - `round_trips_ge_5`: `>= 5` closed FIFO round-trips
   - `avg_exposure_ge_0_50`: `>= 0.50`
   - `expected_payoff_gt_0`: `> 0`
   For **Best Alpha**, also require `Portfolio Total Return >= 0` and `Excess Return >= 0`.

4. **Inspect Logs & Round-Trips if Anything Looks Off:**
   - `result/<team_name>/<team_name>_error_log.txt`: rejected limit prices (tick size), auction ticks (`OPEN1_E`/`OPEN2_E`/`ATC`), insufficient cash/volume.
   - `result/<team_name>/<team_name>_transaction_log.csv`: actual IOC fill prices (with 1-tick slippage) and volumes.
   - `result/<team_name>/round_trips/<team_name>_rt_lot_summary.csv`: FIFO lot P&L and holding duration; verify `Round-Trip Check: MATCH`.
   - Ensure max single-day runtime stays well under the 15-minute VPS timeout (ideally a few seconds).
