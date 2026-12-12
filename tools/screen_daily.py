#!/usr/bin/env python3
"""Daily-bar screener for defensive portfolio designs.

Why
---
The tick simulator only has 16 days. 16 days cannot tell a real edge from
luck. This tool uses the 758 daily bars in ``marketInfo/daily_history``
(2023-09-21 -> 2026-11-06) to compare designs across many market regimes.

Model
-----
- Long-only, cash allowed, weekly rebalance on the first trading day of a
  new ISO week.
- Decisions use bars strictly before the decision day (no lookahead).
- Costs: 0.35% charged on the notional of a full round trip, so 0.175% per
  side, applied to every trade.
- No intraday rules (take profit, stop loss). This tool ranks designs, it
  does not replace the tick backtest.

Usage
-----
    python tools/screen_daily.py
    python tools/screen_daily.py --out research/results/screen_daily.md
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
SLOTS = 6
WARMUP = 130

BEAR_EXPOSURE = 0.55
BULL_EXPOSURE = 0.65
VOL_TARGET = 0.10
VOL_TARGET_MIN = 0.55
VOL_TARGET_MAX = 0.75

TRADING_DAYS = 252
START_CAPITAL = 10_000_000.0
BAND = 0.01  # no-trade band, as a share of NAV


# --------------------------------------------------------------------- data
class Series:
    """One symbol, sorted by date, with fast 'bars before day X' slicing."""

    def __init__(self, frame: pd.DataFrame):
        frame = frame.dropna(subset=["Close"]).sort_values("Date")
        self.dates = frame["Date"].to_numpy(dtype="datetime64[D]")
        self.close = frame["Close"].to_numpy(dtype=float)
        self.volume = frame["Volume"].to_numpy(dtype=float)

    def n_before(self, day: np.datetime64) -> int:
        return int(np.searchsorted(self.dates, day, side="left"))

    def bars(self, day: np.datetime64):
        n = self.n_before(day)
        return self.close[:n], self.volume[:n]


def load_all():
    if not DATA_DIR.exists():
        raise SystemExit(f"Missing data folder: {DATA_DIR}")
    frames = {}
    for path in sorted(DATA_DIR.glob("*.csv")):
        frame = pd.read_csv(path, parse_dates=["Date"])
        if "Close" not in frame.columns:
            continue
        frames[path.stem] = Series(frame)
    if INDEX_SYMBOL not in frames:
        raise SystemExit(f"Missing {INDEX_SYMBOL}.csv in {DATA_DIR}")
    return frames


# ----------------------------------------------------------------- regimes
def classify_regimes(index_close: np.ndarray, dates: np.ndarray) -> np.ndarray:
    """Label every day Bull / Bear / Sideways from the index 60-day return."""
    out = np.full(len(index_close), "Sideways", dtype=object)
    ret60 = np.full(len(index_close), np.nan)
    ret60[60:] = index_close[60:] / index_close[:-60] - 1.0
    out[ret60 > 0.05] = "Bull"
    out[ret60 < -0.05] = "Bear"
    return out


# ---------------------------------------------------------------- features
def features_at(frames, day):
    """Cross-section at a decision day. Uses bars strictly before `day`."""
    rows = {}
    for sym, series in frames.items():
        if sym == INDEX_SYMBOL:
            continue
        close, volume = series.bars(day)
        if len(close) < MIN_HIST:
            continue
        if close[-1] < MIN_PRICE:
            continue

        adv20 = float(np.mean(close[-20:] * volume[-20:]))
        if not np.isfinite(adv20) or adv20 < MIN_ADV20:
            continue

        logret = np.diff(np.log(close[-61:]))
        vol10 = float(np.std(logret[-10:]) * math.sqrt(TRADING_DAYS))
        vol20 = float(np.std(logret[-20:]) * math.sqrt(TRADING_DAYS))
        vol60 = float(np.std(logret) * math.sqrt(TRADING_DAYS))
        if not np.isfinite(vol60) or vol60 <= 0:
            continue

        rows[sym] = {
            "close": float(close[-1]),
            "vol10": vol10,
            "vol20": vol20,
            "vol60": vol60,
            "sma50": float(np.mean(close[-50:])),
            "ret20": float(close[-1] / close[-21] - 1.0) if len(close) > 21 else 0.0,
        }
    return rows


def index_state(index_series: Series, day):
    close, _ = index_series.bars(day)
    if len(close) < 21:
        return 0.0, 0.0, False
    sma20 = float(np.mean(close[-20:]))
    ret20 = float(close[-1] / close[-21] - 1.0) if len(close) > 21 else 0.0
    vol20 = float(np.std(np.diff(np.log(close[-21:]))) * math.sqrt(TRADING_DAYS))
    return sma20, ret20, close[-1] >= sma20


def low_vol_picks(rows, slots=SLOTS, vol_key="vol60", need_rs=False, index_ret20=0.0):
    """Calmest names first. The trend veto only drops names breaking down."""
    calm = sorted(rows.items(), key=lambda kv: kv[1][vol_key])
    calm = [s for s, _ in calm]
    picks = [s for s in calm if rows[s]["close"] > rows[s]["sma50"] * 0.95]
    if need_rs:
        strong = [s for s in picks if rows[s]["ret20"] > index_ret20]
        if len(strong) >= slots:
            picks = strong
    picks = picks[:slots]
    for sym in calm:
        if len(picks) >= slots:
            break
        if sym not in picks:
            picks.append(sym)
    return picks


# ----------------------------------------------------------------- designs
def design_baseline(frames, index_series, day):
    rows = features_at(frames, day)
    sma20, _, above = index_state(index_series, day)
    exposure = BULL_EXPOSURE if above else BEAR_EXPOSURE
    picks = low_vol_picks(rows, vol_key="vol60")
    return {s: exposure / len(picks) for s in picks} if picks else {}


def design_lowvol_rs(frames, index_series, day):
    rows = features_at(frames, day)
    _, idx_ret20, above = index_state(index_series, day)
    exposure = BULL_EXPOSURE if above else BEAR_EXPOSURE
    picks = low_vol_picks(rows, vol_key="vol60", need_rs=True, index_ret20=idx_ret20)
    return {s: exposure / len(picks) for s in picks} if picks else {}


def design_invvol_target(frames, index_series, day):
    """Inverse-vol weights, exposure follows a smoothed vol target (55%-75%)."""
    rows = features_at(frames, day)
    close, _ = index_series.bars(day)
    if len(close) < 61:
        return {}
    idx_vol = float(np.std(np.diff(np.log(close[-21:]))) * math.sqrt(TRADING_DAYS))
    raw = VOL_TARGET / idx_vol if idx_vol > 0 else VOL_TARGET_MAX
    exposure = min(max(raw, VOL_TARGET_MIN), VOL_TARGET_MAX)

    picks = low_vol_picks(rows, slots=8, vol_key="vol60")
    if not picks:
        return {}
    inv = {s: 1.0 / rows[s]["vol60"] for s in picks}
    total = sum(inv.values())
    return {s: exposure * w / total for s, w in inv.items()}


def design_invvol_binary(frames, index_series, day):
    """Inverse-vol weights inside the A/B style 55%/65% exposure rule."""
    rows = features_at(frames, day)
    _, _, above = index_state(index_series, day)
    exposure = BULL_EXPOSURE if above else BEAR_EXPOSURE
    picks = low_vol_picks(rows, vol_key="vol60")
    if not picks:
        return {}
    inv = {s: 1.0 / rows[s]["vol60"] for s in picks}
    total = sum(inv.values())
    return {s: exposure * w / total for s, w in inv.items()}


def make_lookback_design(vol_key):
    def _design(frames, index_series, day):
        rows = features_at(frames, day)
        _, _, above = index_state(index_series, day)
        exposure = BULL_EXPOSURE if above else BEAR_EXPOSURE
        picks = low_vol_picks(rows, vol_key=vol_key)
        return {s: exposure / len(picks) for s in picks} if picks else {}
    return _design


# ------------------------------------------------------------------ engine
def simulate(design, frames, index_series, dates, start):
    shares = {}
    cash = START_CAPITAL
    nav_hist, exposure_hist = [], []
    traded_notional = 0.0
    trade_count = 0
    last_week = None
    day_returns = []

    for i in range(start, len(dates)):
        day = dates[i]
        week = int(pd.Timestamp(day).isocalendar().week)
        year = int(pd.Timestamp(day).isocalendar().year)
        key = (year, week)

        prices = {sym: s.close[s.n_before(day) - 1] for sym, s in frames.items()}

        value = cash + sum(qty * prices[sym] for sym, qty in shares.items() if sym in prices)
        if value <= 0:
            break

        if key != last_week:
            last_week = key
            target = design(frames, index_series, day)
            if target:
                gross = sum(target.values())
                if gross > 1.0:
                    target = {s: w / gross for s, w in target.items()}

                deltas = {}
                for sym in set(shares) | set(target):
                    px = prices.get(sym)
                    if not px or px <= 0:
                        continue
                    have = shares.get(sym, 0)
                    if sym not in target:
                        desired = 0  # dropped out of the basket: full exit
                    else:
                        desired = int((value * target[sym]) / px)
                        if abs(desired - have) * px < BAND * value:
                            continue  # inside the no-trade band
                    if desired != have:
                        deltas[sym] = (desired - have, px)

                # Sell first, so the cash is there for the buys.
                for sym, (delta, px) in deltas.items():
                    if delta < 0:
                        qty = -delta
                        cash += qty * px * (1 - SIDE_COST)
                        traded_notional += qty * px
                        trade_count += 1
                        shares[sym] = shares.get(sym, 0) - qty
                        if shares[sym] <= 0:
                            del shares[sym]

                for sym, (delta, px) in deltas.items():
                    if delta <= 0:
                        continue
                    cost = delta * px * (1 + SIDE_COST)
                    if cost > cash:
                        continue
                    cash -= cost
                    traded_notional += delta * px
                    trade_count += 1
                    shares[sym] = shares.get(sym, 0) + delta

        value = cash + sum(qty * prices[sym] for sym, qty in shares.items() if sym in prices)
        nav_hist.append(value)
        exposure_hist.append(1.0 - cash / value if value > 0 else 0.0)

        if len(nav_hist) > 1:
            day_returns.append(nav_hist[-1] / nav_hist[-2] - 1.0)
        else:
            day_returns.append(0.0)

    return {
        "returns": np.array(day_returns),
        "exposure": np.array(exposure_hist),
        "turnover": traded_notional,
        "trades": trade_count,
    }


def block_stats(rets, bench, exposure):
    if len(rets) == 0:
        return dict(total=0.0, bench=0.0, excess=0.0, dd=0.0, calmar=0.0, exposure=0.0)
    nav = np.cumprod(1.0 + rets)
    total = float(nav[-1] - 1.0)
    peak = np.maximum.accumulate(nav)
    dd = float(-(nav / peak - 1.0).min())
    bnav = np.cumprod(1.0 + bench)
    btotal = float(bnav[-1] - 1.0)
    years = len(rets) / TRADING_DAYS
    cagr = float(nav[-1] ** (1.0 / years) - 1.0) if years > 0 and nav[-1] > 0 else 0.0
    calmar = cagr / dd if dd > 0 else 0.0
    return dict(
        total=total * 100.0,
        bench=btotal * 100.0,
        excess=(total - btotal) * 100.0,
        dd=dd * 100.0,
        calmar=calmar,
        exposure=float(np.mean(exposure)) if len(exposure) else 0.0,
    )


# ------------------------------------------------------------------- report
def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=None, help="Write the Markdown table here.")
    args = parser.parse_args()

    frames = load_all()
    index_series = frames[INDEX_SYMBOL]
    dates = index_series.dates
    index_close = index_series.close

    regimes = classify_regimes(index_close, dates)
    bench_rets = np.zeros(len(dates))
    bench_rets[1:] = index_close[1:] / index_close[:-1] - 1.0

    designs = [
        ("A_lowvol60_sma20", "Current DefensiveCore (60d low-vol + SMA20 exposure)", design_baseline),
        ("B_lowvol60_rs", "Low-vol + relative strength vs SET50", design_lowvol_rs),
        ("C_invvol_voltarget", "Inverse-vol sizing + vol-target exposure 55-75%", design_invvol_target),
        ("E_invvol_binary", "Inverse-vol sizing + 55%/65% exposure rule", design_invvol_binary),
        ("D_lookback10", "Low-vol lookback 10d", make_lookback_design("vol10")),
        ("D_lookback20", "Low-vol lookback 20d", make_lookback_design("vol20")),
        ("D_lookback60", "Low-vol lookback 60d (same as A)", make_lookback_design("vol60")),
    ]

    results = {}
    for key, label, design in designs:
        sim = simulate(design, frames, index_series, dates, WARMUP)
        n = len(sim["returns"])
        offset = len(dates) - n
        bench = bench_rets[offset:]
        regimes_slice = regimes[offset:]
        years = n / TRADING_DAYS
        overall = block_stats(sim["returns"], bench, sim["exposure"])
        years = n / TRADING_DAYS
        avg_nav = START_CAPITAL * (1.0 + overall["total"] / 100.0)
        overall["turnover_x"] = (
            sim["turnover"] / years / max(avg_nav, 1.0) if years > 0 else 0.0
        )
        overall["trades"] = sim["trades"]
        per_regime = {}
        for name in ("Bull", "Sideways", "Bear"):
            mask = regimes_slice == name
            per_regime[name] = block_stats(sim["returns"][mask], bench[mask], sim["exposure"][mask])
            per_regime[name]["days"] = int(mask.sum())
        results[key] = {"label": label, "overall": overall, "regimes": per_regime, "days": n}

    lines = []
    lines.append("# Daily screener: defensive designs across regimes\n")
    lines.append(
        f"Data: `marketInfo/daily_history` from {str(dates[WARMUP])[:10]} to "
        f"{str(dates[-1])[:10]} ({len(dates) - WARMUP} trading days). "
        f"Costs: {ROUND_TRIP_COST * 100:.2f}% per full round trip. Weekly rebalance. "
        "Regime: SET50 60-day return, Bull > +5%, Bear < -5%, else Sideways.\n"
    )
    lines.append(
        "> This is a daily-bar screen. It has no intraday stops, so it ranks designs. "
        "It does not replace the tick backtest.\n"
    )

    lines.append("## Overall\n")
    lines.append(
        "| Design | Total Return | Benchmark | Excess | Max DD | Calmar | Avg Exposure | Ann. Turnover (x NAV) | Trades |"
    )
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for key, res in results.items():
        o = res["overall"]
        lines.append(
            f"| {key} | {o['total']:+.2f}% | {o['bench']:+.2f}% | {o['excess']:+.2f}% | "
            f"{o['dd']:.2f}% | {o['calmar']:+.2f} | {o['exposure']:.3f} | "
            f"{o['turnover_x']:.2f} | {o['trades']} |"
        )

    for name in ("Bull", "Sideways", "Bear"):
        lines.append(f"\n## {name} regime\n")
        lines.append("| Design | Days | Total Return | Benchmark | Excess | Max DD | Calmar | Avg Exposure |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for key, res in results.items():
            r = res["regimes"][name]
            lines.append(
                f"| {key} | {r['days']} | {r['total']:+.2f}% | {r['bench']:+.2f}% | "
                f"{r['excess']:+.2f}% | {r['dd']:.2f}% | {r['calmar']:+.2f} | {r['exposure']:.3f} |"
            )

    lines.append("\n## Verdict rule\n")
    lines.append(
        "A design is stable only if: (1) average exposure >= 0.50, (2) annual turnover "
        "no more than 1.2x the current design (no added churn), (3) its regime excess is "
        "no worse than the current design in every regime (0.25pp tolerance for noise), "
        "and (4) its excess is positive in Sideways and Bear. A ~60% invested defensive "
        "book cannot match a full bull run, so positive bull excess is not a fair bar.\n"
    )

    base = results["A_lowvol60_sma20"]["regimes"]
    base_turnover = results["A_lowvol60_sma20"]["overall"]["turnover_x"]
    stable = []
    for key, res in results.items():
        o = res["overall"]
        r = res["regimes"]
        ok = (
            o["exposure"] >= 0.50
            and o["turnover_x"] <= base_turnover * 1.2
            and all(r[name]["excess"] >= base[name]["excess"] - 0.25 for name in ("Bull", "Sideways", "Bear"))
            and r["Sideways"]["excess"] > 0
            and r["Bear"]["excess"] > 0
        )
        if ok:
            worst = min(r["Bull"]["excess"], r["Sideways"]["excess"], r["Bear"]["excess"])
            stable.append((key, o["excess"], r["Bear"]["excess"], worst, r["Bear"]["dd"]))
    stable.sort(key=lambda t: (t[2], t[1]), reverse=True)

    lines.append("## Stable designs ranked (worst regime first)\n")
    if stable:
        lines.append("| Rank | Design | Bear excess | Worst-regime excess | Overall excess | Bear Max DD |")
        lines.append("|---|---|---|---|---|---|")
        for rank, (key, exc, bear_exc, worst, bear_dd) in enumerate(stable, 1):
            lines.append(
                f"| {rank} | {key} | {bear_exc:+.2f}% | {worst:+.2f}% | {exc:+.2f}% | {bear_dd:.2f}% |"
            )
    else:
        lines.append("No design passed the stability rule. Do not upgrade yet.\n")

    text = "\n".join(lines) + "\n"
    print(text)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
        print(f"Saved to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
