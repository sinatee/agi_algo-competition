#!/usr/bin/env python3
"""Local CI-mirror validator for KGI Algo Trading Competition 2026 strategies.

Static checks use Python's standard library only so they run even before
competition dependencies are installed. Pass --dry-run (with pandas/tradeSim
installed) to also run a synthetic-history + sample-tick execution check.
"""

from __future__ import annotations

import argparse
import ast
import importlib.util
import math
import os
import random
import sys
from datetime import date, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
STRATEGY_DIR = REPO_ROOT / "strategy"

TEMPLATE_PY_FILES = {
    "Strategies_template.py",
    "Example_strategy.py",
    "Example_historical_strategy.py",
    "__init__.py",
}

FORBIDDEN_IMPORTS = {
    "os",
    "sys",
    "subprocess",
    "socket",
    "shutil",
    "requests",
    "urllib",
    "http",
    "ftplib",
    "importlib",
    "ctypes",
    "multiprocessing",
    "threading",
    "pathlib",
}

FORBIDDEN_CALLS = {"eval", "exec", "compile", "__import__", "open"}

ALLOWED_COMPANION_EXTS = {".json", ".skops", ".txt", ".ubj", ".cbm"}
FORBIDDEN_COMPANION_EXTS = {".pkl", ".pickle", ".joblib", ".h5", ".pt", ".pth"}
MAX_COMPANION_BYTES = 20 * 1024 * 1024  # 20 MB


def check_strategy_directory(strategy_dir: Path) -> tuple[list[str], list[str], Path | None]:
    """Validate strategy/ folder layout against CI rules."""
    errors: list[str] = []
    warnings: list[str] = []

    if not strategy_dir.is_dir():
        return [f"Missing directory: {strategy_dir}"], warnings, None

    py_files = sorted(p for p in strategy_dir.glob("*.py") if p.name not in TEMPLATE_PY_FILES)
    if len(py_files) == 0:
        errors.append(
            "Expected exactly 1 team strategy .py file in strategy/, found 0 "
            "(only template files exist)."
        )
        target_py = None
    elif len(py_files) > 1:
        names = ", ".join(p.name for p in py_files)
        errors.append(f"Expected exactly 1 team strategy .py file in strategy/, found {len(py_files)}: {names}")
        target_py = py_files[0]
    else:
        target_py = py_files[0]

    for item in sorted(strategy_dir.iterdir()):
        if item.name in TEMPLATE_PY_FILES or (target_py and item == target_py):
            continue
        if item.name == "__pycache__":
            continue
        if item.is_dir():
            errors.append(f"Unexpected subdirectory in strategy/: {item.name}/ (strategy must be a single file)")
            continue
        ext = item.suffix.lower()
        if ext in FORBIDDEN_COMPANION_EXTS:
            errors.append(f"Forbidden model/binary file in strategy/: {item.name}")
        elif ext in ALLOWED_COMPANION_EXTS:
            size = item.stat().st_size
            if size > MAX_COMPANION_BYTES:
                errors.append(
                    f"Companion file {item.name} is {size / (1024 * 1024):.2f} MB (limit: 20.00 MB)"
                )
        elif ext == ".py":
            continue
        else:
            warnings.append(
                f"Non-companion file in strategy/: {item.name} (ignored by runner; open() is forbidden)"
            )

    return errors, warnings, target_py


def _extract_super_owner(class_node: ast.ClassDef) -> str | None:
    """Return literal `owner` passed to super().__init__(owner, ...) if statically known."""
    for stmt in class_node.body:
        if isinstance(stmt, ast.FunctionDef) and stmt.name == "__init__":
            for node in ast.walk(stmt):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                if (
                    isinstance(func, ast.Attribute)
                    and func.attr == "__init__"
                    and isinstance(func.value, ast.Call)
                    and isinstance(func.value.func, ast.Name)
                    and func.value.func.id == "super"
                ):
                    if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                        return node.args[0].value
                    for kw in node.keywords:
                        if kw.arg == "owner" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                            return kw.value.value
    return None


def check_strategy_ast(file_path: Path, expected_team: str | None = None) -> tuple[list[str], list[str], str | None]:
    """Run static AST checks mirroring CI validation."""
    errors: list[str] = []
    warnings: list[str] = []

    try:
        source = file_path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(file_path))
    except SyntaxError as exc:
        return [f"SyntaxError in {file_path.name}:{exc.lineno}: {exc.msg}"], warnings, None

    # Forbidden imports & non-self-contained local imports
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                if root_mod in FORBIDDEN_IMPORTS:
                    errors.append(f"Line {node.lineno}: Forbidden import '{alias.name}'")
                elif root_mod in {"research", "tools"}:
                    errors.append(f"Line {node.lineno}: Local workspace import '{alias.name}' will fail on runner")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            root_mod = mod.split(".")[0]
            if root_mod in FORBIDDEN_IMPORTS:
                errors.append(f"Line {node.lineno}: Forbidden import from '{mod}'")
            elif root_mod in {"research", "tools"}:
                errors.append(f"Line {node.lineno}: Local workspace import from '{mod}' will fail on runner")
            elif root_mod == "strategy" and mod != "strategy.Strategies_template":
                errors.append(f"Line {node.lineno}: Only 'strategy.Strategies_template' may be imported from strategy/")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                errors.append(f"Line {node.lineno}: Forbidden call '{node.func.id}()'")
            elif isinstance(node.func, ast.Attribute) and node.func.attr in FORBIDDEN_CALLS:
                if isinstance(node.func.value, ast.Name) and node.func.value.id in {"builtins", "__builtins__"}:
                    errors.append(f"Line {node.lineno}: Forbidden call '{node.func.value.id}.{node.func.attr}()'")

    # Top-level class rules
    top_classes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
    class_name: str | None = None
    if len(top_classes) != 1:
        errors.append(f"Expected exactly 1 top-level class in {file_path.name}, found {len(top_classes)}")
    else:
        cls = top_classes[0]
        class_name = cls.name
        if cls.name != file_path.stem:
            errors.append(f"Class name '{cls.name}' must match filename stem '{file_path.stem}'")

        bases = [
            b.id if isinstance(b, ast.Name) else (b.attr if isinstance(b, ast.Attribute) else "")
            for b in cls.bases
        ]
        if "Strategy_template" not in bases:
            errors.append(f"Class '{cls.name}' must inherit directly from 'Strategy_template'")

        methods = {n.name for n in cls.body if isinstance(n, ast.FunctionDef)}
        if "on_data" not in methods:
            errors.append(f"Class '{cls.name}' must implement 'on_data(self, bar)'")
        if "__init__" not in methods:
            warnings.append(f"Class '{cls.name}' has no __init__; ensure super().__init__(...) is called")

        if expected_team:
            owner = _extract_super_owner(cls)
            if owner is None:
                warnings.append(f"Could not statically verify super().__init__ owner against '{expected_team}'")
            elif owner != expected_team:
                errors.append(
                    f"Team owner mismatch: super().__init__ uses '{owner}', expected '{expected_team}'"
                )

    return errors, warnings, class_name


class _SyntheticHistoricalData:
    """Mimics CI's synthetic 1000-bar random history provider."""

    def __init__(self, seed: int = 42) -> None:
        self._rng = random.Random(seed)

    def _make_bars(self, n: int, step_minutes: int | None) -> list[dict]:
        count = min(int(n), 1000)
        price = 50.0
        bars = []
        base_day = date(2026, 9, 8)
        for i in range(count):
            delta = self._rng.uniform(-0.5, 0.5)
            open_p = round(max(1.0, price), 2)
            close_p = round(max(1.0, open_p + delta), 2)
            high_p = round(max(open_p, close_p) + 0.25, 2)
            low_p = round(max(0.5, min(open_p, close_p) - 0.25), 2)
            price = close_p
            if step_minutes is None:
                ts = str(base_day - timedelta(days=count - i))
            else:
                ts = f"{base_day} 10:{(i * step_minutes) % 60:02d}:00"
            bars.append(
                {
                    "Date" if step_minutes is None else "Timestamp": ts,
                    "Open": open_p,
                    "High": high_p,
                    "Low": low_p,
                    "Close": close_p,
                    "Volume": self._rng.randint(10000, 500000),
                }
            )
        return bars

    def get_ohlcv(self, symbol: str, as_of_date, n: int) -> list[dict]:
        return self._make_bars(n, None)

    def get_intraday_ohlcv(self, symbol: str, as_of_date, n: int, interval: str) -> list[dict]:
        minutes = int(interval.rstrip("m")) if interval.endswith("m") else 5
        return self._make_bars(n, minutes)


def run_dry_run(file_path: Path, class_name: str, max_ticks: int = 2000) -> list[str]:
    """Execute strategy against synthetic history and sample ticks from marketInfo/ticks/."""
    errors: list[str] = []
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))

    try:
        import pandas as pd
        from tradeSim import StrategyHandler, TradeSim
    except ImportError as exc:
        return [f"Dry-run skipped/failed because competition dependencies are not installed: {exc}"]

    ticks_files = sorted((REPO_ROOT / "marketInfo" / "ticks").glob("*.csv"))
    if not ticks_files:
        return ["Dry-run failed: no CSV files found in marketInfo/ticks/"]

    spec = importlib.util.spec_from_file_location(f"validate_{file_path.stem}", file_path)
    if spec is None or spec.loader is None:
        return [f"Failed to load module spec from {file_path}"]
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    strategy_cls = getattr(module, class_name)

    sample_file = ticks_files[0]
    df = pd.read_csv(sample_file, nrows=max_ticks)
    df["TradeDateTime"] = pd.to_datetime(df["TradeDateTime"])
    trading_date = df["TradeDateTime"].dt.date.iloc[0]

    tmp_result = REPO_ROOT / "result" / "_dry_run_tmp"
    try:
        sim = TradeSim.tradeSim(
            "_dry_run_tmp",
            load_existing=False,
            folder=str(REPO_ROOT / "result"),
            current_date=trading_date,
            history_reader=_SyntheticHistoricalData(),
        )
        runner = sim.get_strategy_runner()
        ticks_by_sym = {sym: grp.to_dict("records") for sym, grp in df.groupby("ShareCode")}
        handlers = {
            sym: StrategyHandler.StrategyHandler(strategy_cls, runner, str(file_path.parent))
            for sym in ticks_by_sym
        }
        for tick_idx in range(max(len(rows) for rows in ticks_by_sym.values())):
            for sym, rows in ticks_by_sym.items():
                if tick_idx >= len(rows):
                    continue
                row = rows[tick_idx]
                handlers[sym].process_row(row)
                if not sim.isOrderbooksEmpty():
                    sim.isMatch(row)
                sim.update_market_prices({row["ShareCode"]: row["LastPrice"]})
    except Exception as exc:
        errors.append(f"Dry-run raised {type(exc).__name__}: {exc}")
    finally:
        if tmp_result.exists():
            import shutil

            shutil.rmtree(tmp_result, ignore_errors=True)
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a KGI Algo Competition strategy file.")
    parser.add_argument("--file", type=Path, help="Optional path to a specific strategy .py file to check.")
    parser.add_argument("--team", type=str, default=None, help="Expected registered team name (case-sensitive).")
    parser.add_argument("--dry-run", action="store_true", help="Run synthetic-history dry-run check.")
    parser.add_argument("--max-ticks", type=int, default=2000, help="Tick count for --dry-run (default: 2000).")
    args = parser.parse_args()

    all_errors: list[str] = []
    all_warnings: list[str] = []

    if args.file:
        target_py = args.file if args.file.is_absolute() else (REPO_ROOT / args.file)
        if not target_py.is_file():
            print(f"[FAIL] File not found: {target_py}")
            return 1
    else:
        dir_errors, dir_warnings, target_py = check_strategy_directory(STRATEGY_DIR)
        all_errors.extend(dir_errors)
        all_warnings.extend(dir_warnings)

    class_name: str | None = None
    if target_py is not None:
        ast_errors, ast_warnings, class_name = check_strategy_ast(target_py, expected_team=args.team)
        all_errors.extend(ast_errors)
        all_warnings.extend(ast_warnings)

    if args.dry_run and not all_errors and target_py is not None and class_name is not None:
        all_errors.extend(run_dry_run(target_py, class_name, max_ticks=args.max_ticks))

    for w in all_warnings:
        print(f"[WARN] {w}")
    for e in all_errors:
        print(f"[FAIL] {e}")

    if all_errors:
        print(f"\nValidation FAILED ({len(all_errors)} error(s)).")
        return 1

    target_label = str(target_py.relative_to(REPO_ROOT)) if target_py else "(none)"
    mode = "static + dry-run" if args.dry_run else "static"
    print(f"[PASS] {target_label} passed {mode} CI validation.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
