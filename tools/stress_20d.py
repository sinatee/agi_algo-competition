#!/usr/bin/env python3
"""Rolling 20-trading-day stress test for the Common Criteria gates.

Why
---
The competition runs for about 20 trading days. The 758 daily bars in
``marketInfo/daily_history`` give about 120 windows of 20 days, so we can
count how often a design passes all five gates in a window of the same
length as the real competition.

Model (daily bars only, no tick data)
------------------------------------
- 6 to 8 slots, weekly rebalance on the first trading day of a new ISO week.
- Ranking: 60-day realised volatility, calmest first, trend veto below
  SMA50 * 0.95 (the DefensiveCoreV2 rule).
- Sizes: 1 / vol60 inside the exposure target.
- Exposure: 55% when SET50 is under its SMA20, 65% when above.
- Exits: +2.5% take profit, -5% stop loss, checked on the daily close,
  plus rotation when a name leaves the basket.
- Costs: 0.35% per full round trip (0.175% per side).
- Decisions use bars strictly before the decision day. No lookahead.

Known limit: a daily close is not an intraday trigger. The tick simulator
fills at the first touch of the level, so this model is an approximation.
Use it to compare designs and count gate risk, not as a tick backtest.

Usage
-----
    python tools/stress_20d.py
    python tools/stress_20d.py --out research/results/stress_20d.md
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "marketInfo" / "daily_history"
INDEX_SYMBOL = "SET50"

ROUND_TRIP_COST = 0.0035
SIDE_COST = ROUND_TRIP_COST / 2.0

MIN_PRICE = 10.0
MIN_ADV20 = 100_000_000.0
MIN_HIST = 120
WARMUP = 130
START_CAPITAL = 10_000_000.0
BAND = 0.01
TRADING_DAYS = 252

WINDOW = 20
STEP = 5


# --------------------------------------------------------------------- data
class Series:
    def __init__(self, frame: pd.DataFrame):
        frame = frame.dropna(subset=["Close"]).sort_values("Date")
        self.dates = frame["Date"].to_numpy(dtype="datetime64[D]")
        self.close = frame["Close"].to_numpy(dtype=float)
        self.volume = frame["Volume"].to_numpy(dtype=float)

    def n_before(self, day) -> int:
        return int(np.searchsorted(self.dates, day, side="left"))

    def bars(self, day):
        n = self.n_before(day)
        return self.close[:n], self.volume[:n]

    def last_close(self, day) -> float:
        idx = int(np.searchsorted(self.dates, day, side="right")) - 1
        return float(self.close[idx]) if idx >= 0 else float("nan")


def load_all():
    if not DATA_DIR.exists():
        raise SystemExit(f"Missing data folder: {DATA_DIR}")
    frames = {}
    for path in sorted(DATA_DIR.glob("*.csv")):
        frame = pd.read_csv(path, parse_dates=["Date"])
        if "Close" not in frame.columns or len(frame) < MIN_HIST:
            continue
        frames[path.stem] = Series(frame)
    if INDEX_SYMBOL not in frames:
        raise SystemExit(f"Missing {INDEX_SYMBOL}.csv in {DATA_DIR}")
    return frames


def regimes_of(index_close: np.ndarray) -> np.ndarray:
    out = np.full(len(index_close), "Sideways", dtype=object)
    if len(index_close) > 60:
        ret60 = np.full(len(index_close), np.nan)
        ret60[60:] = index_close[60:] / index_close[:-60] - 1.0
        out[ret60 > 0.05] = "Bull"
        out[ret60 < -0.05] = "Bear"
    return out


# ---------------------------------------------------------------- features
def cross_section(frames, day):
    rows = {}
    for sym, ser in frames.items():
        if sym == INDEX_SYMBOL:
            continue
        close, volume = ser.bars(day)
        if len(close) < MIN_HIST or close[-1] < MIN_PRICE:
            continue
        adv20 = float(np.mean(close[-20:] * volume[-20:]))
        if not np.isfinite(adv20) or adv20 < MIN_ADV20:
            continue
        vol60 = float(np.std(np.diff(np.log(close[-61:]))) * math.sqrt(TRADING_DAYS))
        if not np.isfinite(vol60) or vol60 <= 0:
            continue
        rows[sym] = {
            "vol60": vol60,
            "sma50": float(np.mean(close[-50:])),
            "adv20": adv20,
        }
    return rows


def index_above_sma20(index_series, day):
    close, _ = index_series.bars(day)
    if len(close) < 21:
        return False
    return close[-1] >= float(np.mean(close[-20:]))


# ----------------------------------------------------------------- designs
class Book:
    """One design: slot count, rank buffer, take profit and stop loss."""

    def __init__(self, name, slots=6, buffer=0, tp=0.025, sl=-0.05):
        self.name = name
        self.slots = slots
        self.buffer = buffer
        self.tp = tp
        self.sl = sl

    def targets(self, frames, index_series, day, held):
        rows = cross_section(frames, day)
        if not rows:
            return {}
        calm = sorted(rows.items(), key=lambda kv: kv[1]["vol60"])
        calm = [s for s, _ in calm]
        vetoed = [s for s in calm if rows[s]["sma50"] and
                  frames[s].last_close(day) > rows[s]["sma50"] * 0.95]
        order = vetoed + [s for s in calm if s not in vetoed]
        if self.buffer <= 0:
            picks = order[: self.slots]
        else:
            keep = [s for s in order[: self.slots + self.buffer] if s in held]
            picks = keep[: self.slots]
            for s in order:
                if len(picks) >= self.slots:
                    break
                if s not in picks:
                    picks.append(s)
        if not picks:
            return {}
        exposure = 0.65 if index_above_sma20(index_series, day) else 0.55
        inv = {s: 1.0 / rows[s]["vol60"] for s in picks}
        total = sum(inv.values())
        return {s: exposure * inv[s] / total for s in picks}


# ------------------------------------------------------------------ engine
def _sell(books, cash, sym, qty, price, rt_pnls):
    """Sell qty from sym, matching FIFO lots. Returns new cash."""
    cash += qty * price * (1 - SIDE_COST)
    queue = books.get(sym, [])
    left = qty
    while left > 0 and queue:
        lot = queue[0]
        take = min(left, lot["qty"])
        pnl = take * (price * (1 - SIDE_COST) - lot["price"] * (1 + SIDE_COST))
        lot["qty"] -= take
        left -= take
        if lot["qty"] <= 1e-9:
            queue.pop(0)
            rt_pnls.append(pnl)
    if not queue:
        books.pop(sym, None)
    return cash


def run(book, frames, index_series, dates, s, e):
    books, cash = {}, START_CAPITAL
    navs, exposures = [], []
    rt_pnls, traded, stocks = [], 0.0, set()
    last_week = None
    target = {}

    for i in range(s, e):
        day = dates[i]
        prices = {sym: ser.last_close(day) for sym, ser in frames.items()}

        def value_of():
            return cash + sum(
                lot["qty"] * prices[sym]
                for sym, lots in books.items()
                for lot in lots
                if sym in prices and np.isfinite(prices[sym])
            )

        nav = value_of()
        sold_today = set()

        # ---- take profit / stop loss on the daily close -------------------
        for sym in list(books):
            px = prices.get(sym)
            if px is None or not np.isfinite(px) or px <= 0:
                continue
            lots = books[sym]
            qty = sum(l["qty"] for l in lots)
            cost = sum(l["qty"] * l["price"] for l in lots) / qty if qty > 0 else 0.0
            if cost <= 0:
                continue
            ret = px / cost - 1.0
            if ret >= book.tp or ret <= book.sl:
                cash = _sell(books, cash, sym, qty, px, rt_pnls)
                traded += qty * px
                sold_today.add(sym)

        # ---- weekly rebalance --------------------------------------------
        ts = pd.Timestamp(day)
        iso = ts.isocalendar()
        week = (int(iso.year), int(iso.week))
        if week != last_week:
            last_week = week
            held = {s for s, lots in books.items() if sum(l["qty"] for l in lots) > 0}
            new_target = book.targets(frames, index_series, day, held)
            if new_target:
                gross = sum(new_target.values())
                if gross > 1.0:
                    new_target = {s: w / gross for s, w in new_target.items()}
                target = new_target

                # sells first: names that left the basket
                for sym in list(books):
                    if sym in target:
                        continue
                    px = prices.get(sym)
                    qty = sum(l["qty"] for l in books[sym])
                    if qty <= 0:
                        books.pop(sym, None)
                        continue
                    if px is None or not np.isfinite(px) or px <= 0:
                        continue
                    cash = _sell(books, cash, sym, qty, px, rt_pnls)
                    traded += qty * px
                    stocks.add(sym)

        # ---- refill to target, every day (DefensiveCoreV2 checks every bar)
        nav_now = value_of()
        for sym in sorted(target):
            px = prices.get(sym)
            if px is None or not np.isfinite(px) or px <= 0:
                continue
            if sym in sold_today:
                continue
            have = sum(l["qty"] for l in books.get(sym, []))
            desired_value = nav_now * target[sym]
            desired = int(desired_value / (px * (1 + SIDE_COST)))
            deficit_value = (desired - have) * px
            if deficit_value < 0.10 * desired_value:
                continue
            qty = desired - have
            cost = qty * px * (1 + SIDE_COST)
            if cost > cash:
                qty = int(cash / (px * (1 + SIDE_COST)))
                if qty <= 0 or qty * px < BAND * nav_now:
                    continue
                cost = qty * px * (1 + SIDE_COST)
            cash -= cost
            traded += qty * px
            books.setdefault(sym, []).append({"qty": qty, "price": px})
            stocks.add(sym)

        nav = value_of()
        navs.append(nav)
        exposures.append(1.0 - cash / nav if nav > 0 else 0.0)

    return {
        "navs": np.array(navs),
        "exposure": np.array(exposures),
        "rt_pnls": rt_pnls,
        "traded": traded,
        "stocks": len(stocks),
    }


def stats(navs, bench_close, exposure, rt_pnls, traded):
    if len(navs) == 0:
        return None
    base = START_CAPITAL
    total = float(navs[-1] / base - 1.0)
    peak = np.maximum.accumulate(np.concatenate([[base], navs]))
    dd = float(-(np.concatenate([[base], navs]) / peak - 1.0).min())
    bbase = float(bench_close[0])
    btotal = float(bench_close[-1] / bbase - 1.0)
    bnav = np.concatenate([[bbase], bench_close]) / bbase
    bdd = float(-(bnav / np.maximum.accumulate(bnav) - 1.0).min())
    calmar = total / dd if dd > 0 else 0.0
    payoff = float(np.mean(rt_pnls)) if rt_pnls else 0.0
    wins = sum(1 for p in rt_pnls if p > 0)
    win_rate = wins / len(rt_pnls) if rt_pnls else 0.0
    return dict(
        total=total * 100.0,
        bench=btotal * 100.0,
        excess=(total - btotal) * 100.0,
        dd=dd * 100.0,
        bdd=bdd * 100.0,
        calmar=calmar,
        exposure=float(np.mean(exposure)),
        rt=len(rt_pnls),
        payoff=payoff,
        win_rate=win_rate * 100.0,
        stocks=0,
        traded=traded,
    )


def gates(st):
    return {
        "stocks5": st["stocks"] >= 5,
        "dd": st["dd"] < 1.5 * st["bdd"],
        "rt5": st["rt"] >= 5,
        "exposure": st["exposure"] >= 0.50,
        "payoff": st["payoff"] > 0,
    }


def summarize(rows, label):
    """Aggregate window rows into a gate table."""
    keys = ["stocks5", "dd", "rt5", "exposure", "payoff"]
    n = len(rows)
    pass_rate = {k: sum(r["gates"][k] for r in rows) / n * 100.0 for k in keys}
    all5 = sum(all(r["gates"][k] for k in keys) for r in rows) / n * 100.0
    med = lambda xs: float(np.median(xs)) if xs else float("nan")  # noqa: E731
    return dict(
        label=label,
        n=n,
        pass_rate=pass_rate,
        all5=all5,
        med_calmar=med([r["calmar"] for r in rows]),
        med_win=med([r["win_rate"] for r in rows]),
        med_total=med([r["total"] for r in rows]),
        med_rt=med([r["rt"] for r in rows]),
        med_exposure=med([r["exposure"] for r in rows]),
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    frames = load_all()
    index_series = frames[INDEX_SYMBOL]
    dates = index_series.dates
    regimes = regimes_of(index_series.close)

    designs = [
        Book("V2"),
        Book("V2_s7", slots=7),
        Book("V2_s8", slots=8),
        Book("V2_hyst", slots=6, buffer=6),
        Book("V2_s7_hyst", slots=7, buffer=3),
        Book("V2_tp15", tp=0.015),
        Book("V2_tp15_hyst", slots=6, buffer=6, tp=0.015),
        Book("V2_sl35", sl=-0.035),
        Book("V2_tp30", tp=0.030),
        Book("V2_tp40", tp=0.040),
        Book("V2_sl60", sl=-0.060),
        Book("V2_tp40_sl40", tp=0.040, sl=-0.040),
        Book("V2_hyst_tp40", slots=6, buffer=6, tp=0.040),
        Book("V2_s7_hyst_tp40", slots=7, buffer=3, tp=0.040),
        Book("V2_tp20", tp=0.020),
        Book("V2_tp20_sl40", tp=0.020, sl=-0.040),
        Book("V2_tp25_sl40", tp=0.025, sl=-0.040),
    ]

    starts = list(range(WARMUP, len(dates) - WINDOW + 1, STEP))
    print(f"Windows: {len(starts)} x {WINDOW} days, step {STEP}\n")

    lines = []
    lines.append("# Rolling 20-day gate stress test (daily bars)\n")
    lines.append(
        f"Data: `marketInfo/daily_history`, {str(dates[WARMUP])[:10]} to "
        f"{str(dates[-1])[:10]}. {len(starts)} windows of {WINDOW} trading days, "
        f"step {STEP} days. Costs {ROUND_TRIP_COST * 100:.2f}% per round trip. "
        "Take profit and stop loss are checked on the daily close, not on ticks. "
        "No lookahead.\n"
    )

    all_rows = {}
    for book in designs:
        rows = []
        for s in starts:
            e = s + WINDOW
            res = run(book, frames, index_series, dates, s, e)
            st = stats(res["navs"], index_series.close[s:e], res["exposure"],
                       res["rt_pnls"], res["traded"])
            if st is None:
                continue
            st["stocks"] = res["stocks"]
            st["gates"] = gates(st)
            window_regimes = regimes[s:e]
            st["regime"] = max(set(window_regimes), key=list(window_regimes).count)
            st["start"] = str(dates[s])[:10]
            rows.append(st)
        all_rows[book.name] = rows
        print(f"{book.name}: {len(rows)} windows")

    # ---- overall table
    lines.append("\n## Gate pass rate across all windows\n")
    lines.append("| Design | 5/5 pass | Stocks >= 5 | Max DD < 1.5x BM | RT >= 5 | Exposure >= 50% | Payoff > 0 |")
    lines.append("|---|---|---|---|---|---|---|")
    overall = {}
    for book in designs:
        sm = summarize(all_rows[book.name], book.name)
        overall[book.name] = sm
        pr = sm["pass_rate"]
        lines.append(
            f"| {book.name} | {sm['all5']:.1f}% | {pr['stocks5']:.1f}% | {pr['dd']:.1f}% | "
            f"{pr['rt5']:.1f}% | {pr['exposure']:.1f}% | {pr['payoff']:.1f}% |"
        )

    lines.append("\n## Median window quality\n")
    lines.append("| Design | Median Calmar | Median Win Rate | Median Total Return | Median RT | Median Exposure |")
    lines.append("|---|---|---|---|---|---|")
    for book in designs:
        sm = overall[book.name]
        lines.append(
            f"| {book.name} | {sm['med_calmar']:+.3f} | {sm['med_win']:.1f}% | "
            f"{sm['med_total']:+.2f}% | {sm['med_rt']:.0f} | {sm['med_exposure']:.3f} |"
        )

    # ---- which gate blocks the 5/5 most often
    lines.append("\n## Why a window fails (share of all windows)\n")
    lines.append(
        "A gate that fails together with another gate is counted in both rows. "
        "`only` means that gate was the single blocker.\n"
    )
    lines.append("| Design | Stocks >= 5 | DD gate | RT >= 5 | Exposure | Payoff > 0 | Payoff only | RT only |")
    lines.append("|---|---|---|---|---|---|---|---|")
    keys = ["stocks5", "dd", "rt5", "exposure", "payoff"]
    for book in designs:
        rows = all_rows[book.name]
        n = len(rows)

        def any_fail(k):
            return sum(not r["gates"][k] for r in rows) / n * 100.0

        def only_fail(k):
            return sum(
                not r["gates"][k] and all(r["gates"][j] for j in keys if j != k)
                for r in rows
            ) / n * 100.0

        lines.append(
            f"| {book.name} | {any_fail('stocks5'):.1f}% | {any_fail('dd'):.1f}% | "
            f"{any_fail('rt5'):.1f}% | {any_fail('exposure'):.1f}% | "
            f"{any_fail('payoff'):.1f}% | {only_fail('payoff'):.1f}% | {only_fail('rt5'):.1f}% |"
        )

    # ---- independent windows (no overlap): step = WINDOW
    lines.append("\n## Independent windows only (step = 20 days, no overlap)\n")
    lines.append(
        f"The {len(starts)} windows above overlap, so they are not independent. These "
        f"{len([s for s in starts if (s - WARMUP) % WINDOW == 0])} windows do not overlap.\n"
    )
    lines.append("| Design | Windows | 5/5 pass | RT >= 5 | Payoff > 0 | Median Calmar |")
    lines.append("|---|---|---|---|---|---|")
    for book in designs:
        rows = [
            r for r, s in zip(all_rows[book.name], starts)
            if (s - WARMUP) % WINDOW == 0
        ]
        sm = summarize(rows, book.name)
        lines.append(
            f"| {book.name} | {sm['n']} | {sm['all5']:.1f}% | {sm['pass_rate']['rt5']:.1f}% | "
            f"{sm['pass_rate']['payoff']:.1f}% | {sm['med_calmar']:+.3f} |"
        )

    # ---- regime breakdown
    for reg in ("Bull", "Sideways", "Bear"):
        lines.append(f"\n## {reg} windows\n")
        lines.append("| Design | Windows | 5/5 pass | Stocks >= 5 | DD gate | RT >= 5 | Exposure | Payoff > 0 | Median Calmar |")
        lines.append("|---|---|---|---|---|---|---|---|---|")
        for book in designs:
            rows = [r for r in all_rows[book.name] if r["regime"] == reg]
            if not rows:
                lines.append(f"| {book.name} | 0 | - | - | - | - | - | - | - |")
                continue
            sm = summarize(rows, book.name)
            pr = sm["pass_rate"]
            lines.append(
                f"| {book.name} | {sm['n']} | {sm['all5']:.1f}% | {pr['stocks5']:.1f}% | "
                f"{pr['dd']:.1f}% | {pr['rt5']:.1f}% | {pr['exposure']:.1f}% | "
                f"{pr['payoff']:.1f}% | {sm['med_calmar']:+.3f} |"
            )

    # ---- full 628-day check with the same engine
    lines.append("\n## Full 628-day check, same engine\n")
    lines.append("| Design | Total Return | Benchmark | Excess | Max DD | Bear DD | Calmar | H1 | H2 | Avg Exposure | Round-Trips | Payoff (THB) | Win Rate |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    full = {}
    full_half = len(dates[WARMUP:]) // 2
    for book in designs:
        res = run(book, frames, index_series, dates, WARMUP, len(dates))
        st = stats(res["navs"], index_series.close[WARMUP:], res["exposure"],
                   res["rt_pnls"], res["traded"])
        st["stocks"] = res["stocks"]
        full[book.name] = st
        navs = res["navs"]
        half_nav = navs[full_half] if len(navs) > full_half else navs[-1]
        h1 = half_nav / START_CAPITAL - 1.0
        h2 = navs[-1] / half_nav - 1.0
        bear_mask = regimes[WARMUP: len(dates)] == "Bear"
        bnav = navs[bear_mask]
        bear_dd = float(-(bnav / np.maximum.accumulate(bnav) - 1.0).min()) if len(bnav) else 0.0
        lines.append(
            f"| {book.name} | {st['total']:+.2f}% | {st['bench']:+.2f}% | {st['excess']:+.2f}% | "
            f"{st['dd']:.2f}% | {bear_dd * 100.0:.2f}% | {st['calmar']:+.2f} | "
            f"{h1 * 100.0:+.2f}% | {h2 * 100.0:+.2f}% | {st['exposure']:.3f} | "
            f"{st['rt']} | {st['payoff']:.2f} | {st['win_rate']:.1f}% |"
        )

    text = "\n".join(lines) + "\n"
    print("\n" + text)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
        print(f"Saved to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
