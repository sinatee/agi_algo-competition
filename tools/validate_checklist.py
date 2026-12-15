#!/usr/bin/env python3
"""11-step KGI SET50 tick/daily validation runner.

Usage
-----
    python tools/validate_checklist.py --strategy research/DefensiveCoreV3.py --team def_core_v3
    python tools/validate_checklist.py --strategy research/DefensiveCoreV3.py --team def_core_v3 --baseline research/DefensiveCoreV3.py
    python tools/validate_checklist.py --strategy research/CandX.py --team cand_x --baseline research/DefensiveCoreV3.py --run-missing

What it does
------------
* Steps 1, 5, 6, 7, 9, 10, 11 are computed directly from the repo data and tools.
* Steps 2, 3, 4, 8 read cached tick backtest JSON reports (64-day, 44-day IS,
  20-day OOS, fresh-process-per-day, and +/-20% parameter sensitivity).
* `--run-missing` launches the missing tick backtests sequentially through
  tools.backtest. For parallel runs, start the same commands in background and
  then run this script again (cached reports are reused).

Statistical caveats are printed and recorded in research/VALIDATION_CHECKLIST.md.
The daily 652-day engine is an approximation: it has no intraday stops, no
partial-fill cap and no tick slippage. Use it to compare designs, not as a tick
backtest.
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import math
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools import stress_20d as st  # noqa: E402
from tradeSim.CommissionService import commissionService as cs  # noqa: E402

TICK_DIR = REPO_ROOT / "marketInfo" / "ticks"
DAILY_COST = 0.0035
BOOTSTRAP_N = 1000
DEFAULT_TICK_REPORT_DIR = REPO_ROOT / "research" / "results"
DEFAULT_RESULT_DIRS = {
    "is": REPO_ROOT / "result_val_is",
    "oos": REPO_ROOT / "result_val_oos",
    "fresh": REPO_ROOT / "result_val_fresh",
    "full": REPO_ROOT / "result",
}


# ---------------------------------------------------------------- utilities
def tick_days() -> list[str]:
    return sorted(p.stem for p in TICK_DIR.glob("*.csv"))


def split_days(is_fraction: float = 0.69):
    days = tick_days()
    n = len(days)
    is_n = max(1, min(n - 1, round(n * is_fraction)))
    return days[:is_n], days[is_n:], days


def load_strategy(path: Path):
    path = path.resolve()
    class_name = path.stem
    spec = importlib.util.spec_from_file_location(f"vc_{class_name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    cls = getattr(module, class_name)
    return cls, class_name


def strategy_constants(cls) -> dict:
    out = {}
    for key in ("SLOTS", "KEEP_RANK", "TAKE_PROFIT", "STOP_LOSS",
                "EXPOSURE_BEAR", "EXPOSURE_BULL", "TREND_BREAK"):
        if hasattr(cls, key):
            out[key] = getattr(cls, key)
    return out


def book_for_strategy(cls, name: str) -> st.Book:
    slots = int(getattr(cls, "SLOTS", 6))
    keep = int(getattr(cls, "KEEP_RANK", slots))
    buffer = max(0, keep - slots)
    tp = float(getattr(cls, "TAKE_PROFIT", 0.025))
    sl = float(getattr(cls, "STOP_LOSS", -0.05))
    return st.Book(name, slots=slots, buffer=buffer, tp=tp, sl=sl)


def max_drawdown(values) -> float:
    x = np.asarray(values, dtype=float)
    if len(x) == 0:
        return 0.0
    peak = np.maximum.accumulate(x)
    return float(-(x / peak - 1.0).min())


# --------------------------------------------------------- step 1: costs
def check_costs():
    fee_side = float(cs.comm) * (1.0 + float(cs.vat))
    sample = 100.0
    trade_date = "2026-11-16"
    buy_fill = cs.market_fill_price(sample, "Buy", trade_date)
    sell_fill = cs.market_fill_price(sample, "Sell", trade_date)
    buy_unit = cs.cal_unit_cost(100, buy_fill, "Buy")
    sell_unit = cs.cal_unit_cost(100, sell_fill, "Sell")
    tick_rt = 1.0 - sell_unit / buy_unit
    return {
        "commission_rate": float(cs.comm),
        "vat": float(cs.vat),
        "fee_per_side_pct": fee_side * 100.0,
        "fee_round_trip_pct": fee_side * 2.0 * 100.0,
        "sample_price": sample,
        "sample_buy_fill": buy_fill,
        "sample_sell_fill": sell_fill,
        "sample_tick_round_trip_cost_pct": tick_rt * 100.0,
        "daily_round_trip_cost_pct": DAILY_COST * 100.0,
        "swap": "N/A (cash stocks, long-only)",
        "pass": abs(fee_side - 0.0016799) < 1e-9 and abs(DAILY_COST - 0.0035) < 1e-12,
    }


# ------------------------------------------------------- daily engine work
def run_daily_windows(book, frames, idx, dates, cost_factor=1.0, windows=True):
    old = (st.ROUND_TRIP_COST, st.SIDE_COST)
    st.ROUND_TRIP_COST = DAILY_COST * cost_factor
    st.SIDE_COST = st.ROUND_TRIP_COST / 2.0
    try:
        warm = st.WARMUP
        full = st.run(book, frames, idx, dates, warm, len(dates))
        fst = st.stats(full["navs"], idx.close[warm:], full["exposure"],
                       full["rt_pnls"], full["traded"])
        fst["stocks"] = full["stocks"]
        win_rows = []
        if windows:
            starts = list(range(warm, len(dates) - st.WINDOW + 1, st.STEP))
            for s in starts:
                res = st.run(book, frames, idx, dates, s, s + st.WINDOW)
                stt = st.stats(res["navs"], idx.close[s:s + st.WINDOW],
                               res["exposure"], res["rt_pnls"], res["traded"])
                stt["stocks"] = res["stocks"]
                g = st.gates(stt)
                win_rows.append({**stt, "gates": g})
        return full, fst, win_rows
    finally:
        st.ROUND_TRIP_COST, st.SIDE_COST = old


def window_summary(rows):
    if not rows:
        return {}
    n = len(rows)
    keys = ["stocks5", "dd", "rt5", "exposure", "payoff"]
    return {
        "windows": n,
        "all5_pass_pct": sum(all(r["gates"][k] for k in keys) for r in rows) / n * 100.0,
        "pass_rate_pct": {k: sum(r["gates"][k] for r in rows) / n * 100.0 for k in keys},
        "median_calmar": float(np.median([r["calmar"] for r in rows])),
        "median_win_rate": float(np.median([r["win_rate"] for r in rows])),
        "median_return": float(np.median([r["total"] for r in rows])),
    }


def yearly_performance(full, fst, idx, dates):
    warm = st.WARMUP
    navs_full = np.concatenate([[st.START_CAPITAL], full["navs"]])
    sim_dates = [pd.Timestamp(d) for d in dates[warm:]]
    idx_close = np.asarray(idx.close, dtype=float)
    bm_full = np.concatenate([[idx_close[warm - 1]], idx_close[warm:]])
    out = {}
    for year in sorted({d.year for d in sim_dates}):
        idxs = [i for i, d in enumerate(sim_dates) if d.year == year]
        if not idxs:
            continue
        a, b = idxs[0], idxs[-1] + 1  # navs_full slice [a .. b]
        n0 = navs_full[a]
        n1 = navs_full[b]
        ret = n1 / n0 - 1.0
        dd = max_drawdown(navs_full[a:b + 1])
        bm0, bm1 = bm_full[a], bm_full[b]
        bm_ret = bm1 / bm0 - 1.0 if bm0 else 0.0
        bm_dd = max_drawdown(bm_full[a:b + 1])
        complete = (len(idxs) >= 240)
        out[str(year)] = {
            "days": len(idxs),
            "complete_year": complete,
            "return_pct": ret * 100.0,
            "benchmark_pct": bm_ret * 100.0,
            "excess_pct": (ret - bm_ret) * 100.0,
            "max_dd_pct": dd * 100.0,
            "calmar": ret / dd if dd > 1e-12 else 0.0,
        }
    return out


def regime_performance(full, idx, dates):
    warm = st.WARMUP
    regimes = st.regimes_of(idx.close)[warm:]
    navs_full = np.concatenate([[st.START_CAPITAL], full["navs"]])
    port_ret = np.diff(navs_full) / navs_full[:-1]
    idx_close = np.asarray(idx.close, dtype=float)
    bm_full = np.concatenate([[idx_close[warm - 1]], idx_close[warm:]])
    bm_ret = np.diff(bm_full) / bm_full[:-1]
    out = {}
    for reg in ("Bull", "Sideways", "Bear"):
        mask = regimes == reg
        if not mask.any():
            continue
        p = np.prod(1.0 + port_ret[mask]) - 1.0
        b = np.prod(1.0 + bm_ret[mask]) - 1.0
        path = np.concatenate([[st.START_CAPITAL],
                               st.START_CAPITAL * np.cumprod(1.0 + port_ret[mask])])
        bpath = np.concatenate([[1.0], np.cumprod(1.0 + bm_ret[mask])])
        out[reg] = {
            "days": int(mask.sum()),
            "return_pct": p * 100.0,
            "benchmark_pct": b * 100.0,
            "excess_pct": (p - b) * 100.0,
            "max_dd_pct": max_drawdown(path) * 100.0,
            "benchmark_max_dd_pct": max_drawdown(bpath) * 100.0,
        }
    return out


# ------------------------------------------------------ tick report helpers
def _report_path(report_dir: Path, name: str, kind: str) -> Path:
    names = {
        "full": [f"{name}_64d.json", f"{name}_full64.json"],
        "is": [f"{name}_is44.json", f"{name}_is.json"],
        "oos": [f"{name}_oos20.json", f"{name}_oos.json"],
        "fresh": [f"{name}_fresh64.json", f"{name}_fresh.json"],
    }[kind]
    for cand in names:
        p = report_dir / cand
        if p.exists():
            return p
    return report_dir / names[0]


def load_tick_report(report_dir: Path, name: str, kind: str):
    p = _report_path(report_dir, name, kind)
    if not p.exists():
        return None, p
    return json.loads(p.read_text(encoding="utf-8")), p


def tick_summary(rep: dict) -> dict:
    s = rep.get("summary", {})
    rt = rep.get("round_trip_check") or {}
    return {
        "days": len(rep.get("days", [])),
        "first_day": (rep.get("days") or [None])[0],
        "last_day": (rep.get("days") or [None])[-1],
        "common_pass": bool(rep.get("common_criteria_pass")),
        "gates_passed": sum(1 for g in rep.get("gates", {}).values() if g.get("passed")),
        "gates": {k: bool(v.get("passed")) for k, v in rep.get("gates", {}).items()},
        "return_pct": float(s.get("Return rate") or 0.0),
        "benchmark_pct": float(s.get("Benchmark Return") or 0.0),
        "excess_pct": float(s.get("Excess Return") or 0.0),
        "max_dd_pct": float(s.get("Max Drawdown (%)") or 0.0),
        "benchmark_dd_pct": float(s.get("Benchmark Max DD") or 0.0),
        "calmar": float(s.get("Calmar Ratio") or 0.0),
        "avg_exposure": float(s.get("Average Exposure") or 0.0),
        "round_trips": int(s.get("Round-Trip Count") or 0),
        "win_rate": float(s.get("Win Rate") or 0.0),
        "expected_payoff": float(s.get("Expected Payoff") or 0.0),
        "avg_gain": float(s.get("Avg Gain") or 0.0),
        "avg_loss": float(s.get("Avg Loss") or 0.0),
        "distinct_stocks": int(rep.get("distinct_stocks_traded") or 0),
        "errors": int(rep.get("error_log_count") or 0),
        "round_trip_result": rt.get("Result"),
        "total_seconds": rep.get("total_seconds"),
        "max_day_seconds": rep.get("max_day_seconds"),
    }


def find_result_dir(team: str, kind: str, override: Path | None = None) -> Path | None:
    if override is not None:
        return override if override.exists() else None
    base = DEFAULT_RESULT_DIRS.get(kind)
    if base is not None:
        p = base / team
        if (p / f"{team}_transaction_log.csv").exists():
            return p
    return None


def _units(rows, token, likely):
    with open(rows, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if token in r:
                if r[token].upper() == likely:
                    return r


# --------------------------------------------------- trading-log replays
def replay_lots_from_log(log_path: Path) -> list[dict]:
    """FIFO lots from the transaction log, fees included (reuse RoundTrip)."""
    from tradeSim import RoundTrip
    orders, lots, dates, unmatched = RoundTrip.replay(str(log_path))
    out = []
    open_syms = set()
    for lot in lots:
        rec = {
            "id": lot["id"],
            "symbol": lot["symbol"],
            "opened": lot["opened"],
            "volume": lot["volume"],
            "closed": lot["closed"],
            "closed_by": lot["closed_by"],
            "pnl": lot["pnl"],
            "closed_flag": bool(lot["closed_by"]),
        }
        out.append(rec)
    return out


def bootstrap_payoff(lot_pnls, label):
    pnls = np.asarray(lot_pnls, dtype=float)
    n = len(pnls)
    if n == 0:
        return {"label": label, "n_trades": 0, "available": False}
    rng = np.random.default_rng(20261215)
    idx = rng.integers(0, n, size=(BOOTSTRAP_N, n))
    samples = pnls[idx]
    means = samples.mean(axis=1)
    paths = 10_000_000.0 + np.cumsum(samples, axis=1)
    peaks = np.maximum.accumulate(paths, axis=1)
    dds = ((peaks - paths) / peaks).max(axis=1)
    return {
        "label": label,
        "n_trades": int(n),
        "resamples": BOOTSTRAP_N,
        "available": True,
        "prob_payoff_gt_0": float((means > 0).mean()),
        "mean_payoff": float(pnls.mean()),
        "p95_worst_dd_pct": float(np.percentile(dds, 95) * 100.0),
        "mean_worst_dd_pct": float(dds.mean() * 100.0),
    }


# -------------------------------------------- exit breakdown (IS diagnostic)
def exit_breakdown(strategy_path: Path, is_end: str, result_dir: Path):
    cls, _ = load_strategy(strategy_path)
    log_path = result_dir / f"{result_dir.name}_transaction_log.csv"
    if not log_path.exists():
        return None
    rows = list(csv.DictReader(open(log_path, newline="", encoding="utf-8")))
    rows.sort(key=lambda r: r["Timestamp"])
    if not rows:
        return None
    # replicate V3-style weekly base plan and hysteresis picks
    from tradeSim.HistoricalData import historical_data
    from datetime import date
    rd = historical_data()
    SYMBOLS = tuple(getattr(cls, "SYMBOLS", ()))
    LOOKBACK = int(getattr(cls, "LOOKBACK", 260))
    MIN_BARS = int(getattr(cls, "MIN_BARS", 120))
    MIN_PRICE = float(getattr(cls, "MIN_PRICE", 10.0))
    MIN_ADV20 = float(getattr(cls, "MIN_ADV20", 100_000_000.0))
    SLOTS = int(getattr(cls, "SLOTS", 7))
    KEEP = int(getattr(cls, "KEEP_RANK", 12))
    TP = float(getattr(cls, "TAKE_PROFIT", 0.025))
    SL = float(getattr(cls, "STOP_LOSS", -0.05))
    TREND = float(getattr(cls, "TREND_BREAK", 0.92))
    cs_local = cs

    base = None
    cached_key = None

    def compute_base(day):
        idx = rd.get_ohlcv("SET50", day, 40)
        bull = False
        if idx:
            cl = [float(b["Close"]) for b in idx]
            if len(cl) >= 20 and not any(math.isnan(c) for c in cl):
                bull = cl[-1] >= sum(cl[-20:]) / 20.0
        metrics = {}
        for sym in SYMBOLS:
            hist = rd.get_ohlcv(sym, day, LOOKBACK)
            if len(hist) < MIN_BARS:
                continue
            cl = [float(b["Close"]) for b in hist]
            vo = [float(b["Volume"]) for b in hist]
            if any(math.isnan(x) for x in cl) or any(math.isnan(x) for x in vo):
                continue
            if any(x <= 0 for x in cl):
                continue
            prev = cl[-1]
            adv20 = sum(cl[-20 + i] * vo[-20 + i] for i in range(20)) / 20.0
            if prev < MIN_PRICE or adv20 < MIN_ADV20:
                continue
            rets = [cl[-61 + i + 1] / cl[-61 + i] - 1.0 for i in range(60)]
            mean = sum(rets) / len(rets)
            var = sum((x - mean) ** 2 for x in rets) / len(rets)
            vol60 = math.sqrt(var) * math.sqrt(252.0)
            if math.isnan(vol60) or vol60 <= 0:
                continue
            metrics[sym] = {"vol60": vol60,
                            "sma50": sum(cl[-50:]) / 50.0,
                            "prev_close": prev}
        rank = sorted(metrics, key=lambda s: metrics[s]["vol60"])
        return {"bull": bull, "metrics": metrics, "rank": rank}

    def iso_week(s):
        iso = date.fromisoformat(s[:10]).isocalendar()
        return f"{iso[0]}-W{iso[1]:02d}"

    plan_today = None
    cur_day = None
    active = {}
    closed_by_order = {}
    for r in rows:
        day = r["Timestamp"][:10]
        if day != cur_day:
            cur_day = day
            idxh = rd.get_ohlcv("SET50", day, 1)
            prev_day = str(idxh[-1]["Date"])[:10] if idxh else ""
            key = iso_week(prev_day) if prev_day else ""
            if base is None or key != cached_key:
                base = compute_base(day)
                cached_key = key
            held = {s for s, ls in active.items() if sum(l["vol"] for l in ls) > 0}
            rank = base["rank"]
            rank_of = {s: i for i, s in enumerate(rank)}
            picks = [s for s in rank if s in held and rank_of[s] < KEEP][:SLOTS]
            for s in rank:
                if len(picks) >= SLOTS:
                    break
                if s in picks:
                    continue
                if base["metrics"][s]["prev_close"] > base["metrics"][s]["sma50"] * 0.95:
                    picks.append(s)
            for s in rank:
                if len(picks) >= SLOTS:
                    break
                if s not in picks:
                    picks.append(s)
            plan_today = {"picks": set(picks), "metrics": base["metrics"]}
        sym = r["Symbol"]
        vol = int(r["Volume"])
        price = float(r["Price"])
        if r["Side"] == "Buy":
            unit = cs_local.cal_unit_cost(vol, price, "Buy")
            active.setdefault(sym, []).append({
                "vol": vol, "cost": unit, "id": r["Order Number"],
                "pnl": 0.0, "first": None, "first_flags": None,
                "first_ret": None, "first_day": None, "first_mp": None,
                "first_cost": None, "opened": r["Timestamp"][:10],
            })
        else:
            unit_sell = cs_local.cal_unit_cost(vol, price, "Sell")
            mp = float(r["Market Price"])
            held = sum(l["vol"] for l in active.get(sym, []))
            avg_cost = (sum(l["vol"] * l["cost"] for l in active.get(sym, [])) / held
                        if held > 0 else 0.0)
            ret = mp / avg_cost - 1.0 if avg_cost > 0 else 0.0
            m = plan_today["metrics"].get(sym) if plan_today else None
            sma50 = m["sma50"] if m else 0.0
            flags = {
                "TP": ret >= TP,
                "SL": ret <= SL,
                "TREND": sma50 > 0 and mp < sma50 * TREND,
                "ROTATE": bool(plan_today and sym not in plan_today["picks"]),
            }
            primary = next((k for k in ("TP", "SL", "TREND", "ROTATE") if flags[k]), "OTHER")
            left = vol
            while left > 0 and active.get(sym):
                lot = active[sym][0]
                take = min(lot["vol"], left)
                lot["pnl"] += (unit_sell - lot["cost"]) * take
                if lot["first"] is None:
                    lot["first"] = primary
                    lot["first_flags"] = [k for k in ("TP", "SL", "TREND", "ROTATE") if flags[k]]
                    lot["first_ret"] = ret
                    lot["first_mp"] = mp
                    lot["first_cost"] = avg_cost
                    lot["first_day"] = day
                lot["vol"] -= take
                left -= take
                if lot["vol"] == 0:
                    active[sym].pop(0)
                    closed_by_order.setdefault(r["Order Number"], []).append(lot)
    all_lots = []
    for ls in closed_by_order.values():
        for l in ls:
            close_day = None
            # final close day is current row day; store via order lookup later
            all_lots.append((l, r))
    # We need close date of each order; map order -> date from rows
    order_day = {}
    for r in rows:
        if r["Side"] == "Sell":
            order_day[r["Order Number"]] = r["Timestamp"][:10]
    lots = []
    for oid, ls in closed_by_order.items():
        for l in ls:
            lots.append({
                "symbol": l["id"] and None or None,
                "lot_id": l["id"], "pnl": l["pnl"],
                "primary": l["first"], "flags": l["first_flags"],
                "ret": l["first_ret"], "day": l["first_day"],
                "close_day": order_day.get(oid, l["first_day"]),
                "opened": l["opened"],
            })
    # symbol is in active list? derive from order id impossible; store symbol on lot
    # Rebuild symbol map from Buy rows (lot id == Buy order id)
    sym_by_order = {r["Order Number"]: r["Symbol"] for r in rows if r["Side"] == "Buy"}
    for l in lots:
        l["symbol"] = sym_by_order.get(l["lot_id"], "?")
    is_lots = [l for l in lots if l["close_day"] <= is_end]
    summary = {}
    for key in ("TP", "SL", "TREND", "ROTATE", "OTHER"):
        ls = [l for l in is_lots if l["primary"] == key]
        if not ls:
            continue
        wins = sum(1 for l in ls if l["pnl"] > 0)
        summary[key] = {
            "count": len(ls),
            "win_rate_pct": wins / len(ls) * 100.0,
            "avg_pnl": float(sum(l["pnl"] for l in ls) / len(ls)),
            "total_pnl": float(sum(l["pnl"] for l in ls)),
        }
    all_total = sum(l["pnl"] for l in is_lots)
    return {
        "is_end": is_end,
        "closed_lots": len(is_lots),
        "total_pnl": float(all_total),
        "expected_payoff": float(all_total / len(is_lots)) if is_lots else 0.0,
        "by_cause": summary,
        "top_losses": sorted(
            [{"symbol": l["symbol"], "opened": l["opened"], "first_exit": l["day"],
              "closed": l["close_day"], "pnl": round(l["pnl"], 2),
              "first_reason": l["primary"], "ret_at_trigger_pct": round((l["ret"] or 0) * 100, 2)}
             for l in is_lots],
            key=lambda x: x["pnl"])[:5],
    }


# ----------------------------------------------------- tick job automation
def run_tick_backtest(strategy_path: Path, team: str, days: list[str],
                      json_out: Path, result_root: Path):
    from tools.backtest import run_backtest
    rep = run_backtest(strategy_path.resolve(), strategy_path.stem, team,
                       days, True, result_root.resolve())
    json_out.parent.mkdir(parents=True, exist_ok=True)
    json_out.write_text(json.dumps(rep, indent=2, default=str), encoding="utf-8")
    return rep


def run_fresh_process_per_day(strategy_path: Path, team: str, days: list[str],
                              json_out: Path, result_root: Path):
    from tools.backtest import run_backtest
    result_root = result_root.resolve()
    team_dir = result_root / team
    if team_dir.exists():
        shutil.rmtree(team_dir)
    last = None
    for i, day in enumerate(days):
        last = run_backtest(strategy_path.resolve(), strategy_path.stem, team,
                            [day], fresh_start=(i == 0), result_root=result_root)
    json_out.parent.mkdir(parents=True, exist_ok=True)
    json_out.write_text(json.dumps(last, indent=2, default=str), encoding="utf-8")
    return last


def perturb_strategy_file(path: Path, param: str, mult: float, out_path: Path):
    src = path.read_text(encoding="utf-8")
    m = re.search(rf"^(\s*{re.escape(param)}\s*=\s*)([-+]?[0-9.]+)", src, re.M)
    if not m:
        raise ValueError(f"Parameter {param} not found as a numeric literal in {path}")
    old = float(m.group(2))
    if param == "STOP_LOSS":
        new = -abs(old) * mult
    elif param in ("SLOTS", "KEEP_RANK"):
        new = int(round(old * mult))
    else:
        new = old * mult
    new_literal = f"{new:g}" if isinstance(new, int) else f"{new:.6g}"
    src2 = src[:m.start(2)] + new_literal + src[m.end(2):]
    cls_name = out_path.stem
    src2 = re.sub(r"^class \w+\(", f"class {cls_name}(", src2, count=1, flags=re.M)
    src2 = re.sub(r'super\(\).__init__\("[^"]*",\s*"[^"]*"',
                  f'super().__init__("{cls_name.lower()}", "{cls_name}"', src2, count=1)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(src2, encoding="utf-8")
    return new


def build_sensitivity_specs(strategy_path: Path, baseline_path: Path | None,
                            report_dir: Path, is_days, oos_days, all_days,
                            result_root: Path):
    cls, name = load_strategy(strategy_path)
    params = ["TAKE_PROFIT", "STOP_LOSS"]
    if baseline_path is not None and baseline_path.resolve() != strategy_path.resolve():
        bcls, _ = load_strategy(baseline_path)
        for key in ("TAKE_PROFIT", "STOP_LOSS", "SLOTS", "KEEP_RANK",
                    "EXPOSURE_BEAR", "EXPOSURE_BULL", "TREND_BREAK"):
            a = getattr(cls, key, None)
            b = getattr(bcls, key, None)
            if a is not None and b is not None and a != b:
                if key not in params:
                    params.append(key)
    specs = []
    for param in params:
        for sign, mult in (("minus", 0.8), ("plus", 1.2)):
            tag = f"sens_{param}_{sign}"
            out_file = report_dir / f"{name}_{tag}.json"
            temp_file = REPO_ROOT / "research" / f"_tmp_{name}_{tag}.py"
            specs.append({
                "param": param, "sign": sign, "mult": mult,
                "json_out": out_file, "temp_file": temp_file,
                "result_root": result_root / f"{name}_{tag}",
            })
    return specs


# --------------------------------------------------------- evaluation core
def evaluate(strategy_path: Path, team: str, report_dir: Path,
             baseline_path: Path | None, is_days, oos_days, all_days,
             run_missing: bool, result_overrides: dict | None = None) -> dict:
    cls, name = load_strategy(strategy_path)
    with open(REPO_ROOT / "marketInfo" / "daily_history" / "SET50.csv") as f:
        pass
    frames = st.load_all()
    idx = frames[st.INDEX_SYMBOL]
    dates = idx.dates
    book = book_for_strategy(cls, name)
    out = {"name": name, "strategy_file": str(strategy_path.resolve().relative_to(REPO_ROOT)),
           "team": team, "constants": strategy_constants(cls)}

    # ---- step 1
    out["step1_costs"] = check_costs()

    # ---- steps 2/3 split definitions
    is_last, oos_first = is_days[-1], oos_days[0]
    out["step2_is_window"] = {
        "days": len(is_days), "first": is_days[0], "last": is_last,
        "fraction_pct": len(is_days) / len(all_days) * 100.0,
        "purpose": "diagnosis and candidate selection only",
    }
    out["step3_oos_window"] = {
        "days": len(oos_days), "first": oos_first, "last": oos_days[-1],
        "fraction_pct": len(oos_days) / len(all_days) * 100.0,
        "includes_tick_size_change_2026_11_16": oos_first <= "2026-11-16" <= oos_days[-1],
        "held_out": True,
    }

    # ---- load tick reports
    tick_reports = {}
    for kind in ("full", "is", "oos", "fresh"):
        rep, p = load_tick_report(report_dir, name, kind)
        if rep is None:
            if run_missing:
                if kind == "full":
                    rep = run_tick_backtest(strategy_path, team, all_days, p,
                                            REPO_ROOT / "result_val_full")
                elif kind == "is":
                    rep = run_tick_backtest(strategy_path, team, is_days, p,
                                            REPO_ROOT / "result_val_is")
                elif kind == "oos":
                    rep = run_tick_backtest(strategy_path, team, oos_days, p,
                                            REPO_ROOT / "result_val_oos")
                else:
                    rep = run_fresh_process_per_day(strategy_path, team, all_days, p,
                                                    REPO_ROOT / "result_val_fresh")
            else:
                tick_reports[kind] = {"missing": True, "path": str(p)}
                continue
        tick_reports[kind] = {"missing": False, "path": str(p), **tick_summary(rep)}
        if kind == "fresh":
            tick_reports[kind]["days"] = len(all_days)
            tick_reports[kind]["first_day"] = all_days[0]
            tick_reports[kind]["last_day"] = all_days[-1]
        if kind == "full":
            tick_reports[kind]["avg_rt_per_20d"] = tick_reports[kind]["round_trips"] / max(1, len(all_days)) * 20
    out["tick_reports"] = tick_reports

    # ---- step 4 sensitivity reports
    specs = build_sensitivity_specs(strategy_path, baseline_path, report_dir,
                                    is_days, oos_days, all_days,
                                    REPO_ROOT / "result_val_sens")
    sens_rows = []
    for sp in specs:
        if sp["json_out"].exists():
            rep = json.loads(sp["json_out"].read_text(encoding="utf-8"))
            ts = tick_summary(rep)
            sens_rows.append({
                "param": sp["param"], "sign": sp["sign"], "mult": sp["mult"],
                "status": "done", "gates_passed": ts["gates_passed"],
                "common_pass": ts["common_pass"],
                "payoff": ts["expected_payoff"],
                "payoff_positive": ts["expected_payoff"] > 0,
                "return_pct": ts["return_pct"], "max_dd_pct": ts["max_dd_pct"],
                "path": str(sp["json_out"]),
            })
        elif run_missing:
            new_val = perturb_strategy_file(strategy_path, sp["param"], sp["mult"],
                                            sp["temp_file"])
            rep = run_tick_backtest(sp["temp_file"], sp["temp_file"].stem, all_days,
                                    sp["json_out"], sp["result_root"])
            ts = tick_summary(rep)
            sens_rows.append({
                "param": sp["param"], "sign": sp["sign"], "mult": sp["mult"],
                "new_value": new_val, "status": "done",
                "gates_passed": ts["gates_passed"], "common_pass": ts["common_pass"],
                "payoff": ts["expected_payoff"],
                "payoff_positive": ts["expected_payoff"] > 0,
                "return_pct": ts["return_pct"], "max_dd_pct": ts["max_dd_pct"],
                "path": str(sp["json_out"]),
            })
            if sp["temp_file"].exists():
                sp["temp_file"].unlink()
        else:
            sens_rows.append({"param": sp["param"], "sign": sp["sign"],
                              "mult": sp["mult"], "status": "not_run",
                              "path": str(sp["json_out"])})
    out["step4_sensitivity"] = {
        "rows": sens_rows,
        "all_pass": bool(sens_rows) and all(r.get("status") == "done" and
                                            r.get("common_pass") and r.get("payoff_positive")
                                            for r in sens_rows),
        "complete": all(r.get("status") == "done" for r in sens_rows),
    }

    # ---- daily base run
    full, fst, win_rows = run_daily_windows(book, frames, idx, dates, 1.0, True)
    out["daily_full"] = {k: fst[k] for k in
                         ("total", "bench", "excess", "dd", "bdd", "calmar", "exposure",
                          "rt", "payoff", "win_rate", "stocks", "traded")}
    out["daily_full"]["rt_per_year"] = (
        fst["rt"] / max(1e-9, (len(dates) - st.WARMUP) / 252.0)
    )

    # ---- step 5 sample size
    tick20 = {}
    for kind in ("is", "oos", "full"):
        tr = tick_reports.get(kind, {})
        if not tr.get("missing") and tr.get("days"):
            tick20[kind] = {
                "days": tr["days"], "round_trips": tr["round_trips"],
                "rt_per_20d": tr["round_trips"] / tr["days"] * 20.0,
                "meets_5_per_20d": tr["round_trips"] / tr["days"] * 20.0 >= 5.0,
            }
    out["step5_sample_size"] = {
        "daily_rt_per_year": out["daily_full"]["rt_per_year"],
        "daily_rt_target_100_per_year": out["daily_full"]["rt_per_year"] >= 100.0,
        "tick_rt_per_20d": tick20,
    }

    # ---- step 6 regimes, step 7 years
    out["step6_regimes"] = regime_performance(full, idx, dates)
    out["step7_years"] = yearly_performance(full, fst, idx, dates)

    # ---- step 8 real tick + fresh process
    full_rep = tick_reports.get("full", {})
    fresh_rep = tick_reports.get("fresh", {})
    out["step8_tick_live"] = {
        "full64_present": not full_rep.get("missing"),
        "full64_5of5": bool(full_rep.get("common_pass")),
        "full64_errors_zero": full_rep.get("missing") is not True and full_rep.get("errors") == 0,
        "full64_rt_match": full_rep.get("round_trip_result") == "MATCH",
        "fresh_present": not fresh_rep.get("missing"),
        "fresh_5of5": bool(fresh_rep.get("common_pass")),
        "fresh_errors_zero": fresh_rep.get("missing") is not True and fresh_rep.get("errors") == 0,
        "fresh_rt_match": fresh_rep.get("round_trip_result") == "MATCH",
    }

    # ---- step 9 cost stress (daily engine, full period)
    cost_rows = {}
    for factor in (1.5, 2.0):
        _, cs_fst, _ = run_daily_windows(book, frames, idx, dates, factor, False)
        cost_rows[str(factor)] = {
            "round_trip_cost_pct": DAILY_COST * factor * 100.0,
            **{k: cs_fst[k] for k in ("total", "excess", "dd", "calmar",
                                      "payoff", "win_rate", "rt")},
        }
    out["step9_cost_stress"] = cost_rows

    # ---- step 10 Monte Carlo from OOS 20-day closed lots
    overrides = result_overrides or {}
    oos_dir = find_result_dir(team, "oos", overrides.get("oos"))
    if oos_dir is None:
        oos_dir = find_result_dir(team, "full", overrides.get("full"))
    mc = {"available": False, "label": str(oos_dir) if oos_dir else "missing"}
    if oos_dir is not None:
        lots = replay_lots_from_log(oos_dir / f"{team}_transaction_log.csv")
        pnls = [l["pnl"] for l in lots if l["closed_flag"]]
        mc = bootstrap_payoff(pnls, str(oos_dir))
    out["step10_monte_carlo"] = mc

    # ---- step 11 walk-forward daily windows
    ws = window_summary(win_rows)
    # independent windows (step = 20)
    starts = list(range(st.WARMUP, len(dates) - st.WINDOW + 1, st.WINDOW))
    indep_rows = []
    old = (st.ROUND_TRIP_COST, st.SIDE_COST)
    st.ROUND_TRIP_COST, st.SIDE_COST = DAILY_COST, DAILY_COST / 2.0
    try:
        for s in starts:
            res = st.run(book, frames, idx, dates, s, s + st.WINDOW)
            stt = st.stats(res["navs"], idx.close[s:s + st.WINDOW],
                           res["exposure"], res["rt_pnls"], res["traded"])
            stt["stocks"] = res["stocks"]
            indep_rows.append({**stt, "gates": st.gates(stt)})
    finally:
        st.ROUND_TRIP_COST, st.SIDE_COST = old
    out["step11_walk_forward"] = {"overlapping": ws,
                                  "independent": window_summary(indep_rows)}

    # ---- IS exit diagnosis (step 2 detail)
    is_dir = find_result_dir(team, "is", overrides.get("is"))
    out["step2_is_diagnostic"] = (
        exit_breakdown(strategy_path, is_last, is_dir) if is_dir else None
    )

    # ---- overall verdict on key checks
    oos = tick_reports.get("oos", {})
    keys = {
        "oos_20d_5of5": bool(oos.get("common_pass")),
        "full_64d_5of5": bool(full_rep.get("common_pass")),
        "fresh_per_day_5of5": bool(fresh_rep.get("common_pass")),
        "sensitivity_20pct_pass": bool(out["step4_sensitivity"]["all_pass"]),
        "tick_errors_zero": (not oos.get("missing") and oos.get("errors") == 0 and
                             not full_rep.get("missing") and full_rep.get("errors") == 0 and
                             not fresh_rep.get("missing") and fresh_rep.get("errors") == 0),
    }
    out["key_checks"] = keys
    out["candidate_passes_all_key_checks"] = all(keys.values())
    return out


# --------------------------------------------------------------- reporting
def fmt(v, nd=2):
    if v is None:
        return "n/a"
    if isinstance(v, bool):
        return "PASS" if v else "FAIL"
    if isinstance(v, float):
        return f"{v:.{nd}f}"
    return str(v)


def print_report(d: dict, b: dict | None):
    print(f"\n=== 11-Step Validation: {d['name']} ===")
    s1 = d["step1_costs"]
    print(f"[1] Costs: fee/side {s1['fee_per_side_pct']:.5f}% (commission {s1['commission_rate']*100:.3f}% + {s1['vat']*100:.0f}% VAT); "
          f"RT fee {s1['fee_round_trip_pct']:.5f}%; tick sample RT with 1-tick slip {s1['sample_tick_round_trip_cost_pct']:.4f}%; "
          f"daily RT model {s1['daily_round_trip_cost_pct']:.2f}%; swap {s1['swap']} -> {fmt(s1['pass'])}")
    s2 = d["step2_is_window"]
    print(f"[2] IS: {s2['days']} days ({s2['first']} -> {s2['last']}, {s2['fraction_pct']:.1f}%) diagnosis only")
    s3 = d["step3_oos_window"]
    print(f"[3] OOS: {s3['days']} days ({s3['first']} -> {s3['last']}, {s3['fraction_pct']:.1f}%), "
          f"tick-size change inside: {s3['includes_tick_size_change_2026_11_16']}")
    tr = d["tick_reports"]
    for k in ("is", "oos", "full", "fresh"):
        t = tr.get(k, {})
        if t.get("missing"):
            print(f"    tick {k}: NOT RUN ({t.get('path')})")
        else:
            print(f"    tick {k}: {t['days']}d {t['gates_passed']}/5 pass={t['common_pass']} "
                  f"ret={t['return_pct']:.4f}% exc={t['excess_pct']:.4f}% dd={t['max_dd_pct']:.2f}% "
                  f"exp={t['avg_exposure']:.4f} rt={t['round_trips']} win={t['win_rate']:.2f}% "
                  f"payoff={t['expected_payoff']:.2f} err={t['errors']} rtcheck={t['round_trip_result']}")
    print("[4] Sensitivity +/-20% on 64-day ticks:")
    for r in d["step4_sensitivity"]["rows"]:
        if r["status"] == "not_run":
            print(f"    {r['param']} {r['sign']}: NOT RUN")
        else:
            print(f"    {r['param']} {r['sign']}: pass={r['gates_passed']}/5 payoff={r['payoff']:.2f} "
                  f"ret={r['return_pct']:.4f}% dd={r['max_dd_pct']:.2f}% "
                  f"=> {'PASS' if r['common_pass'] and r['payoff_positive'] else 'FAIL'}")
    print(f"    sensitivity all pass: {fmt(d['step4_sensitivity']['all_pass'])}")
    s5 = d["step5_sample_size"]
    print(f"[5] Sample size: daily RT/year={s5['daily_rt_per_year']:.1f} (target>=100: {fmt(s5['daily_rt_target_100_per_year'])})")
    for k, v in s5["tick_rt_per_20d"].items():
        print(f"    tick {k}: {v['rt_per_20d']:.1f} RT/20d (>=5: {fmt(v['meets_5_per_20d'])})")
    print("[6] Daily regime performance:")
    for k, v in d["step6_regimes"].items():
        print(f"    {k:<9} {v['days']:>3}d ret={v['return_pct']:+.2f}% bm={v['benchmark_pct']:+.2f}% "
              f"excess={v['excess_pct']:+.2f}% dd={v['max_dd_pct']:.2f}%")
    print("[7] Daily yearly performance (partial years flagged):")
    for k, v in d["step7_years"].items():
        print(f"    {k}: {v['days']}d complete={v['complete_year']} ret={v['return_pct']:+.2f}% "
              f"bm={v['benchmark_pct']:+.2f}% excess={v['excess_pct']:+.2f}% dd={v['max_dd_pct']:.2f}% "
              f"calmar={v['calmar']:+.2f}")
    s8 = d["step8_tick_live"]
    print(f"[8] Real tick + fresh process: full64 5/5={fmt(s8['full64_5of5'])} err0={fmt(s8['full64_errors_zero'])} "
          f"rt={s8['full64_rt_match']}; fresh 5/5={fmt(s8['fresh_5of5'])} "
          f"err0={fmt(s8['fresh_errors_zero'])} rt={s8['fresh_rt_match']}")
    print("[9] Cost stress (daily engine, full period):")
    for k, v in d["step9_cost_stress"].items():
        print(f"    {k}x ({v['round_trip_cost_pct']:.2f}% RT): ret={v['total']:+.2f}% excess={v['excess']:+.2f}% "
              f"dd={v['dd']:.2f}% payoff={v['payoff']:.2f} win={v['win_rate']:.1f}% rt={v['rt']}")
    mc = d["step10_monte_carlo"]
    if mc.get("available"):
        print(f"[10] Monte Carlo ({mc['n_trades']} OOS trades, {mc['resamples']} resamples): "
              f"P(payoff>0)={mc['prob_payoff_gt_0']*100:.1f}% mean={mc['mean_payoff']:.2f} "
              f"p95 worst DD={mc['p95_worst_dd_pct']:.2f}%")
    else:
        print(f"[10] Monte Carlo: NOT AVAILABLE ({mc.get('label')})")
    wf = d["step11_walk_forward"]
    o = wf["overlapping"]
    ind = wf["independent"]
    print(f"[11] Walk-forward daily 20d: overlapping {o.get('windows')} win 5/5={o.get('all5_pass_pct',0):.1f}% "
          f"payoff={o['pass_rate_pct'].get('payoff',0):.1f}% medCalmar={o.get('median_calmar',0):+.3f}; "
          f"independent {ind.get('windows')} win 5/5={ind.get('all5_pass_pct',0):.1f}% "
          f"payoff={ind['pass_rate_pct'].get('payoff',0):.1f}%")
    diag = d.get("step2_is_diagnostic")
    if diag:
        print(f"[2-detail] IS exits: {diag['closed_lots']} lots, payoff={diag['expected_payoff']:.2f} THB")
        for k, v in diag["by_cause"].items():
            print(f"    {k}: n={v['count']} win={v['win_rate_pct']:.1f}% avg={v['avg_pnl']:.2f} total={v['total_pnl']:.2f}")
    print("Key checks:", {k: ("PASS" if v else "FAIL") for k, v in d["key_checks"].items()})
    print("Candidate passes all key checks:", fmt(d["candidate_passes_all_key_checks"]))


def main() -> int:
    ap = argparse.ArgumentParser(description="KGI 11-step validation checklist runner")
    ap.add_argument("--strategy", type=Path, required=True)
    ap.add_argument("--team", type=str, default=None)
    ap.add_argument("--baseline", type=Path, default=None)
    ap.add_argument("--report-dir", type=Path, default=DEFAULT_TICK_REPORT_DIR)
    ap.add_argument("--json-out", type=Path, default=None)
    ap.add_argument("--is-fraction", type=float, default=0.69)
    ap.add_argument("--run-missing", action="store_true",
                    help="Run missing tick reports sequentially (slow).")
    ap.add_argument("--result-is", type=Path, default=None)
    ap.add_argument("--result-oos", type=Path, default=None)
    ap.add_argument("--result-full", type=Path, default=None)
    args = ap.parse_args()

    strategy_path = args.strategy if args.strategy.is_absolute() else REPO_ROOT / args.strategy
    if not strategy_path.exists():
        raise SystemExit(f"Strategy not found: {strategy_path}")
    cls, name = load_strategy(strategy_path)
    team = args.team or name
    report_dir = args.report_dir if args.report_dir.is_absolute() else REPO_ROOT / args.report_dir
    is_days, oos_days, all_days = split_days(args.is_fraction)

    baseline_path = args.baseline
    if baseline_path is not None and not baseline_path.is_absolute():
        baseline_path = REPO_ROOT / baseline_path
    if baseline_path is None:
        default_base = REPO_ROOT / "research" / "DefensiveCoreV3.py"
        if default_base.exists() and default_base.resolve() != strategy_path.resolve():
            baseline_path = default_base

    result = evaluate(
        strategy_path, team, report_dir, baseline_path,
        is_days, oos_days, all_days, args.run_missing,
        {"is": args.result_is, "oos": args.result_oos, "full": args.result_full},
    )
    base_result = None
    if baseline_path is not None and baseline_path.resolve() != strategy_path.resolve():
        bcls, bname = load_strategy(baseline_path)
        base_result = evaluate(
            baseline_path, bname, report_dir, None,
            is_days, oos_days, all_days, args.run_missing,
            {"is": None, "oos": None, "full": None},
        )
    result["baseline"] = base_result
    print_report(result, base_result)
    if args.json_out:
        p = args.json_out if args.json_out.is_absolute() else REPO_ROOT / args.json_out
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
        print(f"\nSaved JSON to {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
