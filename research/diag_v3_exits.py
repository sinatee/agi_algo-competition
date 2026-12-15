#!/usr/bin/env python3
"""Diagnose DefensiveCoreV3 exits on the 64-day tick run.

Replays the transaction log, rebuilds the weekly plan picks (same code path
as DefensiveCoreV3), and classifies every closed lot by the first exit
condition that fired on its closing sell order:

    TP (ret >= 2.5%) -> SL (ret <= -5%) -> TREND (px < SMA50*0.92) -> ROTATE

Prints exit-cause summary and 3 x 20-day slice gate checks.
"""
from __future__ import annotations

import csv
import json
import math
from collections import defaultdict

from tradeSim.HistoricalData import historical_data
from tradeSim.CommissionService import commissionService as cs

SYMBOLS = (
    "ADVANC", "AOT", "AWC", "BANPU", "BBL", "BCP", "BDMS", "BEM",
    "BH", "BJC", "CCET", "COM7", "CPALL", "CPF", "CPN", "CRC",
    "DELTA", "EGCO", "GPSC", "GULF", "HMPRO", "IVL", "KBANK", "KKP",
    "KTC", "LH", "MINT", "MRDIYT", "MTC", "OR", "OSP", "PTT",
    "PTTEP", "PTTGC", "RATCH", "SCB", "SCC", "SCGP", "TCAP", "TFG",
    "THAI", "TIDLOR", "TISCO", "TOP", "TRUE", "TTB", "TU", "WHA",
)
LOOKBACK = 260
MIN_BARS = 120
MIN_PRICE = 10.0
MIN_ADV20 = 100_000_000.0
SLOTS = 7
KEEP_RANK = 12
TP = 0.025
SL = -0.05
TREND_BREAK = 0.92


def iso_week(date_str):
    import datetime as dt
    iso = dt.date.fromisoformat(date_str[:10]).isocalendar()
    return f"{iso[0]}-W{iso[1]:02d}"


def main():
    reader = historical_data()
    log_path = "result/def_core_v3/def_core_v3_transaction_log.csv"
    rows = list(csv.DictReader(open(log_path, newline="", encoding="utf-8")))
    dates = sorted({r["Timestamp"][:10] for r in rows})
    rows.sort(key=lambda r: r["Timestamp"])

    # --- replicate weekly base plans exactly like V3 ---
    plan_days = {}       # date -> picks, metrics
    cached_key = None
    base = None
    lots_open = defaultdict(list)   # symbol -> list of {vol, cost, id}

    def compute_base(day):
        idx = reader.get_ohlcv("SET50", day, 40)
        bull = False
        if idx:
            closes = [float(b["Close"]) for b in idx]
            if len(closes) >= 20 and not any(math.isnan(c) for c in closes):
                bull = closes[-1] >= sum(closes[-20:]) / 20.0
        metrics = {}
        for sym in SYMBOLS:
            hist = reader.get_ohlcv(sym, day, LOOKBACK)
            if len(hist) < MIN_BARS:
                continue
            closes = [float(b["Close"]) for b in hist]
            vols = [float(b["Volume"]) for b in hist]
            if any(math.isnan(c) for c in closes) or any(math.isnan(v) for v in vols):
                continue
            if any(c <= 0 for c in closes):
                continue
            prev_close = closes[-1]
            adv20 = sum(closes[-20 + i] * vols[-20 + i] for i in range(20)) / 20.0
            if prev_close < MIN_PRICE or adv20 < MIN_ADV20:
                continue
            rets = [(closes[-61 + i + 1] / closes[-61 + i] - 1.0) for i in range(60)]
            mean = sum(rets) / len(rets)
            var = sum((r - mean) ** 2 for r in rets) / len(rets)
            vol60 = math.sqrt(var) * math.sqrt(252.0)
            if math.isnan(vol60) or vol60 <= 0:
                continue
            metrics[sym] = {
                "vol60": vol60,
                "sma50": sum(closes[-50:]) / 50.0,
                "prev_close": prev_close,
            }
        rank = [s for s in sorted(metrics, key=lambda k: metrics[k]["vol60"])]
        return {"bull": bull, "metrics": metrics, "rank": rank}

    order_idx = {r["Order Number"]: i for i, r in enumerate(rows)}
    day_orders = defaultdict(list)
    for r in rows:
        day_orders[r["Timestamp"][:10]].append(r)

    lot_closes = {}  # closed_at order -> list of lots closed
    sells = {}       # order id -> sell row
    for r in rows:
        if r["Side"] == "Sell":
            sells[r["Order Number"]] = r

    # replay in time order, building daily picks at start of each day
    cur_day = None
    plan_today = None
    closed_by_order = defaultdict(list)
    active_lots = defaultdict(list)  # sym -> [{vol, cost, id}]
    lot_meta = {}                    # id -> symbol, open time

    for r in rows:
        day = r["Timestamp"][:10]
        if day != cur_day:
            cur_day = day
            # plan key is ISO week of previous trading day (index_hist[-1])
            idx = reader.get_ohlcv("SET50", day, 1)
            prev = str(idx[-1]["Date"])[:10] if idx else ""
            key = iso_week(prev) if prev else ""
            if base is None or key != cached_key:
                base = compute_base(day)
                cached_key = key
            held_syms = {s for s, ls in active_lots.items() if sum(l["vol"] for l in ls) > 0}
            rank_of = {s: i for i, s in enumerate(base["rank"])}
            picks = [s for s in base["rank"] if s in held_syms and rank_of[s] < KEEP_RANK][:SLOTS]
            for s in base["rank"]:
                if len(picks) >= SLOTS:
                    break
                if s in picks:
                    continue
                if base["metrics"][s]["prev_close"] > base["metrics"][s]["sma50"] * 0.95:
                    picks.append(s)
            for s in base["rank"]:
                if len(picks) >= SLOTS:
                    break
                if s not in picks:
                    picks.append(s)
            plan_today = {"picks": set(picks), "metrics": base["metrics"]}

        sym = r["Symbol"]
        vol = int(r["Volume"])
        price = float(r["Price"])
        if r["Side"] == "Buy":
            unit_buy = cs.cal_unit_cost(vol, price, "Buy")
            active_lots[sym].append({"vol": vol, "cost": unit_buy, "id": r["Order Number"],
                                     "pnl": 0.0, "first": None, "first_flags": None,
                                     "first_ret": None, "first_mp": None})
        else:
            # classify this sell order before consuming lots
            unit_sell = cs.cal_unit_cost(vol, price, "Sell")
            mp = float(r["Market Price"])
            held = sum(l["vol"] for l in active_lots[sym])
            avg_cost = (sum(l["vol"] * l["cost"] for l in active_lots[sym]) / held) if held > 0 else 0.0
            ret = mp / avg_cost - 1.0 if avg_cost > 0 else 0.0
            m = plan_today["metrics"].get(sym)
            sma50 = m["sma50"] if m else 0.0
            flags = {
                "TP": ret >= TP,
                "SL": ret <= SL,
                "TREND": sma50 > 0 and mp < sma50 * TREND_BREAK,
                "ROTATE": sym not in plan_today["picks"],
            }
            primary = next((k for k in ("TP", "SL", "TREND", "ROTATE") if flags[k]), "UNKNOWN")
            left = vol
            while left > 0 and active_lots[sym]:
                lot = active_lots[sym][0]
                take = min(lot["vol"], left)
                pnl = (unit_sell - lot["cost"]) * take
                lot["pnl"] += pnl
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
                    active_lots[sym].pop(0)
                    closed_by_order[r["Order Number"]].append({
                        "symbol": sym,
                        "lot_id": lot["id"],
                        "pnl": lot["pnl"],
                        "take": take,
                        "primary": lot["first"],
                        "flags": lot["first_flags"],
                        "day": lot["first_day"],
                        "ret": lot["first_ret"],
                        "mp": lot["first_mp"],
                        "cost": lot["first_cost"],
                        "close_day": day,
                        "opened": lot["id"],
                    })

    all_lots = [l for ls in closed_by_order.values() for l in ls]
    print(f"closed lots: {len(all_lots)}  total pnl: {sum(l['pnl'] for l in all_lots):.2f}")
    print("\n== Exit cause (primary priority TP > SL > TREND > ROTATE) ==")
    print(f"{'cause':<8} {'n':>4} {'win%':>7} {'avgPnL':>10} {'totalPnL':>12} {'avgRet%':>8}")
    by = defaultdict(list)
    for l in all_lots:
        by[l["primary"]].append(l)
    for k in ("TP", "SL", "TREND", "ROTATE", "UNKNOWN"):
        ls = by.get(k, [])
        if not ls:
            continue
        wins = sum(1 for l in ls if l["pnl"] > 0)
        print(f"{k:<8} {len(ls):>4} {wins/len(ls)*100:>6.1f}% "
              f"{sum(l['pnl'] for l in ls)/len(ls):>10.2f} "
              f"{sum(l['pnl'] for l in ls):>12.2f} "
              f"{sum(l['ret'] for l in ls)/len(ls)*100:>8.2f}")

    print("\n== Overlapping flags per lot ==")
    byf = defaultdict(list)
    for l in all_lots:
        key = "+".join(l["flags"]) or "NONE"
        byf[key].append(l)
    for k in sorted(byf, key=lambda x: -len(byf[x])):
        ls = byf[k]
        print(f"{k:<25} n={len(ls):>4} avgPnL={sum(l['pnl'] for l in ls)/len(ls):>9.2f}")

    # sell-order level (a sell order may close several lots)
    print("\n== Sell-order level ==")
    by_so = defaultdict(list)
    for oid, ls in closed_by_order.items():
        by_so[ls[0]["primary"]].append((oid, ls))
    for k, items in sorted(by_so.items(), key=lambda kv: -len(kv[1])):
        n_lots = sum(len(ls) for _, ls in items)
        pnl = sum(l["pnl"] for _, ls in items for l in ls)
        w = sum(1 for _, ls in items for l in ls if l["pnl"] > 0)
        print(f"{k:<8} sells={len(items):>4} lots={n_lots:>4} win%={w/n_lots*100:>5.1f}% totalPnL={pnl:>10.2f}")

    # 20-day slices (dates 1-20, 21-40, 41-64) from the continuous run
    print("\n== Slice summary (continuous 64-day run) ==")
    daily = json.load(open("research/results/DefensiveCoreV3_64d.json"))["daily"]
    slices = [("D1-20", 0, 20), ("D21-40", 20, 40), ("D41-64", 40, 64)]
    for name, a, b in slices:
        ds = daily[a:b]
        d0, d1 = ds[0]["date"], ds[-1]["date"]
        start_nav = daily[a - 1]["nav"] if a > 0 else 10_000_000.0
        navs = [start_nav] + [x["nav"] for x in ds]
        peak = 0.0
        dd = 0.0
        for v in navs:
            peak = max(peak, v)
            dd = max(dd, 1.0 - v / peak)
        # benchmark DD within slice from daily_history SET50
        import pandas as pd
        bm = pd.read_csv("marketInfo/daily_history/SET50.csv")
        bm = bm[(bm["Date"] >= d0) & (bm["Date"] <= d1)]["Close"].tolist()
        bdpk = 0.0
        bdd = 0.0
        for v in bm:
            bdpk = max(bdpk, v)
            bdd = max(bdd, 1.0 - v / bdpk)
        lots = [l for l in all_lots if d0 <= l["day"] <= d1]
        payoff = sum(l["pnl"] for l in lots) / len(lots) if lots else 0.0
        syms = {l["symbol"] for l in lots}
        avg_exp = sum(x["avg_exposure"] for x in ds) / len(ds)
        print(f"{name} {d0}..{d1}: RT={len(lots)} payoff={payoff:+.2f} "
              f"stocks={len(syms)} DD={dd*100:.2f}% bmDD={bdd*100:.2f}% "
              f"avgExp(cum)={avg_exp:.3f}")


if __name__ == "__main__":
    main()
