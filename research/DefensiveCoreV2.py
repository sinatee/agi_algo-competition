import math
from datetime import date

import numpy as np

from strategy.Strategies_template import Strategy_template


class DefensiveCoreV2(Strategy_template):
    """Defensive core V2: same calm basket, inverse-vol position sizes.

    Why this and not a parameter guess
    ----------------------------------
    ``tools/screen_daily.py`` ran 6 designs over 628 days of daily bars
    (2024-04-01 -> 2026-11-06) split into Bull / Sideways / Bear. The only
    design that beat the V1 rules in every regime with less churn was
    "inverse-vol weights + the 55%/65% exposure rule" (design E):

        design                 total    Calmar   max DD   turnover
        V1 equal weight        +8.98%   0.25     14.31%   9.97x
        inverse-vol (V2)      +10.45%   0.33     12.27%   8.98x

    Bear regime: V1 -7.31% vs V2 -6.09%. Bull: +12.79% vs +12.91%.
    Sideways: +4.25% vs +4.16% (a wash).

    Rules
    -----
    - Ranking: 60-day realised volatility, calmest first, 6 slots. The trend
      veto drops only names below SMA50 * 0.95.
    - Sizes: weight is proportional to 1 / vol60, so the calmest names carry
      the most money. The weights sum to the exposure target.
    - Exposure: 55% when SET50 is under its SMA20, 65% when above.
    - Exits unchanged from V1: +2.5% take profit, -5% stop, trend break below
      SMA50 * 0.92, and rotation out of names that left the basket.
    - All orders go in the last 90 minutes, one order per symbol per 10 min,
      no re-entry on the same day as an exit.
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
    SLOTS = 6
    EXPOSURE_BEAR = 0.55
    EXPOSURE_BULL = 0.65
    TAKE_PROFIT = 0.025
    STOP_LOSS = -0.05
    TREND_BREAK = 0.92
    LOT = 100
    TRADE_START = "14:45"
    TRADE_END = "16:25"
    BUY_GAP_MIN = 10
    MAX_BUYS_PER_DAY = 8
    MAX_ORDER_PCT_ADV = 0.05
    FILL_FRACTION = 0.90

    _plan_cache = {}

    def __init__(self, handler):
        super().__init__("def_core_v2", "DefensiveCoreV2", handler, timeframe="1min")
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

        cached = self._plan_cache.get(key)
        if key and cached is not None:
            return cached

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

        calm = sorted(rows.items(), key=lambda kv: kv[1]["vol60"])
        calm_syms = [sym for sym, _ in calm]
        picks = [
            sym for sym in calm_syms
            if rows[sym]["prev_close"] > rows[sym]["sma50"] * 0.95
        ][: self.SLOTS]
        for sym in calm_syms:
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

        plan = {
            "bull": bull,
            "exposure": exposure,
            "picks": set(picks),
            "weights": weights,
            "metrics": rows,
        }
        if key:
            self._plan_cache.clear()
            self._plan_cache[key] = plan
        return plan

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

        # Inverse-vol target value for this name, not an equal split.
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
