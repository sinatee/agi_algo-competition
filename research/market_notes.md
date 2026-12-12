# KGI Algo Competition 2026 — Market Regime & Strategy Playbook

Empirical notes from the local dataset (`marketInfo/`) and competition mechanics to guide strategy design and tuning. Official rules remain in [about-competition.md](../about-competition.md).

---

## 1. Observed Market Regime in `marketInfo/`
- **Tick window (`2026-09-09` to `2026-09-30`, 16 trading days):**
  SET50 fell from `1083.06` to `1038.66` (**`-4.10%`**).
- **Recent daily history (`2026-09-01` to `2026-11-06`):**
  SET50 fell from `1068.61` to `997.86` (**`-6.62%`**).
- **Full daily history (`2023-09-21` to `2026-11-06`, 758 rows):**
  Covers multiple market regimes (`927.52` -> `997.86`). Always screen across multi-year daily history before validating on the 16-day tick window so parameters do not overfit a single 3-week slice.

---

## 2. Bear-Market Award Math (Long-Only)
- Because short selling is disallowed and SET50 has experienced negative/choppy windows:
  - **Best Alpha Award:** Requires `Portfolio Total Return >= 0` and `Excess Return >= 0`, ranked by `Excess Return` -> `Calmar Ratio` -> `Total Return`. In a `-4%` to `-7%` market, even `+0.5%` to `+2.0%` total return yields `+4.5%` to `+8.6%` excess return with strong Calmar.
  - **Best Risk Control Award:** Ranked by `Calmar Ratio` -> `Excess Return` -> `Lowest Max DD` (only requires passing Common Criteria; does not require `Total Return >= 0`).
- **Takeaway:** Capital preservation, drawdown control, and avoiding negative-expectancy churn matter more than chasing high gross upside.

---

## 3. Execution Friction & Exposure Constraints
1. **Round-trip cost floor (`~0.336% + 2 ticks`):**
   - Commission + VAT: `0.16799%` per side (`~0.336%` round-trip).
   - Slippage: `Buy` fills at `LastPrice + 1 tick`, `Sell` at `LastPrice - 1 tick` (2 ticks total round-trip drag; see `tradeSim/tick_size.json` for pre/post `2026-11-16` bands).
   - Avoid high-turnover scalping in choppy/bear regimes — small target moves get eaten by fees + 2 ticks, pushing `Expected Payoff <= 0`.
2. **Minimum participation (`Average Portfolio Exposure >= 50%`):**
   - Evaluated as $\frac{\sum \text{Invested Value}_t}{\sum \text{NAV}_t}$ using **daily closing prices**.
   - Staying mostly in cash fails Common Criteria. Maintain ~`55%–80%` closing exposure across `>= 5` distinct defensive/relative-strength SET50 stocks while cutting losers quickly to keep `Portfolio Max DD < 1.5 * Benchmark Max DD`.
3. **End-of-day timing:**
   - Auction ticks (`OPEN1_E`, `OPEN2_E`, `ATC`) never fill. Any planned exit or rebalance must execute during continuous trading before the closing auction (`16:30`).
