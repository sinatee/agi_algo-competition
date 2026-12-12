#!/usr/bin/env python3
"""Headless multi-day TradeSim backtest & Common Criteria evaluator.

Examples:
  python tools/backtest.py --strategy Example_strategy --team example --days all
  python tools/backtest.py --file research/CandidateA.py --team cand_a --start 2026-09-09 --end 2026-09-17
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import shutil
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
TICKS_DIR = REPO_ROOT / "marketInfo" / "ticks"
STRATEGY_DIR = REPO_ROOT / "strategy"


def _resolve_strategy_path(strategy_name: str | None, file_arg: Path | None) -> tuple[Path, str]:
    if file_arg is not None:
        path = file_arg if file_arg.is_absolute() else (REPO_ROOT / file_arg)
        if not path.is_file():
            raise FileNotFoundError(f"Strategy file not found: {path}")
        return path, path.stem

    if strategy_name:
        candidate = STRATEGY_DIR / f"{strategy_name}.py"
        if not candidate.is_file():
            raise FileNotFoundError(f"Strategy file not found: {candidate}")
        return candidate, strategy_name

    # Auto-detect the single team strategy file in strategy/
    template_files = {
        "Strategies_template.py",
        "Example_strategy.py",
        "Example_historical_strategy.py",
        "__init__.py",
    }
    team_files = sorted(p for p in STRATEGY_DIR.glob("*.py") if p.name not in template_files)
    if len(team_files) != 1:
        raise RuntimeError(
            f"Pass --strategy or --file (found {len(team_files)} team files in strategy/)"
        )
    return team_files[0], team_files[0].stem


def _resolve_days(days_arg: list[str] | None, start: str | None, end: str | None) -> list[str]:
    available = sorted(p.stem for p in TICKS_DIR.glob("*.csv"))
    if not available:
        raise RuntimeError(f"No tick CSV files found in {TICKS_DIR}")

    if days_arg and days_arg != ["all"]:
        missing = [d for d in days_arg if d not in available]
        if missing:
            raise FileNotFoundError(f"Missing tick file(s) for: {', '.join(missing)}")
        return days_arg

    selected = available
    if start:
        selected = [d for d in selected if d >= start]
    if end:
        selected = [d for d in selected if d <= end]
    if not selected:
        raise ValueError("No trading days matched the given --start/--end filter.")
    return selected


def _load_strategy_class(path: Path, class_name: str):
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    spec = importlib.util.spec_from_file_location(f"bt_{class_name}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not hasattr(module, class_name):
        raise AttributeError(f"Class '{class_name}' not found in {path}")
    return getattr(module, class_name)


def _count_distinct_traded_stocks(result_dir: Path, team_name: str) -> int:
    tx_path = result_dir / f"{team_name}_transaction_log.csv"
    if not tx_path.is_file():
        return 0
    symbols = set()
    with tx_path.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            sym = (row.get("Symbol") or "").strip()
            if sym:
                symbols.add(sym)
    return len(symbols)


def _read_error_summary(result_dir: Path, team_name: str) -> list[str]:
    err_path = result_dir / f"{team_name}_error_log.txt"
    if not err_path.is_file():
        return []
    lines = err_path.read_text(encoding="utf-8").splitlines()
    # Skip header + separator
    return [line for line in lines[2:] if line.strip()]


def run_backtest(
    strategy_path: Path,
    class_name: str,
    team_name: str,
    days: list[str],
    fresh_start: bool = True,
    result_root: Path | None = None,
) -> dict:
    import pandas as pd
    from tradeSim import RoundTrip, StrategyHandler, TradeSim

    strategy_cls = _load_strategy_class(strategy_path, class_name)
    strategy_dir = str(strategy_path.parent)
    out_root = result_root or (REPO_ROOT / "result")
    team_dir = out_root / team_name

    if fresh_start and team_dir.exists():
        shutil.rmtree(team_dir, ignore_errors=True)

    daily_records = []
    last_info = {}
    t_total_start = time.perf_counter()

    for day in days:
        t_day_start = time.perf_counter()
        day_df = pd.read_csv(TICKS_DIR / f"{day}.csv")
        day_df["TradeDateTime"] = pd.to_datetime(day_df["TradeDateTime"])
        day_ticks = {sym: grp.to_dict("records") for sym, grp in day_df.groupby("ShareCode")}
        trading_date = day_df["TradeDateTime"].dt.date.iloc[0]

        sim = TradeSim.tradeSim(
            team_name,
            load_existing=not fresh_start or day != days[0],
            folder=str(out_root),
            current_date=trading_date,
        )
        runner = sim.get_strategy_runner()
        handlers = {
            sym: StrategyHandler.StrategyHandler(strategy_cls, runner, strategy_dir)
            for sym in day_ticks
        }

        max_ticks = max(len(rows) for rows in day_ticks.values())
        for tick_idx in range(max_ticks):
            for sym, rows in day_ticks.items():
                if tick_idx >= len(rows):
                    continue
                row = rows[tick_idx]
                handlers[sym].process_row(row)
                if not sim.isOrderbooksEmpty():
                    sim.isMatch(row)
                sim.update_market_prices({row["ShareCode"]: row["LastPrice"]})

        sim.flushTransactionLog()
        sim.flushErrorLogger()
        sim.create_transaction_summarize(team_name)
        snapshots = sim.portfolio.daily_snapshots
        benchmark_start = snapshots[0]["date"] if snapshots else str(trading_date)
        sim.save_summary_csv(trading_date, university_start_date=benchmark_start)
        sim.save_portfolio()

        day_sec = time.perf_counter() - t_day_start
        last_info = runner.get_portfolio_info()
        daily_records.append(
            {
                "date": day,
                "seconds": round(day_sec, 2),
                "nav": last_info["Net Asset Value"],
                "cash": last_info["Cash Balance"],
                "return_pct": round(last_info["Return rate"], 4),
                "benchmark_return_pct": round(last_info["Benchmark Return"] or 0.0, 4),
                "excess_return_pct": round(last_info["Excess Return"] or 0.0, 4),
                "max_dd_pct": last_info["Max Drawdown (%)"] or 0.0,
                "benchmark_max_dd_pct": round(last_info["Benchmark Max DD"] or 0.0, 4),
                "round_trips": last_info["Round-Trip Count"],
                "avg_exposure": last_info["Average Exposure"],
                "holdings": len(runner.get_all_stocks_info()),
            }
        )

    total_sec = round(time.perf_counter() - t_total_start, 2)
    rt_check_raw = RoundTrip.build_tables(str(team_dir), team_name)
    rt_check = dict(zip(RoundTrip.CHECK_COLUMNS, rt_check_raw)) if rt_check_raw else None

    distinct_stocks = _count_distinct_traded_stocks(team_dir, team_name)
    max_dd = float(last_info.get("Max Drawdown (%)") or 0.0)
    bm_dd = float(last_info.get("Benchmark Max DD") or 0.0)
    rt_count = int(last_info.get("Round-Trip Count") or 0)
    avg_exp = float(last_info.get("Average Exposure") or 0.0)
    exp_payoff = float(last_info.get("Expected Payoff") or 0.0)
    ret_pct = float(last_info.get("Return rate") or 0.0)
    excess_pct = float(last_info.get("Excess Return") or 0.0)

    gates = {
        "distinct_stocks_ge_5": {"passed": distinct_stocks >= 5, "value": distinct_stocks, "threshold": ">= 5"},
        "max_dd_lt_1_5x_benchmark": {
            "passed": (max_dd < 1.5 * bm_dd) if bm_dd > 0 else (max_dd == 0.0),
            "value": round(max_dd, 4),
            "threshold": f"< {1.5 * bm_dd:.4f}",
        },
        "round_trips_ge_5": {"passed": rt_count >= 5, "value": rt_count, "threshold": ">= 5"},
        "avg_exposure_ge_0_50": {"passed": avg_exp >= 0.50, "value": avg_exp, "threshold": ">= 0.50"},
        "expected_payoff_gt_0": {"passed": exp_payoff > 0, "value": exp_payoff, "threshold": "> 0"},
    }
    common_pass = all(g["passed"] for g in gates.values())
    alpha_eligible = common_pass and ret_pct >= 0.0 and excess_pct >= 0.0

    errors = _read_error_summary(team_dir, team_name)

    return {
        "strategy_file": str(strategy_path.relative_to(REPO_ROOT)),
        "class_name": class_name,
        "team_name": team_name,
        "days": days,
        "total_seconds": total_sec,
        "max_day_seconds": max((d["seconds"] for d in daily_records), default=0.0),
        "common_criteria_pass": common_pass,
        "alpha_award_eligible": alpha_eligible,
        "gates": gates,
        "summary": last_info,
        "distinct_stocks_traded": distinct_stocks,
        "round_trip_check": rt_check,
        "error_log_count": len(errors),
        "error_log_tail": errors[-10:],
        "daily": daily_records,
    }


def _print_report(report: dict) -> None:
    print(f"\n=== KGI Backtest Report: {report['class_name']} (team={report['team_name']}) ===")
    print(f"Days: {report['days'][0]} -> {report['days'][-1]} ({len(report['days'])} days) | "
          f"Runtime: {report['total_seconds']}s (max day: {report['max_day_seconds']}s)")

    print("\n--- Daily Progression ---")
    header = f"{'Date':<10} {'Sec':>6} {'NAV':>12} {'Ret%':>8} {'BM%':>8} {'Exc%':>8} {'DD%':>7} {'RT':>4} {'Exp':>6}"
    print(header)
    print("-" * len(header))
    for d in report["daily"]:
        print(
            f"{d['date']:<10} {d['seconds']:>6.2f} {d['nav']:>12,.2f} {d['return_pct']:>8.4f} "
            f"{d['benchmark_return_pct']:>8.4f} {d['excess_return_pct']:>8.4f} "
            f"{d['max_dd_pct']:>7.2f} {d['round_trips']:>4d} {d['avg_exposure']:>6.4f}"
        )

    s = report["summary"]
    print("\n--- Final Metrics ---")
    print(
        f"Total Return: {s.get('Return rate', 0):.4f}% | Benchmark: {s.get('Benchmark Return', 0):.4f}% | "
        f"Excess: {s.get('Excess Return', 0):.4f}%"
    )
    print(
        f"Max DD: {s.get('Max Drawdown (%)', 0):.2f}% (BM: {s.get('Benchmark Max DD', 0):.2f}%) | "
        f"Calmar: {s.get('Calmar Ratio', 0):.4f} | Win Rate: {s.get('Win Rate', 0):.2f}%"
    )
    print(
        f"Buys: {s.get('Buy Order Count', 0)} | Sells: {s.get('Sell Order Count', 0)} | "
        f"Round-Trips: {s.get('Round-Trip Count', 0)} | Expected Payoff: {s.get('Expected Payoff', 0):.2f}"
    )

    print("\n--- Qualification Gates ---")
    for name, gate in report["gates"].items():
        tag = "PASS" if gate["passed"] else "FAIL"
        print(f"  [{tag}] {name}: {gate['value']} (req {gate['threshold']})")
    print(
        f"Overall Common Criteria: {'PASS' if report['common_criteria_pass'] else 'FAIL'} | "
        f"Alpha Eligible: {'YES' if report['alpha_award_eligible'] else 'NO'}"
    )

    rt = report["round_trip_check"]
    if rt:
        print(f"Round-Trip Check: {rt['Result']} ({rt['Closed lots (table)']} closed, {rt['Open lots (table)']} open)")
    if report["error_log_count"]:
        print(f"Error Log Entries: {report['error_log_count']} (showing up to last 10):")
        for line in report["error_log_tail"]:
            print(f"  {line}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run headless TradeSim backtest.")
    parser.add_argument("--strategy", type=str, default=None, help="Strategy class/file name in strategy/.")
    parser.add_argument("--file", type=Path, default=None, help="Explicit path to strategy .py (e.g., research/Cand.py).")
    parser.add_argument("--team", type=str, default="local_test", help="Team/portfolio directory name.")
    parser.add_argument("--days", nargs="+", default=["all"], help="'all' or explicit YYYY-MM-DD list.")
    parser.add_argument("--start", type=str, default=None, help="Start date YYYY-MM-DD (inclusive).")
    parser.add_argument("--end", type=str, default=None, help="End date YYYY-MM-DD (inclusive).")
    parser.add_argument("--resume", action="store_true", help="Resume existing result/<team>/ instead of fresh start.")
    parser.add_argument("--json-out", type=Path, default=None, help="Optional path to write JSON metrics.")
    args = parser.parse_args()

    strategy_path, class_name = _resolve_strategy_path(args.strategy, args.file)
    days = _resolve_days(args.days, args.start, args.end)
    report = run_backtest(
        strategy_path=strategy_path,
        class_name=class_name,
        team_name=args.team,
        days=days,
        fresh_start=not args.resume,
    )
    _print_report(report)

    if args.json_out:
        out_path = args.json_out if args.json_out.is_absolute() else (REPO_ROOT / args.json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
        print(f"\nSaved JSON report to {out_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
