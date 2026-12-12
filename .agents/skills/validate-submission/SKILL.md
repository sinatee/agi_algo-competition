---
name: validate-submission
description: >-
  Use this skill before committing or pushing to main, or when promoting a candidate
  strategy into strategy/, to verify all KGI CI rules and sandbox constraints.
---

# Validate Submission for KGI CI

Use [tools/validate_submission.py](../../../tools/validate_submission.py) to mirror all KGI CI checks locally before pushing.

## Steps

1. **Check `strategy/` directory cleanliness:**
   - Ensure `strategy/` contains **only 1** team `.py` file alongside the 4 template files (`Strategies_template.py`, `Example_strategy.py`, `Example_historical_strategy.py`, `__init__.py`).
   - Confirm `strategy/Strategies_template.py` is unmodified.
   - Any companion assets in `strategy/` must be `.json`, `.skops`, `.txt`, `.ubj`, or `.cbm` and `<= 20 MB`. Never place `.pkl`, `.pickle`, `.joblib`, `.h5`, `.pt`, or `.pth` files there.

2. **Run static validation:**
   ```bash
   python3 tools/validate_submission.py --team <registered_team_name>
   ```
   To check a candidate file inside `research/` before promoting it:
   ```bash
   python3 tools/validate_submission.py --file research/<CandidateName>.py --team <registered_team_name>
   ```

3. **Run synthetic dry-run (when dependencies are installed):**
   ```bash
   python3 tools/validate_submission.py --team <registered_team_name> --dry-run
   ```
   This mirrors CI's synthetic 1000-bar random history test so `NaN`, short-history, or index bugs are caught before pushing.

4. **Pre-push checklist:**
   - Verify `git status` shows no stray `.py` files in `strategy/`.
   - Remember daily cutoff: commits must reach GitHub `main` with passing Checks **before 09:30** on the trading day.
