# What each strategy does

This file explains the idea and the rules of every strategy in `research/`.
For the test results, read `research/RESULTS.md`.
For the code, open the matching `.py` file in `research/`.

## Where to read what

| You want to know | Read this |
|---|---|
| The idea and rules of each strategy | This file |
| Backtest numbers, gates, decisions | `research/RESULTS.md` |
| The raw backtest report for one strategy | `research/results/<Name>.json` |
| Market facts and cost rules | `research/market_notes.md` |
| Competition rules and awards | `about-competition.md`, `docs/competitor_guide.md` |
| The code of one strategy | `research/<Name>.py` |

## The one idea behind all four strategies

All four strategies are **defensive**.
They do not try to win a rising market.
They try to lose less than the SET50 index and stay under the drawdown limit.

The market in the test window fell about 4%.
A long-only book can only win here by holding calm stocks at moderate exposure.

## Rules that all four strategies share

These parts are the same in every file:

1. **Universe.** A fixed list of about 48 liquid SET50 names (`SYMBOLS`).
2. **Liquidity filter.** Skip a name if its price is too low or its 20-day
   average traded value is too small.
3. **Ranking.** Score each name by 60-day price volatility.
   The calmest names rank first.
4. **Weekly plan.** The ranking is rebuilt once a week.
   The plan uses daily bars from before today, so it has no look-ahead.
5. **Trading window.** Orders go in from 14:45 to 16:25 only.
   Auction ticks never fill, and this window has enough volume.
6. **Order safety.** Trade in lots of 100 shares.
   Cap each order at 5% of the name's 20-day average daily volume.
   No more than 8 buy orders per day. One buy per name per 10 minutes.
7. **No same-day re-entry.** After a sell in a name, do not buy it again that day.

---

## DefensiveCore (V1)

File: `research/DefensiveCore.py` · Class: `DefensiveCore` · Owner: `baseline`

**Idea.** Hold the calmest liquid SET50 names at equal size.
Calm names fall less than the index, so the book keeps the required
exposure of 50% or more while its loss stays small.

**Rules that differ from the shared ones**

| Rule | Value |
|---|---|
| Slots | 6 names, equal size |
| Exposure | 55% when SET50 is under its 20-day average; 65% when above |
| Trend filter | Prefer names above 50-day average × 0.95; calm names fill the rest |
| Take profit | Sell the whole lot at +2.5% |
| Stop loss | Sell the whole lot at −5% |
| Trend break | Sell if the price falls under 50-day average × 0.92 |
| Rotation | Sell a held name when it leaves the weekly basket |

**Exit order.** The strategy sells the whole position in one market order.
It checks exits before it checks entries.

**Entry order.** It buys toward the target value = NAV × exposure ÷ 6.
It skips a buy if the current value is already close to the target.

---

## DefensiveCoreV2

File: `research/DefensiveCoreV2.py` · Class: `DefensiveCoreV2` · Owner: `def_core_v2`

**Idea.** The same calm basket as V1, but the calmest names get more money.
This is called **inverse-volatility sizing**.

**Rules that differ from V1**

| Rule | Value |
|---|---|
| Slot weight | Weight is proportional to 1 ÷ 60-day volatility |
| Target value | NAV × weight (the weights sum to the exposure target) |
| Extra check | Skip a name if its volatility is zero or NaN |

Exposure, trend filter, take profit, stop loss, trend break and rotation are
the same as V1.

**Why it exists.** A 628-day daily screen found this sizing design beat V1
in total return, Calmar ratio, max drawdown, bear loss and turnover.
The sideways market was a tie. See `research/RESULTS.md`.

---

## DefensiveCoreV3

File: `research/DefensiveCoreV3.py` · Class: `DefensiveCoreV3` · Owner: `def_core_v3`
This is the current candidate.

**Idea.** V2 with a steadier basket.
Two changes stop the basket from flipping between names of almost equal rank.

**Rules that differ from V2**

| Rule | V2 | V3 |
|---|---|---|
| Slots | 6 | **7** |
| Held name stays in the basket while its rank is | — | **under 12** |

**How the rank buffer works**

1. At the start of the day, the strategy reads what it already holds.
2. A held name stays in the basket while its rank is 12 or better.
3. Free slots fill from the calm ranking.
   Names that pass the trend filter come first.
4. Sizing, exposure and exits are the same as V2.

**Why the cache changed.** The weekly cache now stores only the ranking.
Each run picks the basket from the real holdings, not from the cache.
So the hysteresis works even if the runner starts a new process each day.

**Why it exists.** On the 16-day tick test, V3 has fewer rotation sells
(6 instead of 14), a higher win rate and a higher expected payoff.
V3 keeps the same payoff when the runner starts a new process per day;
V2 fails the payoff gate in that case. See `research/RESULTS.md`.

**Caveat.** On the 628-day daily screen the same rules cost some Bear return.
V3 is the stronger candidate on the tick sample, not a proven edge in all
regimes.

---

## BaselineLowVolSwing

File: `research/BaselineLowVolSwing.py` · Class: `BaselineLowVolSwing` · Owner: `baseline`

**Idea.** Split the book into two parts:
a calm **core** for holding, and a small **swing** part for buying intraday dips.
It is the reference baseline. It is not a candidate.

**Rules that differ from the core strategies**

| Rule | Value |
|---|---|
| Min price | 15 THB (higher than the others) |
| Min 20-day traded value | 150 million THB |
| Core | 5 calm names that are in an uptrend |
| Uptrend test | Price above 50-day average, and 60-day return above −3% |
| Core exposure | 54% when SET50 is under its 20-day average; 60% when above |
| Core exits | Price under 50-day average × 0.96, or −6% stop loss |
| Swing pool | Ranked names 6 to 15 that are not in the core |
| Swing size | Up to 3 positions, 10% of NAV each |
| Swing entry | Buy when the price is at least 0.8% under the previous close |
| Swing exits | +1.8% take profit, or −5.5% stop loss |
| Order type | Limit order, with a price that can fill now (IOC) |
| Order cap | 12 orders per day, one order per 1-minute bar |

**Tick size.** This file has its own tick-size table.
It uses one table before 2026-11-16 and another table from that date on,
to match `tradeSim/tick_size.json`.

**Why it is rejected.** The tick test fails one gate: expected payoff is
negative. Win rate is low, because it buys dips that often keep falling.

---

## Version history in one line each

- **V1** = calm basket, equal size, 6 slots.
- **V2** = V1 plus inverse-volatility size.
- **V3** = V2 plus 7 slots and the rank buffer (#12). Current candidate.
- **BaselineLowVolSwing** = core plus dip-swing. Reference only.

## Other names in `RESULTS.md`

- `AdaptiveCoreV1` — designed on paper, never created. No design passed.
- `V2PartialSell_test` — a test of repeated same-day sells. Rejected and deleted.
- `DefensiveCoreV3_test` — the first test copy of V3. Deleted. Same result as V3.
