# KGI Algo Trading Competition 2026 — Workspace Rules

All rules and scoring formulas are defined in `about-competition.md` and `docs/competitor_guide.md`.

## 1. Directory Discipline (Strict CI Constraint)
- `strategy/` is inspected by CI and **must stay clean**:
  - Keep **exactly 1** team strategy `.py` file in `strategy/` alongside the 4 template files (`Strategies_template.py`, `Example_strategy.py`, `Example_historical_strategy.py`, `__init__.py`).
  - Do **not** edit `strategy/Strategies_template.py`.
  - Do **not** leave backup/draft `.py` files inside `strategy/`.
  - Allowed companion files in `strategy/` (each `<= 20 MB`): `.json`, `.skops`, `.txt`, `.ubj`, `.cbm`.
  - **Forbidden** in `strategy/`: `.pkl`, `.pickle`, `.joblib`, `.h5`, `.pt`, `.pth`.
- Put all experiments, candidate strategies, training scripts, notebooks, and scratch work inside `research/`.
- Put evaluation and validation tooling inside `tools/`.

## 2. Strategy Implementation Rules (Static Analysis Enforced)
- File `strategy/<ClassName>.py` must define **exactly one** main class named `<ClassName>`, inheriting directly from `Strategy_template`.
- Call `super().__init__(owner, strategy_name, handler, timeframe)` where `owner` matches the registered team name (case-sensitive).
- Implement `on_data(self, bar)`.
- Strategy file must be **100% self-contained**: never import modules from `research/`, `tools/`, or any other local file.
- **Forbidden imports:** `os`, `sys`, `subprocess`, `socket`, `shutil`, `requests`, `urllib`, `http`, `ftplib`, `importlib`, `ctypes`, `multiprocessing`, `threading`, `pathlib`.
- **Forbidden built-ins/calls:** `eval`, `exec`, `compile`, `__import__`, `open`.
- Load companion files **only** via `self.handler.load_json(filename)`, `self.handler.load_model(filename)` (`.skops`), or `self.handler.get_companion_path(filename)`.
- Only import packages present in `requirements.txt` and `requirements-optional.txt`.

## 3. Simulator & Performance Rules
- **Precompute in `__init__`:** `get_historical_data()` only returns data strictly before the current trading day (anti-lookahead, capped at 1000 bars). Compute heavy indicators and ML inference once in `__init__`; keep `on_data(self, bar)` an O(1) lookup (called ~190,000 times/day; VPS timeout is 15 min/day).
- **NaN & length safety:** Always check `len(history)` before indicator calls and guard against `np.isnan()` / `math.isnan()` (especially during CI dry-run with synthetic history).
- **Order execution (IOC + 1-tick slippage):**
  - All orders are Immediate-or-Cancel; `create_order_to_limit` at `bar["Close"]` will not fill (`Buy` fills at `LastPrice + 1 tick`, `Sell` at `LastPrice - 1 tick`).
  - Limit prices must be exact multiples of SET tick size (note tick-size schedule changes on `2026-11-16` in `tradeSim/tick_size.json`).
  - Auction ticks (`OPEN1_E`, `OPEN2_E`, `ATC`) never fill.
  - Trade in multiples of `100` shares, long-only, cash-balance only.

## 4. Mandatory Qualification Gates (Common Criteria)
Every candidate strategy must pass all gates on out-of-sample / tick backtests:
1. Distinct stocks traded `>= 5`
2. `Portfolio Max DD < 1.5 * Benchmark Max DD`
3. `Total Round-Trips >= 5` (per-symbol FIFO, fully closed lots)
4. `Average Portfolio Exposure >= 50%` (`>= 0.50`)
5. `Expected Payoff > 0`

## 5. Verification Workflow
Before considering any strategy change done:
1. Run `python3 tools/validate_submission.py` to check static CI rules (add `--dry-run` when dependencies are installed).
2. Run `python3 tools/backtest.py --strategy <ClassName> --team <TeamName> --days all --json-out research/results/<ClassName>.json` to verify gates, metrics, round-trip `MATCH`, and zero unexpected errors.
3. Add or update the row for `<ClassName>` in `research/RESULTS.md` from that JSON.

`result/` is git-ignored, so `research/results/*.json` is the tracked record of every run. Always save `--json-out` there and keep `research/RESULTS.md` current.
