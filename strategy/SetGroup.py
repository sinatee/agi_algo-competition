"""SetGroup — KGI Algo Trading Competition 2026 team submission strategy.

Registered team:
    set_is_a_group_or_collection_of_things_that_belong_together

Design (submission):
    DefensiveCoreV3 (framework by Sinatee, teammate) — a defensive SET50
    low-volatility basket with inverse-volatility sizing and rank-buffer
    hysteresis — plus ONE team-adopted change:
        STOP_LOSS tightened  -5.0%  ->  -4.0%
    EVERYTHING else is identical to DefensiveCoreV3 on purpose (minimal,
    most-conservative adaptation; the -4.0% point was already on the
    author's own +/-20% sensitivity grid and reproduces bit-for-bit in our
    environment: expected payoff -694.99 THB both machines).

Strategy in one paragraph:
    Hold the 7 calmest eligible SET50 names (lowest 60d realized vol,
    price >= 10 THB, ADV20 >= 100M THB). Size inverse to vol at ~55-65%
    gross exposure (55% bear / 65% bull vs 20d SMA of SET50). Trade only
    14:45-16:25 with IOC orders, lots of 100, max 8 buys/day, cap 5% of
    ADV20 per order. Exit on +2.5% TP / -4.0% SL / close < SMA50*0.92 /
    rotation out of rank #12 (hysteresis keeps held names until rank > 12).
    Weekly plan rebuild; picks are re-derived daily from real holdings.

Honest expected performance (64-day rehearsal 2026-09-09 -> 2026-12-14,
SET50 -8.71%, benchmark MaxDD 10.86%; engine rt_check=MATCH, 0 errors,
PYTHONHASHSEED=0):
    same-process:  NAV 9,888,820.25 THB, ROI -1.11%, Excess +7.60pp,
                   MaxDD 3.22%, Avg Exposure 0.545, RT 157, WinRate 61.8%,
                   Expected Payoff -695 THB
    fresh-per-day: NAV 9,897,833    THB, ROI -1.02%, Excess +7.69pp,
                   MaxDD 3.17%, Avg Exposure 0.547, RT 127, WinRate 63.8%,
                   Expected Payoff -604 THB
    Common Criteria: 4/5 gates pass on this tape. Expected Payoff > 0 has
    NOT been demonstrated on any 2026 tick window tested so far; treat the
    strategy as capital-preservation + Excess-return oriented, NOT as a
    guaranteed award winner. Awards, if any, would most realistically come
    via Best Risk Control (ranked by Calmar / Excess / lowest Max DD).

Credits: strategy framework by Sinatee (DefensiveCoreV1..V3). Team adoption
(SL -4.0%) measured 2026-12-16. Full journey + evidence: docs/trading-journey-2026-12-16.md
(local repo docs; personal repo arena branch, not this submission file).
"""

import math
from datetime import date

import numpy as np

from strategy.Strategies_template import Strategy_template


class SetGroup(Strategy_template):
    """DefensiveCoreV2 + TOP_N=7 and rank-buffer hysteresis.

    Two changes against V2:
      1. SLOTS 6 -> 7 (TOP_N = 7).
      2. Hysteresis: a name already held stays in the basket until its
         60-day volatility rank falls past #12. Free slots fill from the
         calm ranking, best first.

    The weekly cache now stores only the ranking (the slow part). The
    picks are chosen per instance from the holdings loaded at the start
    of the day, so the hysteresis sees the real book.
    """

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
    EXPOSURE_BEAR = 0.55
    EXPOSURE_BULL = 0.65
    TAKE_PROFIT = 0.025
    STOP_LOSS = -0.04
    TREND_BREAK = 0.92
    LOT = 100
    TRADE_START = "14:45"
    TRADE_END = "16:25"
    BUY_GAP_MIN = 10
    MAX_BUYS_PER_DAY = 8
    MAX_ORDER_PCT_ADV = 0.05

    _plan_cache = {}

    def __init__(self, handler):
        super().__init__(
            "set_is_a_group_or_collection_of_things_that_belong_together",
            "SetGroup",
            handler,
            timeframe="1min",
        )
        self._day = None
        self._buys_today = 0
        self._sell_day = {}
        self._last_buy = {}
        self.plan = self._build_plan()

    # ------------------------------------------------------------------ plan
    def _build_plan(self):
        index_hist = self.handler.get_historical_data("SET50", 40, "1D")
        key = ""
        bull = False
        if index_hist:
            last = str(index_hist[-1].get("Date", ""))
            if last:
                iso = date.fromisoformat(last[:10]).isocalendar()
                key = f"{iso[0]}-W{iso[1]:02d}"
            closes = [float(b["Close"]) for b in index_hist]
            if len(closes) >= 20 and not any(math.isnan(c) for c in closes):
                sma = sum(closes[-20:]) / 20.0
                bull = closes[-1] >= sma

        base = self._plan_cache.get(key) if key else None
        if base is None:
            rows = {}
            for sym in self.SYMBOLS:
                hist = self.handler.get_historical_data(sym, self.LOOKBACK, "1D")
                if len(hist) < self.MIN_BARS:
                    continue
                closes = np.array([float(b["Close"]) for b in hist], dtype=float)
                vols = np.array([float(b["Volume"]) for b in hist], dtype=float)
                if np.isnan(closes).any() or np.isnan(vols).any() or np.any(closes <= 0):
                    continue

                prev_close = float(closes[-1])
                adv20 = float(np.mean(closes[-20:] * vols[-20:]))
                if prev_close < self.MIN_PRICE or adv20 < self.MIN_ADV20:
                    continue

                rets = np.diff(closes[-61:]) / closes[-61:-1]
                vol60 = float(np.std(rets) * math.sqrt(252.0))
                if math.isnan(vol60) or vol60 <= 0.0:
                    continue

                rows[sym] = {
                    "vol60": vol60,
                    "sma50": float(np.mean(closes[-50:])),
                    "adv20_vol": float(np.mean(vols[-20:])),
                    "prev_close": prev_close,
                }

            rank = [sym for sym, _ in sorted(rows.items(), key=lambda kv: kv[1]["vol60"])]
            base = {"bull": bull, "rows": rows, "rank": rank}
            if key:
                self._plan_cache.clear()
                self._plan_cache[key] = base
        else:
            bull = base["bull"]

        rows = base["rows"]
        rank = base["rank"]
        rank_of = {sym: i for i, sym in enumerate(rank)}

        # 1. Hold what we already own while it is still inside the buffer.
        held = [
            sym for sym in rank
            if self.handler.get_total_stock_volume_by_symbol(sym) > 0
        ]
        picks = [sym for sym in held if rank_of[sym] < self.KEEP_RANK][: self.SLOTS]

        # 2. Fill the free slots from the calm ranking, trend veto first.
        for sym in rank:
            if len(picks) >= self.SLOTS:
                break
            if sym in picks:
                continue
            if rows[sym]["prev_close"] > rows[sym]["sma50"] * 0.95:
                picks.append(sym)
        for sym in rank:
            if len(picks) >= self.SLOTS:
                break
            if sym not in picks:
                picks.append(sym)

        exposure = self.EXPOSURE_BULL if bull else self.EXPOSURE_BEAR
        inv = {sym: 1.0 / rows[sym]["vol60"] for sym in picks}
        total_inv = sum(inv.values())
        weights = {}
        for sym in picks:
            w = exposure * inv[sym] / total_inv if total_inv > 0 else exposure / len(picks)
            weights[sym] = w

        return {
            "bull": bull,
            "exposure": exposure,
            "picks": set(picks),
            "weights": weights,
            "metrics": rows,
        }

    # --------------------------------------------------------------- helpers
    @staticmethod
    def _in_session(ts_str):
        hhmm = ts_str[11:16]
        return ("09:58" <= hhmm <= "12:28") or ("14:32" <= hhmm <= "16:28")

    @staticmethod
    def _minutes(ts_str):
        return int(ts_str[11:13]) * 60 + int(ts_str[14:16])

    def _avg_cost(self, symbol, held):
        lots = self.handler.get_stock_by_symbol(symbol)
        if not lots:
            return 0.0
        total = sum(s.get_buy_price() * s.get_actual_vol() for s in lots)
        return total / held if held > 0 else 0.0

    # --------------------------------------------------------------- on_data
    def on_data(self, bar):
        ts_str = bar["Timestamp"]
        if not self._in_session(ts_str):
            return

        day = ts_str[:10]
        if day != self._day:
            self._day = day
            self._buys_today = 0
            self._last_buy.clear()

        hhmm = ts_str[11:16]
        if hhmm < self.TRADE_START or hhmm > self.TRADE_END:
            return

        symbol = bar["ShareCode"]
        price = float(bar["Close"])
        if math.isnan(price) or price <= 0.0:
            return

        m = self.plan["metrics"].get(symbol)
        if m is None:
            return

        held = int(self.handler.get_total_stock_volume_by_symbol(symbol))

        # ---- exit -------------------------------------------------------
        if held > 0 and self._sell_day.get(symbol) != day:
            cost = self._avg_cost(symbol, held)
            ret = price / cost - 1.0 if cost > 0 else 0.0
            rotate = symbol not in self.plan["picks"]
            if (
                ret >= self.TAKE_PROFIT
                or ret <= self.STOP_LOSS
                or price < m["sma50"] * self.TREND_BREAK
                or rotate
            ):
                self.handler.create_order_at_market(held, "Sell", symbol)
                self._sell_day[symbol] = day
                return

        # ---- entry ------------------------------------------------------
        if self._sell_day.get(symbol) == day:
            return  # no same-day re-entry after an exit
        weight = self.plan["weights"].get(symbol)
        if weight is None:
            return
        if self._buys_today >= self.MAX_BUYS_PER_DAY:
            return
        last = self._last_buy.get(symbol)
        if last is not None and self._minutes(ts_str) - last < self.BUY_GAP_MIN:
            return

        port = self.handler.get_portfolio_info()
        nav = float(port.get("Net Asset Value", 0.0))
        cash = float(port.get("Cash Balance", 0.0))
        if nav <= 0.0 or cash <= 0.0:
            return

        target = nav * weight
        need = target - held * price
        if need <= target * 0.10:
            return
        budget = min(need, cash * 0.97)
        qty = int(budget / (price * 1.005) // self.LOT) * self.LOT
        cap = int(m["adv20_vol"] * self.MAX_ORDER_PCT_ADV // self.LOT) * self.LOT
        qty = min(qty, max(cap, self.LOT))
        if qty < self.LOT:
            return

        self.handler.create_order_at_market(qty, "Buy", symbol)
        self._last_buy[symbol] = self._minutes(ts_str)
        self._buys_today += 1
