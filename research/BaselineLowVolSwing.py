import bisect
import math

import numpy as np

from strategy.Strategies_template import Strategy_template


class BaselineLowVolSwing(Strategy_template):
    """Low-volatility quality core + intraday dip-swing baseline.

    - Precomputes universe ranking once per trading day in __init__ (shared via
      class-level date cache across the per-symbol StrategyHandler instances).
    - Core sleeve (~54-60% exposure across 5 lowest-vol uptrending SET50 names):
      held for trend continuity; exits only on trend break (< SMA50 * 0.96) or -6% stop.
    - Swing sleeve (up to 3 positions x ~10% NAV from next ranked names):
      buys intraday dips (>= 0.8% below previous close) and exits at +1.8% TP or -5.5% SL.
    """

    SYMBOLS = (
        "ADVANC", "AOT", "AWC", "BANPU", "BBL", "BCP", "BDMS", "BEM",
        "BH", "BJC", "CCET", "COM7", "CPALL", "CPF", "CPN", "CRC",
        "DELTA", "EGCO", "GPSC", "GULF", "HMPRO", "IVL", "KBANK", "KKP",
        "KTC", "LH", "MINT", "MRDIYT", "MTC", "OR", "OSP", "PTT",
        "PTTEP", "PTTGC", "RATCH", "SCB", "SCC", "SCGP", "TCAP", "TFG",
        "THAI", "TIDLOR", "TISCO", "TOP", "TRUE", "TTB", "TU", "WHA",
    )

    LOOKBACK = 120
    MIN_PRICE = 15.0
    MIN_ADV20 = 150_000_000.0
    CORE_COUNT = 5
    SWING_POOL_END = 15
    MAX_SWING_SLOTS = 3
    SWING_WEIGHT = 0.10
    DIP_PCT = 0.008
    SWING_TP = 0.018
    SWING_SL = -0.055
    CORE_SL = -0.060
    LOT = 100

    # SET tick-size tables matching tradeSim/tick_size.json
    _BOUNDS_OLD = (2.0, 5.0, 10.0, 25.0, 100.0, 200.0, 400.0)
    _TICKS_OLD = (0.01, 0.02, 0.05, 0.10, 0.25, 0.50, 1.00, 2.00)
    _BOUNDS_NEW = (2.0, 10.0, 25.0, 50.0, 100.0, 200.0, 400.0)
    _TICKS_NEW = (0.01, 0.02, 0.05, 0.10, 0.25, 0.50, 1.00, 2.00)

    _daily_cache = {}

    def __init__(self, handler):
        super().__init__("baseline", "BaselineLowVolSwing", handler, timeframe="1min")
        self._plan = self._build_daily_plan()
        self._last_order_bar = None
        self._orders_today = 0

    @classmethod
    def _build_daily_plan(cls):
        # Note: called inside __init__ before class is returned; use self/cls safely
        return None

    def _get_or_build_plan(self):
        set50_hist = self.handler.get_historical_data("SET50", 60, "1D")
        last_date = set50_hist[-1].get("Date", "") if set50_hist else ""
        cached = self._daily_cache.get(last_date)
        if cached is not None and last_date != "":
            return cached

        bm_bull = False
        if len(set50_hist) >= 20:
            bm_closes = [float(b["Close"]) for b in set50_hist[-20:]]
            if not any(math.isnan(x) for x in bm_closes):
                bm_sma20 = sum(bm_closes) / 20.0
                bm_bull = bm_closes[-1] >= bm_sma20

        metrics = {}
        uptrend = []
        fallback = []

        for sym in self.SYMBOLS:
            hist = self.handler.get_historical_data(sym, self.LOOKBACK, "1D")
            if len(hist) < 62:
                continue
            closes = np.array([float(b["Close"]) for b in hist], dtype=float)
            vols = np.array([float(b["Volume"]) for b in hist], dtype=float)
            if np.isnan(closes).any() or np.isnan(vols).any() or np.any(closes <= 0):
                continue

            prev_close = float(closes[-1])
            sma50 = float(np.mean(closes[-50:]))
            adv20 = float(np.mean(closes[-20:] * vols[-20:]))
            if prev_close < self.MIN_PRICE or adv20 < self.MIN_ADV20:
                continue

            rets = np.diff(closes[-61:]) / closes[-61:-1]
            vol60 = float(np.std(rets) * math.sqrt(252.0))
            mom60 = float(closes[-1] / closes[-61] - 1.0)
            if math.isnan(vol60) or math.isnan(mom60):
                continue

            metrics[sym] = {
                "prev_close": prev_close,
                "sma50": sma50,
                "vol60": vol60,
                "mom60": mom60,
            }
            if prev_close > sma50 and mom60 > -0.03:
                uptrend.append((vol60, sym))
            else:
                fallback.append((vol60, sym))

        uptrend.sort(key=lambda x: x[0])
        fallback.sort(key=lambda x: x[0])
        ranked = [sym for _, sym in uptrend] + [sym for _, sym in fallback]

        core_picks = ranked[: self.CORE_COUNT]
        swing_pool = set(ranked[self.CORE_COUNT : self.SWING_POOL_END])
        core_exp = 0.60 if bm_bull else 0.54

        plan = {
            "bm_bull": bm_bull,
            "core_exp": core_exp,
            "core_picks": set(core_picks),
            "swing_pool": swing_pool,
            "metrics": metrics,
        }
        if last_date != "":
            # Keep cache bounded to current trading day
            self._daily_cache.clear()
            self._daily_cache[last_date] = plan
        return plan

    @classmethod
    def _tick_for(cls, price, day_str, is_sell=False):
        if day_str >= "2026-11-16":
            bounds, ticks = cls._BOUNDS_NEW, cls._TICKS_NEW
        else:
            bounds, ticks = cls._BOUNDS_OLD, cls._TICKS_OLD
        idx = bisect.bisect_left(bounds, price) if is_sell else bisect.bisect(bounds, price)
        return ticks[idx]

    @classmethod
    def _marketable_limit(cls, price, side, day_str):
        if side == "Buy":
            tick = cls._tick_for(price, day_str, is_sell=False)
            steps = math.floor((price + 1e-9) / tick)
            return round(steps * tick + tick, 2)
        tick = cls._tick_for(price, day_str, is_sell=True)
        steps = math.ceil((price - 1e-9) / tick)
        val = round(steps * tick - tick, 2)
        return val if val > 0 else round(tick, 2)

    def _is_continuous_session(self, ts_str):
        hhmm = ts_str[11:16]
        return ("10:02" <= hhmm <= "12:28") or ("14:32" <= hhmm <= "16:28")

    def on_data(self, bar):
        if self._plan is None:
            self._plan = self._get_or_build_plan()

        ts_str = bar["Timestamp"]
        if not self._is_continuous_session(ts_str):
            return

        symbol = bar["ShareCode"]
        price = float(bar["Close"])
        if math.isnan(price) or price <= 0.0:
            return

        plan = self._plan
        m = plan["metrics"].get(symbol)
        held_vol = self.handler.get_total_stock_volume_by_symbol(symbol)
        is_core = symbol in plan["core_picks"]
        is_swing = symbol in plan["swing_pool"]

        # Avoid sending multiple orders within the same 1-min bar or excessive micro-fills
        if self._last_order_bar == ts_str or self._orders_today >= 12:
            return

        day_str = ts_str[:10]

        # 1. Exit checks for held positions
        if held_vol >= self.LOT:
            lots = self.handler.get_stock_by_symbol(symbol)
            if not lots:
                return
            avg_cost = sum(s.get_buy_price() * s.get_volume() for s in lots) / held_vol
            ret = price / avg_cost - 1.0 if avg_cost > 0 else 0.0

            should_sell = False
            if is_core:
                sma50 = m["sma50"] if m else 0.0
                if (sma50 > 0 and price < sma50 * 0.96) or ret <= self.CORE_SL:
                    should_sell = True
            else:
                if ret >= self.SWING_TP or ret <= self.SWING_SL:
                    should_sell = True

            if should_sell:
                limit_px = self._marketable_limit(price, "Sell", day_str)
                self.handler.create_order_to_limit(int(held_vol), limit_px, "Sell", symbol)
                self._last_order_bar = ts_str
                self._orders_today += 1
                return

        # 2. Entry checks
        if m is None:
            return

        cash = self.handler.get_cash_balance()
        if cash < price * self.LOT * 1.005:
            return

        if is_core:
            if price < m["sma50"] * 0.97:
                return
            port = self.handler.get_portfolio_info()
            nav = float(port.get("Net Asset Value", cash))
            n_core = max(1, len(plan["core_picks"]))
            target_val = nav * (plan["core_exp"] / n_core)
            cur_val = held_vol * price
            if cur_val >= target_val * 0.88:
                return
            need_val = min(target_val - cur_val, cash * 0.95)
            limit_px = self._marketable_limit(price, "Buy", day_str)
            qty = int(need_val / (limit_px * 1.002) // self.LOT) * self.LOT
            if qty >= self.LOT:
                self.handler.create_order_to_limit(qty, limit_px, "Buy", symbol)
                self._last_order_bar = ts_str
                self._orders_today += 1
            return

        if is_swing and held_vol == 0:
            if price > m["prev_close"] * (1.0 - self.DIP_PCT):
                return
            # Count open non-core positions
            all_stocks = self.handler.get_all_stocks_info()
            open_swings = sum(1 for s in all_stocks if s["Symbol"] not in plan["core_picks"])
            if open_swings >= self.MAX_SWING_SLOTS:
                return
            port = self.handler.get_portfolio_info()
            nav = float(port.get("Net Asset Value", cash))
            alloc = min(nav * self.SWING_WEIGHT, cash * 0.95)
            limit_px = self._marketable_limit(price, "Buy", day_str)
            qty = int(alloc / (limit_px * 1.002) // self.LOT) * self.LOT
            if qty >= self.LOT:
                self.handler.create_order_to_limit(qty, limit_px, "Buy", symbol)
                self._last_order_bar = ts_str
                self._orders_today += 1
