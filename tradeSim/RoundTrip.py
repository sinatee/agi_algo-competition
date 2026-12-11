"""
Round-trip tables: which buy lot every sell came out of, laid out like
Table_1 (Order Flow) and Table_2 (Lot Summary) of the KGI Performance
Metrics rulebook -- the evidence behind Total Round-Trip, Win Rate and
Expected Payoff.

Rebuilt from scratch from the team's transaction log every time (the log
holds every fill since the portfolio started, so lots bought on earlier days
are included), with the engine's own rules (Portfolio.add_stock /
decrease_stock_volume):
  - one buy order is one lot, however many fills it took (the buy price is
    averaged over the fills, fees included);
  - sells take from the oldest lot of the same symbol first (FIFO);
  - a lot sold down to 0 is one Round-Trip.
Then every lot is checked against what the engine itself recorded in
<team>_portfolio.json (round_trips for closed lots, stocksList for open
ones). Two independent routes to the same answer: if they agree, the table
is what the engine scored.

Writes into <team folder>/round_trips/:
  <team>_rt_by_symbol.csv    one row per stock -- start here
  <team>_rt_order_flow.csv   Table_1: one row per order, what each sell matched
  <team>_rt_lot_summary.csv  Table_2: one row per lot, where it was closed
  <team>_rt_check.csv        this table vs the engine

Only reads the engine's files; never changes them.

    from tradeSim import RoundTrip
    check = RoundTrip.build_tables("result/my_team", "my_team")
"""
import csv
import json
import os
from collections import defaultdict, deque

from .CommissionService import commissionService

PNL_TOLERANCE = 0.01   # baht per lot: the engine and this sum the same floats in a different order

CHECK_COLUMNS = [
    "University", "Team", "First day", "Last day", "Days",
    "Closed lots (table)", "Closed lots (engine)", "Open lots (table)", "Open lots (engine)",
    "Lots that differ", "Unmatched sell volume", "Result",
]


def replay(log_path):
    """FIFO over the transaction log. Returns (orders, lots, dates,
    unmatched): orders and lots as dicts in time order, the trading dates
    seen, and how many shares were sold with no lot to take them from
    (always 0 for a log the engine wrote)."""
    open_lots = defaultdict(deque)     # symbol -> lots still held, oldest first
    lots = {}                          # buy order number -> lot
    orders = {}                        # order number -> Order Flow row
    outstanding = defaultdict(int)     # symbol -> shares held
    dates = []
    unmatched = 0

    with open(log_path, newline="", encoding="utf-8") as f:
        for t in csv.DictReader(f):
            num, sym, side, vol = t["Order Number"], t["Symbol"], t["Side"], int(t["Volume"])
            when = t["Timestamp"]
            if not dates or dates[-1] != when[:10]:
                dates.append(when[:10])
            unit = commissionService.cal_unit_cost(vol, float(t["Price"]), side)
            o = orders.setdefault(num, {
                "num": num, "time": when, "symbol": sym, "side": side,
                "bought": 0, "sold": 0, "matched": [], "outstanding": 0, "closed": 0, "pnl": 0.0,
            })
            if side == "Buy":
                o["bought"] += vol
                lot = lots.get(num)
                if lot is None:
                    lot = lots[num] = {
                        "id": num, "symbol": sym, "opened": when, "volume": 0, "sold": 0,
                        "cost": unit, "closed_by": "", "closed": "", "pnl": 0.0,
                    }
                    open_lots[sym].append(lot)
                held = lot["volume"] - lot["sold"]
                lot["cost"] = (lot["cost"] * held + unit * vol) / (held + vol)
                lot["volume"] += vol
                outstanding[sym] += vol
            else:
                o["sold"] += vol
                left = vol
                while left and open_lots[sym]:
                    lot = open_lots[sym][0]
                    take = min(lot["volume"] - lot["sold"], left)
                    pnl = (unit - lot["cost"]) * take
                    lot["sold"] += take
                    lot["pnl"] += pnl
                    o["pnl"] += pnl
                    o["matched"].append(f"{take:,} [{lot['id']}]")
                    left -= take
                    outstanding[sym] -= take
                    if lot["sold"] == lot["volume"]:
                        lot["closed_by"], lot["closed"] = num, when
                        o["closed"] += 1
                        open_lots[sym].popleft()
                unmatched += left
            o["outstanding"] = outstanding[sym]

    # By symbol, keeping time order within each (sorted() is stable).
    return (sorted(orders.values(), key=lambda r: r["symbol"]),
            sorted(lots.values(), key=lambda r: r["symbol"]),
            dates, unmatched)


def outcome(lot):
    if lot["closed_by"] == "":
        return "Open"
    return "Win" if lot["pnl"] > 0 else "Loss" if lot["pnl"] < 0 else "Breakeven"


def compare_with_engine(portfolio_path, lots):
    """Lots whose close (order, volume, P&L) or open holding differ from
    the engine's own record, as (lot id, what the engine has) pairs."""
    with open(portfolio_path, encoding="utf-8") as f:
        pf = json.load(f)
    engine_closed = {rt["opened_at_order"]: rt for rt in pf.get("round_trips", [])}
    engine_open = {s["order_opened_at"]: s for s in pf.get("stocksList", [])}

    differ = []
    for lot in lots:
        if lot["closed_by"]:
            e = engine_closed.pop(lot["id"], None)
            same = (e is not None and e["closed_at_order"] == lot["closed_by"]
                    and e["open_volume"] == lot["volume"]
                    and abs(e["realized_pnl"] - lot["pnl"]) <= PNL_TOLERANCE)
        else:
            e = engine_open.pop(lot["id"], None)
            same = e is not None and e["actual_vol"] == lot["volume"] - lot["sold"]
        if not same:
            differ.append((lot["id"], e))
    # Whatever the engine has that this table does not.
    differ += [(lot_id, e) for lot_id, e in {**engine_closed, **engine_open}.items()]
    return differ, len(pf.get("round_trips", [])), len(pf.get("stocksList", []))


def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def build_tables(team_folder, team, university=""):
    """Write the team's tables into <team_folder>/round_trips/. Returns the
    check row (see CHECK_COLUMNS; its last item is "MATCH" or "DIFFERENT"),
    or None when the team has no trades yet.

    team_folder is the folder holding <team>_transaction_log.csv and
    <team>_portfolio.json: result/<team> for a run from the notebook."""
    log_path = os.path.join(team_folder, f"{team}_transaction_log.csv")
    pf_path = os.path.join(team_folder, f"{team}_portfolio.json")
    if not os.path.exists(log_path):
        return None
    orders, lots, dates, unmatched = replay(log_path)
    if not orders:
        return None

    if os.path.exists(pf_path):
        differ, engine_closed, engine_open = compare_with_engine(pf_path, lots)
    else:
        differ, engine_closed, engine_open = [("portfolio.json", "missing")], "", ""
    closed = sum(1 for lot in lots if lot["closed_by"])
    result = "MATCH" if not differ and not unmatched else "DIFFERENT"

    out = os.path.join(team_folder, "round_trips")
    os.makedirs(out, exist_ok=True)
    name = lambda part: os.path.join(out, f"{team}_rt_{part}.csv")

    def days_held(lot):
        end = lot["closed"][:10] if lot["closed_by"] else dates[-1]
        return dates.index(end) - dates.index(lot["opened"][:10])

    write_csv(name("order_flow"),
              ["Symbol", "Order No", "Time", "Buy volume", "Sell volume", "FIFO Matched Volume",
               "Outstanding Volume", "Round-Trip Trigger", "Realized P&L"],
              [[o["symbol"], o["num"], o["time"], o["bought"] or "-", o["sold"] or "-",
                " + ".join(o["matched"]) or "-", o["outstanding"],
                f"+{o['closed']}" if o["closed"] else 0,
                round(o["pnl"], 2) if o["side"] == "Sell" else "-"] for o in orders])

    write_csv(name("lot_summary"),
              ["Symbol", "Lot ID (= buy order)", "Opened at", "Initial volume", "Total Closed volume",
               "Outstanding /Lot", "Closed at Order", "Closed at", "Days held", "Round-Trip",
               "Cost/Share (incl. fees)", "Lot P&L", "Outcome"],
              [[lot["symbol"], lot["id"], lot["opened"], lot["volume"], lot["sold"],
                lot["volume"] - lot["sold"], lot["closed_by"] or "-", lot["closed"] or "-",
                days_held(lot), 1 if lot["closed_by"] else 0, round(lot["cost"], 4),
                round(lot["pnl"], 2), outcome(lot)] for lot in lots])

    per = defaultdict(lambda: defaultdict(float))
    for o in orders:
        per[o["symbol"]]["buys" if o["side"] == "Buy" else "sells"] += 1
    for lot in lots:
        d = per[lot["symbol"]]
        d["lots"] += 1
        d[outcome(lot)] += 1
        if lot["closed_by"]:
            d["pnl"] += lot["pnl"]
        d["held"] += lot["volume"] - lot["sold"]
        d["overnight"] += days_held(lot) > 0
    rows = [[sym, int(d["buys"]), int(d["sells"]), int(d["lots"]),
             int(d["Win"] + d["Loss"] + d["Breakeven"]), int(d["Win"]), int(d["Loss"]),
             int(d["Breakeven"]), int(d["Open"]), round(d["pnl"], 2), int(d["held"]), int(d["overnight"])]
            for sym, d in sorted(per.items())]
    rows.append(["TOTAL"] + [round(sum(r[i] for r in rows), 2) for i in range(1, len(rows[0]))])
    write_csv(name("by_symbol"),
              ["Symbol", "Buy orders", "Sell orders", "Lots", "Round-Trips", "Win", "Loss", "Breakeven",
               "Open lots", "Realized P&L (closed lots)", "Outstanding Volume", "Lots held overnight"],
              rows)

    check = [university, team, dates[0], dates[-1], len(dates), closed, engine_closed,
             len(lots) - closed, engine_open, len(differ), unmatched, result]
    write_csv(name("check"), ["Check", "Value"],
              list(zip(CHECK_COLUMNS, check))
              + [[f"differs: {lot_id}", json.dumps(e) if e else "not in engine"] for lot_id, e in differ[:50]])
    return check
