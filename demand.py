"""Supply, demand, hot-item screening, and AITL (Agent-in-the-Loop) tracking for Project Apple.

Verified Hypixel Bazaar v2 quick_status mapping (checked live Dec 24, 2026):
- sell_summary / bid_price (sellPrice)      : open BUY orders (what instant-SELL pays)
- buy_summary  / ask_price (buyPrice)       : open SELL offers (what instant-BUY costs)
- bid_vol      (sellVolume)                 : total units waiting in open BUY orders
- ask_vol      (buyVolume)                  : total units waiting in open SELL offers
- inst_sold_week   (sellMovingWeek)         : 7d proxy including live state
- inst_bought_week (buyMovingWeek)          : 7d proxy including live state
- bid_orders   (sellOrders)                 : count of open BUY orders
- ask_orders   (buyOrders)                  : count of open SELL offers

Executable prices and spreads always use top-of-book `quote` (not quick_status 2%-weighted averages)
to avoid dust-bid distortions such as SHARD_NEWT, CORRUPT_SOIL, or TITANIC_EXP_BOTTLE.
"""

from __future__ import annotations

import json
import sqlite3
import time
from collections import defaultdict
from datetime import datetime, timezone
from math import isfinite
from statistics import median
from typing import Any


SEED_WATCHLIST: list[tuple[str, str, str, str, str, float, str]] = [
    (
        "MITHRIL_PLATE",
        "testing",
        "HotM 3 18h Forge feeding 45B/d demand w/ <2h sell wall; instant-sell floor strongly positive.",
        "ds>=1.2;sup<=0.5;bid_net>=500000",
        "sup>=3.0;bid_drop>=15",
        10_000_000.0,
        "Verify HotM 3+ & free Forge slots before starting 1 job.",
    ),
    (
        "GEMSTONE_MIXTURE",
        "watching",
        "HotM 4 4h Forge feeding ~39B/d demand w/ ~2h sell wall; high coins/slot-h.",
        "ds>=1.2;sup<=0.5;bid_net>=300000",
        "sup>=2.5;bid_drop>=15",
        2_000_000.0,
        "Pair with 4h active windows or longer overnight plates.",
    ),
    (
        "BRAIDED_GRIFFIN_FEATHER",
        "watching",
        "Diana-linked Terminator input (160 Griffin Feather + 256 Soul String); strong D/S>8x.",
        "ds>=2.0;sup<=1.5;offer_net>=300000",
        "ds<1.0;sup>=3.0;bid_drop>=12",
        25_000_000.0,
        "Order Feathers instead of instant-buy; verify recipe preview before committing capital.",
    ),
    (
        "SOULFLOW",
        "watching",
        "Structural consumer sink (D/S ~1.75x) underpinning Tier-infinity Soulflow Engine minions.",
        "ds>=1.1;ask>=30000",
        "ds<0.8;sup>=3.0;bid_drop>=20",
        10_000_000.0,
        "Compare vs NPC-backed Snow/Slime floor; diversify slots.",
    ),
    (
        "INK_SACK",
        "rejected",
        "Post-0.28 Squid XI hype crash benchmark (745 -> 18 bid); track only to avoid repeating.",
        "",
        "ds<1.0",
        0.0,
        "Rejected Dec 24: supply flood crushed price ~98%.",
    ),
]


def ensure_demand_tables(db: sqlite3.Connection) -> None:
    """Create bz_flow, flow_hour, and demand_watch tables non-destructively and seed defaults."""
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS bz_flow(
            ts INTEGER,
            id TEXT,
            bid_price REAL,
            ask_price REAL,
            bid_vol INTEGER,
            ask_vol INTEGER,
            inst_sold_week INTEGER,
            inst_bought_week INTEGER,
            bid_orders INTEGER,
            ask_orders INTEGER,
            PRIMARY KEY(ts, id)
        );
        CREATE INDEX IF NOT EXISTS by_flow_id ON bz_flow(id, ts);
        CREATE TABLE IF NOT EXISTS flow_hour(
            ts INTEGER,
            id TEXT,
            samples INTEGER,
            avg_bid REAL,
            avg_ask REAL,
            avg_bid_vol REAL,
            avg_ask_vol REAL,
            max_inst_bought_week INTEGER,
            max_inst_sold_week INTEGER,
            avg_bid_orders REAL,
            avg_ask_orders REAL,
            PRIMARY KEY(ts, id)
        );
        CREATE TABLE IF NOT EXISTS demand_watch(
            item TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            added_ts INTEGER NOT NULL,
            hypothesis TEXT NOT NULL,
            trigger_rule TEXT,
            stop_rule TEXT,
            max_capital REAL DEFAULT 0,
            last_review_ts INTEGER,
            outcome_note TEXT
        );
        """
    )
    db.executescript("""
        CREATE TABLE IF NOT EXISTS watch_history AS
            SELECT * FROM demand_watch WHERE 0;
        CREATE TRIGGER IF NOT EXISTS watch_insert AFTER INSERT ON demand_watch
        BEGIN INSERT INTO watch_history SELECT * FROM demand_watch WHERE item=new.item; END;
        CREATE TRIGGER IF NOT EXISTS watch_change AFTER UPDATE ON demand_watch
        BEGIN INSERT INTO watch_history SELECT * FROM demand_watch WHERE item=new.item; END;
        INSERT INTO watch_history SELECT w.* FROM demand_watch w
        WHERE NOT EXISTS (SELECT 1 FROM watch_history h WHERE h.item=w.item);
    """)
    now_ms = int(time.time() * 1000)
    for item, st, hyp, trig, stop, cap, note in SEED_WATCHLIST:
        db.execute(
            """INSERT OR IGNORE INTO demand_watch(
                item, status, added_ts, hypothesis, trigger_rule, stop_rule, max_capital, last_review_ts, outcome_note
            ) VALUES(?,?,?,?,?,?,?,?,?)""",
            (item, st, now_ms, hyp, trig, stop, cap, now_ms, note),
        )
    db.commit()


def watch_add(
    db: sqlite3.Connection,
    item: str,
    hypothesis: str,
    status: str = "watching",
    trigger_rule: str = "",
    stop_rule: str = "",
    max_capital: float = 0.0,
    outcome_note: str = "",
) -> None:
    """Keep the original creation time and archive each revision."""
    if not isfinite(max_capital) or max_capital < 0:
        raise ValueError("Invalid capital limit")
    _parse_rule(trigger_rule)
    _parse_rule(stop_rule)
    ensure_demand_tables(db)
    valid_statuses = {"watching", "testing", "active", "paused", "rejected"}
    if status not in valid_statuses:
        raise ValueError(f"Invalid status {status!r}; expected one of {sorted(valid_statuses)}")
    now_ms = int(time.time() * 1000)
    db.execute(
        """INSERT INTO demand_watch(
            item, status, added_ts, hypothesis, trigger_rule, stop_rule, max_capital, last_review_ts, outcome_note
        ) VALUES(?,?,?,?,?,?,?,?,?)
        ON CONFLICT(item) DO UPDATE SET status=excluded.status,
        hypothesis=excluded.hypothesis, trigger_rule=excluded.trigger_rule,
        stop_rule=excluded.stop_rule, max_capital=excluded.max_capital,
        last_review_ts=excluded.last_review_ts, outcome_note=excluded.outcome_note""",
        (item.upper(), status, now_ms, hypothesis, trigger_rule, stop_rule, float(max_capital), now_ms, outcome_note),
    )
    db.commit()


def watch_set_status(db: sqlite3.Connection, item: str, status: str, outcome_note: str = "") -> bool:
    """Update status and outcome_note for an existing demand_watch item."""
    ensure_demand_tables(db)
    valid_statuses = {"watching", "testing", "active", "paused", "rejected"}
    if status not in valid_statuses:
        raise ValueError(f"Invalid status {status!r}; expected one of {sorted(valid_statuses)}")
    now_ms = int(time.time() * 1000)
    cur = db.execute(
        "UPDATE demand_watch SET status=?, last_review_ts=?, outcome_note=? WHERE item=?",
        (status, now_ms, outcome_note, item.upper()),
    )
    db.commit()
    return cur.rowcount > 0


def _latest_flow_pair(db: sqlite3.Connection, cutoff: int) -> tuple[int | None, int | None]:
    rows = db.execute("SELECT DISTINCT ts FROM bz_flow WHERE ts<=? ORDER BY ts DESC LIMIT 2",(cutoff,)).fetchall()
    if not rows:
        return None, None
    ts_now = int(rows[0][0])
    ts_prev = int(rows[1][0]) if len(rows) > 1 else None
    return ts_now, ts_prev


def _parse_rule(rule: str | None) -> list[tuple[str, str, float]]:
    """Parse semicolon-delimited clauses like 'ds>=1.2;sup<=0.5;bid_drop>=15'."""
    if not rule:
        return []
    out: list[tuple[str, str, float]] = []
    for raw in rule.split(";"):
        clause = raw.strip()
        if not clause:
            continue
        for op in (">=", "<=", ">", "<", "="):
            if op in clause:
                k, v = clause.split(op, 1)
                try:
                    if k.strip() not in {"bid","ask","ds","sup","spr","turn","offer_net","bid_net","bid_drop"} or not isfinite(float(v)):
                        raise ValueError
                    out.append((k.strip(), op, float(v.strip())))
                except ValueError:
                    raise ValueError("Invalid watch clause: " + clause)
                break
        else:
            raise ValueError("Invalid watch clause: " + clause)
    return out


def _cmp(lhs: float | None, op: str, rhs: float) -> bool:
    if lhs is None or not isfinite(lhs):
        return False
    if op == ">=":
        return lhs >= rhs
    if op == "<=":
        return lhs <= rhs
    if op == ">":
        return lhs > rhs
    if op == "<":
        return lhs < rhs
    if op == "=":
        return abs(lhs - rhs) < 1e-9
    return False


def _evaluate_rule(rule: str | None, metrics: dict[str, float | None], mode: str) -> tuple[bool, list[str]]:
    """Evaluate trigger ('all') or stop ('any') clauses against live item metrics."""
    clauses = _parse_rule(rule)
    if not clauses:
        return False, []
    matched: list[str] = []
    results: list[bool] = []
    for k, op, rhs in clauses:
        lhs = metrics.get(k)
        ok = _cmp(lhs, op, rhs)
        results.append(ok)
        if ok:
            matched.append(f"{k}{op}{rhs:g} (now {lhs:,.2f})" if lhs is not None else f"{k}{op}{rhs:g}")
    if mode == "all":
        return all(results), matched
    return any(results), matched


def _compute_metrics_map(
    db: sqlite3.Connection,
    desk: Any,
    ts_now: int,
    ts_prev: int | None = None,
) -> dict[str, dict[str, Any]]:
    """Build per-item supply/demand snapshot using quote top-of-book + bz_flow volume/velocity."""
    prev_map: dict[str, tuple[Any, ...]] = {}
    dt_hours: float | None = None
    if ts_prev is not None and ts_now > ts_prev:
        dt_hours = (ts_now - ts_prev) / 3_600_000.0
        for row in db.execute(
            "SELECT f.id,q.bid,q.ask,f.bid_vol,f.ask_vol,f.inst_sold_week,f.inst_bought_week FROM bz_flow f JOIN quote q USING(ts,id) WHERE f.ts=?",
            (ts_prev,),
        ):
            prev_map[row[0]] = row[1:]

    # Build full-method route lookup (including Forge/Fusion/Garden)
    from apple import Desk

    full_desk = Desk(
        db,
        ts_now,
        desk.blocked,
        round((1.0 - desk.tax) * 100.0, 6),
        methods=("Anvil", "Craft", "Salvage", "Forge", "Fusion", "Garden"),
    )

    items: dict[str, dict[str, Any]] = {}
    for (
        id_,
        qs_bid,
        qs_ask,
        bid_vol,
        ask_vol,
        sold_wk,
        bought_wk,
        bid_orders,
        ask_orders,
    ) in db.execute(
        """SELECT id, bid_price, ask_price, bid_vol, ask_vol, inst_sold_week,
                  inst_bought_week, bid_orders, ask_orders
           FROM bz_flow WHERE ts=?""",
        (ts_now,),
    ):
        bids, asks = full_desk.books.get(id_, [[], []])
        top_bid = float(bids[0][0]) if bids else 0.0
        top_ask = float(asks[0][0]) if asks else 0.0
        top_bid_orders = int(bids[0][2]) if bids else 0
        top_ask_orders = int(asks[0][2]) if asks else 0
        top3_bid_units = sum(float(x[1]) for x in bids[:3]) if bids else 0.0
        top_bid_share = (float(bids[0][1]) / top3_bid_units) if (bids and top3_bid_units > 0) else 0.0

        daily_bought = float(bought_wk or 0) / 7.0
        daily_sold = float(sold_wk or 0) / 7.0
        daily_turnover = daily_bought * top_ask if top_ask > 0 else 0.0
        ds_ratio = float(bought_wk or 0) / max(float(sold_wk or 0), 1.0)
        days_supply = float(ask_vol or 0) / max(daily_bought, 1e-6) if daily_bought > 0 else float("inf")
        buy_backlog_days = float(bid_vol or 0) / max(daily_sold, 1e-6) if daily_sold > 0 else float("inf")
        spread_net_pct = (
            ((top_ask * full_desk.tax - top_bid) / top_bid * 100.0)
            if (top_bid > 0 and top_ask > top_bid)
            else 0.0
        )
        dust_or_crossed = (top_ask < 1.0) or (top_bid < 1.0) or (top_ask <= top_bid)
        lottery_spread = (top_bid > 0 and top_ask / top_bid > 1.5)
        single_top_bid = (top_bid_share > 0.8 and top_bid_orders == 1)

        # Delta metrics vs prior bz_flow snapshot (when available)
        bid_drop_pct: float | None = None
        d_ask_pct: float | None = None
        d_ask_vol_pct: float | None = None
        d_bought_wk: int | None = None
        rolling_decay = False
        if id_ in prev_map:
            p_bid, p_ask, p_bvol, p_avol, p_sold_wk, p_bought_wk = prev_map[id_]
            if p_bid and p_bid > 0 and top_bid > 0:
                bid_chg = (top_bid - p_bid) / p_bid * 100.0
                bid_drop_pct = max(0.0, -bid_chg)
            if p_ask and p_ask > 0 and top_ask > 0:
                d_ask_pct = (top_ask - p_ask) / p_ask * 100.0
            if p_avol and p_avol > 0:
                d_ask_vol_pct = (float(ask_vol or 0) - float(p_avol)) / float(p_avol) * 100.0
            d_bought_wk = int(bought_wk or 0) - int(p_bought_wk or 0)
            if d_bought_wk < 0:
                rolling_decay = True

        # Best direct supply route across Craft/Anvil/Salvage/Forge/Fusion/Garden
        best_route: dict[str, Any] | None = None
        if id_ not in full_desk.blocked and id_ not in full_desk.hot:
            for rid in full_desk.makers.get(id_, []):
                method, _, y, gate, needs = full_desk.routes[rid]
                if not needs or y <= 0:
                    continue
                if gate and "verify" in gate.lower() and id_ == "POTTED_CACTUS":
                    continue
                cost_inst = full_desk.price(needs, 1)
                if not isfinite(cost_inst) or cost_inst <= 0:
                    continue
                # Conservative order cost (top bid of inputs) for Bull scenario
                cost_ord = 0.0
                ord_ok = True
                for inp, qty in needs.items():
                    ib = full_desk.books.get(inp, [[], []])[0]
                    if not ib:
                        ord_ok = False
                        break
                    cost_ord += float(ib[0][0]) * qty
                if not ord_ok:
                    cost_ord = cost_inst
                rev_offer = top_ask * full_desk.tax * y if top_ask > 0 else 0.0
                gross = full_desk.price({id_: y}, 0)
                if not isfinite(gross):
                    continue
                rev_bid = gross * full_desk.tax
                offer_net = rev_offer - cost_inst
                bid_net = rev_bid - cost_inst
                bull_net = rev_offer - cost_ord
                bear_net = (rev_bid * 0.9) - cost_inst
                if best_route is None or bid_net/y > best_route["bid_net"]/best_route["yield"]:
                    best_route = {
                        "route_id": rid,
                        "method": method,
                        "yield": float(y),
                        "gate": gate or "",
                        "cost_inst": cost_inst,
                        "cost_order": cost_ord,
                        "bid_net": bid_net,
                        "offer_net": offer_net,
                        "bull_net": bull_net,
                        "bear_net": bear_net,
                        "inputs": dict(needs),
                    }

        npc_val = float(full_desk.npc.get(id_, 0.0) or 0.0)
        flags: list[str] = []
        if dust_or_crossed:
            flags.append("DUST_OR_CROSSED")
        if lottery_spread:
            flags.append("LOTTERY_SPREAD")
        if single_top_bid:
            flags.append("SINGLE_TOP_BID")
        if rolling_decay:
            flags.append("ROLLING_WINDOW_DECAY")
        if npc_val > 0 and 0 < top_ask < npc_val:
            flags.append("BELOW_NPC")
        if best_route and best_route["gate"] and any(w in best_route["gate"] for w in ("HotM", "Requires:", "verify")):
            flags.append("CHECK_GATE")

        items[id_] = {
            "item": id_,
            "top_bid": top_bid,
            "top_ask": top_ask,
            "bid_vol": int(bid_vol or 0),
            "ask_vol": int(ask_vol or 0),
            "inst_sold_week": int(sold_wk or 0),
            "inst_bought_week": int(bought_wk or 0),
            "bid_orders": int(bid_orders or 0),
            "ask_orders": int(ask_orders or 0),
            "top_bid_orders": top_bid_orders,
            "top_ask_orders": top_ask_orders,
            "top_bid_share": top_bid_share,
            "daily_bought": daily_bought,
            "daily_sold": daily_sold,
            "daily_turnover": daily_turnover,
            "ds_ratio": ds_ratio,
            "days_supply": days_supply if isfinite(days_supply) else 9999.0,
            "buy_backlog_days": buy_backlog_days if isfinite(buy_backlog_days) else 9999.0,
            "spread_net_pct": spread_net_pct,
            "npc_value": npc_val,
            "route": best_route,
            "flags": flags,
            "dust_or_crossed": dust_or_crossed,
            "lottery_spread": lottery_spread,
            "dt_hours": dt_hours,
            "bid_drop_pct": bid_drop_pct,
            "d_ask_pct": d_ask_pct,
            "d_ask_vol_pct": d_ask_vol_pct,
            "d_bought_wk": d_bought_wk,
        }
    return items


def ah_hot_screen(db: sqlite3.Connection, limit: int = 12) -> list[dict[str, Any]]:
    """Summarize highest-turnover ended BIN sales (raw PET lots excluded).

    Note: skyblock/auctions_ended returns a ~60s sample window per pull, NOT full daily volume.
    """
    grouped: dict[str, list[int]] = defaultdict(list)
    for item, price in db.execute(
        "SELECT item, price FROM auction_sales WHERE units=1 AND item!='UNKNOWN' AND bin=1 AND price>0 AND item!='PET'"
    ):
        grouped[item].append(int(price))
    rows: list[dict[str, Any]] = []
    for item, ps in grouped.items():
        ps.sort()
        tot = sum(ps)
        rows.append(
            {
                "item": item,
                "lots": len(ps),
                "total_coins": tot,
                "min": ps[0],
                "median": float(median(ps)),
                "max": ps[-1],
                "note": "Sampled ended-BIN window (check NBT/upgrades before valuing clean base item).",
            }
        )
    rows.sort(key=lambda r: r["total_coins"], reverse=True)
    return rows[:limit]


def _evaluate_watchlist(
    db: sqlite3.Connection, items: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for (
        item,
        status,
        added_ts,
        hyp,
        trig,
        stop,
        cap,
        last_rev_ts,
        note,
    ) in db.execute(
        "SELECT item, status, added_ts, hypothesis, trigger_rule, stop_rule, max_capital, last_review_ts, outcome_note FROM demand_watch ORDER BY status, item"
    ):
        m = items.get(item)
        if not m:
            out.append(
                {
                    "item": item,
                    "status": status,
                    "signal": "NO_DATA",
                    "matched": [],
                    "hypothesis": hyp,
                    "trigger_rule": trig or "",
                    "stop_rule": stop or "",
                    "max_capital": cap or 0.0,
                    "outcome_note": note or "",
                    "metrics": None,
                }
            )
            continue
        rt = m["route"]
        rule_metrics: dict[str, float | None] = {
            "ask": m["top_ask"],
            "bid": m["top_bid"],
            "ds": m["ds_ratio"],
            "sup": m["days_supply"],
            "spr": m["spread_net_pct"],
            "turn": m["daily_turnover"],
            "bid_net": rt["bid_net"] if rt else None,
            "offer_net": rt["offer_net"] if rt else None,
            "bid_drop": m["bid_drop_pct"],
        }
        if status == "paused":
            signal, matched = "PAUSED", []
        elif status == "rejected":
            signal = "REJECTED"
            matched: list[str] = []
        else:
            stop_hit, stop_matched = _evaluate_rule(stop, rule_metrics, "any")
            trig_hit, trig_matched = _evaluate_rule(trig, rule_metrics, "all")
            if stop_hit:
                signal = "STOP_HIT"
                matched = stop_matched
            elif trig_hit and (not rt or not cap or cap <= 0 or rt["cost_inst"] > cap):
                signal, matched = "HOLD", ["Missing route or insufficient capital limit"]
            elif trig_hit and (rt["bid_net"] <= 0 or m["dust_or_crossed"]):
                signal, matched = "HOLD", ["No positive instant exit"]
            elif trig_hit:
                signal = "TRIGGERED"
                matched = trig_matched
            else:
                signal = "HOLD"
                matched = []
        out.append(
            {
                "item": item,
                "status": status,
                "signal": signal,
                "matched": matched,
                "hypothesis": hyp,
                "trigger_rule": trig or "",
                "stop_rule": stop or "",
                "max_capital": cap or 0.0,
                "outcome_note": note or "",
                "metrics": {
                    "top_bid": m["top_bid"],
                    "top_ask": m["top_ask"],
                    "daily_turnover": m["daily_turnover"],
                    "ds_ratio": m["ds_ratio"],
                    "days_supply": m["days_supply"],
                    "spread_net_pct": m["spread_net_pct"],
                    "offer_net": rt["offer_net"] if rt else None,
                    "bid_net": rt["bid_net"] if rt else None,
                    "route_method": rt["method"] if rt else None,
                    "flags": m["flags"],
                },
            }
        )
    return out


def _slim_item(m: dict[str, Any], outcome: str, reason: str) -> dict[str, Any]:
    rt = m["route"]
    return {
        "item": m["item"],
        "outcome": outcome,
        "reason": reason,
        "top_bid": m["top_bid"],
        "top_ask": m["top_ask"],
        "daily_turnover": m["daily_turnover"],
        "ds_ratio": round(m["ds_ratio"], 2),
        "days_supply": round(m["days_supply"], 2),
        "spread_net_pct": round(m["spread_net_pct"], 2),
        "bid_orders": m["bid_orders"],
        "ask_orders": m["ask_orders"],
        "flags": m["flags"],
        "route": (
            {
                "method": rt["method"],
                "gate": rt["gate"],
                "cost_inst": rt["cost_inst"],
                "bid_net": rt["bid_net"],
                "offer_net": rt["offer_net"],
                "bull_net": rt["bull_net"],
                "bear_net": rt["bear_net"],
            }
            if rt
            else None
        ),
    }


def demand_report(
    db: sqlite3.Connection, desk: Any, limit: int = 12
) -> dict[str, Any]:
    """Generate the full supply/demand classification report across Bazaar, Routes, AH, and Watchlist."""
    ensure_demand_tables(db)
    ts_now, ts_prev = _latest_flow_pair(db,desk.ts)
    if ts_now is None:
        return {
            "flow_ts": None,
            "flow_prev_ts": None,
            "flow_snapshots": 0,
            "meetable": [],
            "hot_deficit": [],
            "market_make": [],
            "squeeze_watch": [],
            "saturation_traps": [],
            "ah_hot": ah_hot_screen(db, limit=limit),
            "watchlist": _evaluate_watchlist(db, {}),
            "note": "No bz_flow snapshot yet. Run `python3 collect.py` to populate live supply/demand.",
        }

    n_flow = int(db.execute("SELECT COUNT(DISTINCT ts) FROM bz_flow WHERE ts<=?",(desk.ts,)).fetchone()[0])
    items = _compute_metrics_map(db, desk, ts_now, ts_prev)

    watch = _evaluate_watchlist(db, items)
    age = time.time()*1000-ts_now
    excluded = {row[0] for row in db.execute("SELECT item FROM demand_watch")} | desk.hot | desk.blocked
    for w in watch:
        if w["signal"] == "TRIGGERED":
            if not 0 <= age <= 900000 or desk.ts != ts_now:
                w.update(signal="STALE", matched=["Refresh matching flow and quotes"])
            elif n_flow < 2 or ts_prev is None or ts_now-ts_prev>900000:
                w.update(signal="HOLD", matched=["Need two observations within 15 minutes"])
    items = {k:v for k,v in items.items() if k not in excluded}
    # 1. Meetable hot demand (expensive + real turnover + live positive offer_net route)
    meetable_raw = [
        m
        for m in items.values()
        if not m["dust_or_crossed"]
        and m["top_ask"] >= 25_000
        and m["daily_turnover"] >= 5_000_000
        and m["route"] is not None
        and m["route"]["offer_net"] > 0
    ]
    meetable_raw.sort(key=lambda m: (m["route"]["bid_net"] > 0, m["route"]["offer_net"]), reverse=True)
    meetable = [
        _slim_item(
            m,
            "MEETABLE_INSTANT_FLOOR" if m["route"]["bid_net"] > 0 else "MEETABLE_OFFER_EXIT",
            (
                f"{m['route']['method']} nets {m['route']['bid_net']:+,.0f} instant / {m['route']['offer_net']:+,.0f} offer "
                f"(Bear {m['route']['bear_net']:+,.0f}, Bull {m['route']['bull_net']:+,.0f})"
            ),
        )
        for m in meetable_raw[:limit]
    ]

    # 2. Hot structural deficits (high turnover, D/S>=1.2, <=1.5d sell wall, clean spread)
    deficit_raw = [
        m
        for m in items.values()
        if not m["dust_or_crossed"]
        and not m["lottery_spread"]
        and m["top_ask"] >= 50_000
        and m["daily_turnover"] >= 10_000_000
        and m["ds_ratio"] >= 1.2
        and m["days_supply"] <= 1.5
        and m["bid_orders"] >= 5
        and m["ask_orders"] >= 3
    ]
    deficit_raw.sort(key=lambda m: m["daily_turnover"], reverse=True)
    hot_deficit = [
        _slim_item(
            m,
            "MEETABLE_DEFICIT" if (m["route"] and m["route"]["offer_net"] > 0) else "CONTESTED_OR_GATED",
            f"D/S {m['ds_ratio']:.2f}x, only {m['days_supply']:.2f}d sell wall; verify non-grind supply or passive order fill.",
        )
        for m in deficit_raw[:limit]
    ]

    # 3. Passive market-making (liquid, deep books, tight real top-of-book spread 1.5%..40%)
    mm_raw = [
        m
        for m in items.values()
        if not m["dust_or_crossed"]
        and not m["lottery_spread"]
        and m["top_ask"] >= 10_000
        and m["daily_turnover"] >= 100_000_000
        and 1.5 <= m["spread_net_pct"] <= 40.0
        and m["bid_orders"] >= 10
        and m["ask_orders"] >= 10
        and m["ds_ratio"] >= 0.8
    ]
    mm_raw.sort(key=lambda m: m["daily_turnover"] * m["spread_net_pct"] / 100.0, reverse=True)
    market_make = [
        _slim_item(
            m,
            "MARKET_MAKE",
            f"Buy-order -> sell-offer ~{m['spread_net_pct']:.1f}% net; pool ~{m['daily_turnover']*m['spread_net_pct']/1e8:.1f}B*%/d (risk: undercut/dip).",
        )
        for m in mm_raw[:limit]
    ]

    # 4. Squeeze / shortage watch (<0.25d sell wall = <6h)
    sq_raw = [
        m
        for m in items.values()
        if not m["dust_or_crossed"]
        and not m["lottery_spread"]
        and m["top_ask"] >= 25_000
        and m["daily_turnover"] >= 10_000_000
        and m["days_supply"] <= 0.25
        and m["ds_ratio"] >= 1.5
    ]
    sq_raw.sort(key=lambda m: m["daily_turnover"], reverse=True)
    squeeze_watch = [
        _slim_item(
            m,
            "SQUEEZE_WATCH",
            f"Only {m['days_supply']*24:.1f}h sell wall ({m['ask_orders']} offers) — shortage OR whale squeeze; check 2nd snapshot.",
        )
        for m in sq_raw[:limit]
    ]

    # 5. Saturation traps (sell_wk >= 2 * buy_wk)
    trap_raw = [
        m
        for m in items.values()
        if not m["dust_or_crossed"]
        and m["top_ask"] >= 100
        and m["daily_turnover"] >= 20_000_000
        and m["inst_sold_week"] >= 2 * max(m["inst_bought_week"], 1)
    ]
    trap_raw.sort(key=lambda m: m["inst_sold_week"] / max(m["inst_bought_week"], 1), reverse=True)
    saturation_traps = [
        _slim_item(
            m,
            "NPC_ARB_OK_NOT_HOLD" if (m["npc_value"] > 0 and m["top_ask"] < m["npc_value"]) else "SATURATION_TRAP",
            (
                f"Oversupplied for holding, BUT ask {m['top_ask']:.1f} < NPC {m['npc_value']:.1f} (safe NPC arb)."
                if (m["npc_value"] > 0 and m["top_ask"] < m["npc_value"])
                else f"Instant-sells {m['inst_sold_week']/max(m['inst_bought_week'],1):.1f}x instant-buys ({m['days_supply']:.1f}d wall) — avoid holding."
            ),
        )
        for m in trap_raw[:limit]
    ]

    return {
        "flow_ts": ts_now,
        "flow_prev_ts": ts_prev,
        "flow_snapshots": n_flow,
        "meetable": meetable,
        "hot_deficit": hot_deficit,
        "market_make": market_make,
        "squeeze_watch": squeeze_watch,
        "saturation_traps": saturation_traps,
        "ah_hot": ah_hot_screen(db, limit=limit),
        "watchlist": watch,
        "note": (
            "Moving-week fields include live state. D/S and turnover are proxies. "
            "Supply days assume constant flow and no replenishment. Quotes are snapshots."
        ),
    }


def build_aitl_packet(
    db: sqlite3.Connection, desk: Any, entries: list[dict[str, Any]], limit: int = 8
) -> dict[str, Any]:
    """Build a compact Agent-in-the-Loop (AITL) decision packet for handoff across sessions."""
    from apple import stamp

    rep = demand_report(db, desk, limit=max(limit, 12))
    watched = {w["item"] for w in rep["watchlist"]}
    flow_ts = rep["flow_ts"]
    age_min = ((time.time() * 1000.0 - flow_ts) / 60_000.0) if flow_ts else None
    stale = (age_min is None) or (not 0 <= age_min <= 15 or flow_ts != desk.ts)
    ev = db.execute("SELECT ts, mayor, minister FROM events ORDER BY ts DESC LIMIT 1").fetchone()
    trials = [e for e in entries if e.get("kind") == "trial"]

    triggered = [w for w in rep["watchlist"] if w["signal"] == "TRIGGERED"]
    stops = [w for w in rep["watchlist"] if w["signal"] == "STOP_HIT"]

    if stale:
        next_dec = "Refresh market data with `python3 collect.py` before trusting triggers or placing orders."
    elif stops:
        next_dec = f"Review STOP_HIT items {[w['item'] for w in stops]} before scaling."
    elif rep["flow_snapshots"] < 2:
        next_dec = "Collect another flow snapshot before evaluating demand."
    elif triggered:
        top = triggered[0]
        next_dec = f"Run 1 cheap human-verified test on {top['item']} (cap {top['max_capital']:,.0f}); record result via `python3 apple.py trial`."
    else:
        cand = next((r["item"] for r in rep["meetable"] if r["item"] not in watched and r["route"]["bid_net"]>0), None)
        next_dec = (
            f"Inspect unwatched meetable hot item {cand} and approve `watch add` or `reject`."
            if cand
            else "Hold watchlist; collect another snapshot later to measure velocity deltas."
        )

    return {
        "protocol": "aitl-v1",
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "freshness": {
            "flow_utc": stamp(flow_ts) if flow_ts else "none",
            "flow_age_min": round(age_min, 1) if age_min is not None else None,
            "stale": stale,
            "flow_snapshots": rep["flow_snapshots"],
            "mayor": f"{ev[1]} (Minister: {ev[2]})" if ev else "unknown",
            "unattended_collector": False,
        },
        "watchlist_summary": {
            "total": len(rep["watchlist"]),
            "triggered": [w["item"] for w in triggered],
            "stop_hit": [w["item"] for w in stops],
            "entries": rep["watchlist"],
        },
        "new_candidates": {
            "meetable": [r for r in rep["meetable"] if r["item"] not in watched][:5],
            "hot_deficit": [r for r in rep["hot_deficit"] if r["item"] not in watched][:5],
            "market_make": [r for r in rep["market_make"] if r["item"] not in watched][:3],
        },
        "squeeze_watch": rep["squeeze_watch"][:5],
        "saturation_traps": rep["saturation_traps"][:5],
        "ah_hot": rep["ah_hot"][:5],
        "journal_feedback": {
            "entries": len(entries),
            "closed_trials": len(trials),
            "realized_profit": sum(float(e.get("profit", 0.0)) for e in trials),
            "recent": entries[-5:],
        },
        "next_human_decision": next_dec,
        "guardrails": [
            "No automated trading or account control — human reviews and executes every in-game trade.",
            "Always run 1 cheap test before scaling any triggered item.",
            "Negative delta in buyMovingWeek can be 7-day rolling window decay, not negative sales.",
        ],
    }
