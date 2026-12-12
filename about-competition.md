# KGI Algo Trading Competition 2026 — Official Rules & Scoring Spec

> **Purpose:** Single source of truth for AI agents and developers building and evaluating trading strategies for the KGI Algo Trading Competition 2026.

---

## 1. Market Reference & Benchmark
- **Benchmark:** SET50 Price Index (excludes dividends), representing the 50 highest market-capitalization and most liquid common stocks on the Stock Exchange of Thailand (SET).
- **Pricing Basis:** All performance metrics use **official daily closing values** only. Intraday price and mark-to-market NAV movements are ignored.

---

## 2. Trading, Account & Execution Rules
- **Language & Submission:** Strategy must be written in **Python** and run inside KGI's official simulator/runner (CI + daily run) using only pre-installed dependencies (`requirements.txt` and `requirements-optional.txt`).
- **Initial Capital:** `10,000,000 THB`
- **Account Type:** **Cash Balance** — sufficient cash must be available before buying, and sufficient shares must be held before selling (no margin or leverage).
- **Short Selling:** **Not allowed** (strictly long-only).
- **Minimum Universe Breadth:** Must trade **at least 5 distinct stocks** by the end of the competition period.
- **Permitted Order Types:** **Limit Order** or **Market-to-Limit Order** only.
- **Order Duration (Time-in-Force):** **IOC (Immediate-or-Cancel)** only.
- **Commission & Tax:** `0.157%` of trade value per execution + `7% VAT` on the commission (`0.16799%` effective rate), with **no minimum commission**.
- **Slippage:** Execution prices are adjusted by **1 Tick** per trade according to competition tick-size rules.

---

## 3. Mandatory Qualification Gates (Common Criteria)
A strategy **must pass all 4 gates** (in addition to trading at least 5 distinct stocks) to be eligible for any award:
1. **Drawdown Cap:** `Portfolio Max DD < 1.5 × Benchmark Max DD`
2. **Minimum Activity:** `Total Round-Trips >= 5`
3. **Minimum Market Participation:** `Average Portfolio Exposure >= 50%`
4. **Positive Expectancy:** `Expected Payoff > 0`

---

## 4. Award Categories & Ranking Order

### Main Awards (Up to 4 Awards)
1. **Best Alpha Award (Alpha Model — 3 Awards)**
   - **Additional Criteria:** `Portfolio Total Return >= 0` **AND** `Excess Return >= 0`
   - **Ranking Priority:**
     1. Highest **Excess Return**
     2. Highest **Calmar Ratio**
     3. Highest **Portfolio Total Return**
2. **Best Risk Control Award (Survival Model — 1 Award)**
   - **Ranking Priority:**
     1. Highest **Calmar Ratio**
     2. Highest **Excess Return**
     3. Lowest **Portfolio Maximum Drawdown**

### Additional Awards (Up to 10 Awards)
- **Most Active Trader Award (5 Awards):** Ranked by highest **Round-Trips**
- **Precision Trader Award (5 Awards):** Ranked by highest **Win Rate**

---

## 5. Exact Metric Formulas

### Group 1: Market Reference & Benchmark
- **Benchmark Return (Cumulative):**
  $$\text{Benchmark Return} = \frac{\text{Index}_{\text{end}} - \text{Index}_{\text{start}}}{\text{Index}_{\text{start}}}$$
  *(Uses official daily closing SET50 Price Index at competition start and end; cumulative over the full competition period.)*
- **Benchmark Maximum Drawdown:**
  $$\text{Benchmark Max DD} = \frac{\text{Peak}_{\text{index}} - \text{Trough}_{\text{index}}}{\text{Peak}_{\text{index}}}$$
  *(Computed from daily closing index values only; trough tracking ends when the index recovers to a new running peak.)*

### Group 2: Portfolio Performance
- **Net Asset Value (NAV):** Market value of held securities (at daily closing price) + remaining cash.
- **Portfolio Total Return (Cumulative):**
  $$\text{Portfolio Total Return} = \frac{\text{NAV}_{\text{end}} - \text{NAV}_{\text{start}}}{\text{NAV}_{\text{start}}}$$
- **Portfolio Maximum Drawdown:**
  $$\text{Portfolio Max DD} = \frac{\text{Peak}_{\text{NAV}} - \text{Trough}_{\text{NAV}}}{\text{Peak}_{\text{NAV}}}$$
  *(Computed from daily closing NAV only; trough tracking ends when NAV recovers to a new running peak.)*
- **Excess Return:**
  $$\text{Excess Return} = \text{Portfolio Total Return} - \text{Benchmark Return}$$
- **Calmar Ratio:**
  $$\text{Calmar Ratio} = \frac{\text{Portfolio Total Return}}{\text{Portfolio Max DD}}$$
  *(Uses cumulative Portfolio Total Return divided by absolute percentage Portfolio Max DD.)*

### Group 3: Trading Activity
- **Round-Trip (Per-Symbol, FIFO):**
  - Calculated independently per stock symbol (transactions across different symbols cannot be matched).
  - Uses **First-In, First-Out (FIFO)** lot matching based on actual recorded transaction timestamps.
  - Partial fills match proportionally against the oldest open lot.
  - `+1 Round-Trip` is triggered only when an opened Buy lot's full volume is completely closed by Sell order(s). Overnight holds count once fully closed.
- **Average Portfolio Exposure:**
  $$\text{Average Portfolio Exposure} = \frac{\sum_{t=1}^{T} \text{Invested Value}_t}{\sum_{t=1}^{T} \text{NAV}_t}$$
  *(Where $T$ is the total number of trading days in the competition, evaluated at daily closing prices.)*

### Group 4: Trade Quality (Closed Round-Trips Only)
- *Scope:* Computed only on Round-Trips completely closed during the competition. Open positions remaining at the end of the competition are excluded. Net profit is calculated after competition fees and costs using FIFO matching.
- **Win Rate:**
  $$\text{Win Rate} = \frac{\text{Number of Profitable Round-Trips}}{\text{Total Closed Round-Trips}}$$
  *(Break-even Round-Trips with Net Profit = 0 are classified as neither win nor loss and are excluded from the calculation.)*
- **Expected Payoff (Currency/Return per Round-Trip):**
  $$\text{Expected Payoff} = (\text{Win Rate} \times \text{Avg Gain}) - (\text{Loss Rate} \times \text{Avg Loss})$$
  *(Where $\text{Loss Rate} = 1 - \text{Win Rate}$, and $\text{Avg Loss}$ is expressed as a positive/absolute value.)*

---

## 6. Award Allocation & Eligibility Conditions
- **Team-Count Thresholds (Ranked Teams Passing Pre-Competition Test):**
  - `< 20` teams: Award count and value may be adjusted at KGI's discretion.
  - `< 40` teams: Up to 4 Main Awards (must pass Common Criteria).
  - `>= 40` teams: Up to 14 total awards — 4 Main Awards + 10 Additional Awards (must pass Common Criteria).
  - `0` teams passing Common Criteria: Handled at KGI's discretion; `0` teams passing pre-competition test: all awards withheld.
- **Eligibility:**
  - Undergraduate or Master's students at the same MOU-partnered university, age `<= 35`, max `2` members per team, not employed by any securities firm or bank.
  - Past 1st, 2nd, or 3rd place winners from 2024 or 2025 are ineligible for 2026 prizes.
  - Any fraud, rule violation, or false information results in immediate disqualification and prize revocation.