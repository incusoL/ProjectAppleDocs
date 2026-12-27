"""Extended economic analysis for Project Apple.

Includes:
- Versioned route provenance metadata (`route_meta` table, non-destructive).
- Forge slot-hour ranking across all Forge recipes.
- NPC/Bazaar arbitrage screening.
- Ended Auction House BIN comparables (excluding uncomparable raw PET lots).
- Active-time & inconvenience scoring (coins per active minute).
- Forward validation across historical Bazaar snapshots in SQLite.
- Saturation / thin-bid spike anomaly detection.
- Structured twice-weekly (Wednesday/Sunday) review digest.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timezone
from math import ceil, isfinite
from statistics import median
from typing import Any


SEED_PROVENANCE: list[tuple[str, str, str, str, str]] = [
    (
        "ENCHANTMENT_REJUVENATE_5",
        "discovery",
        "2026-12-23",
        "https://api.hypixel.net/v2/skyblock/bazaar",
        "R01: 16x I -> V; measure actual anvil time, XP cost, and fills before scaling.",
    ),
    (
        "ESSENCE_FOSSIL",
        "metadata_verified",
        "2026-12-23",
        "https://api.hypixel.net/v2/resources/skyblock/items",
        "F01: HELIX=25, UGLY_FOSSIL=50, GLACITE_SHARD=25 Fossil Essence confirmed in metadata; verify salvage preview in-game.",
    ),
    (
        "ENCHANTED_INK_PUDDLE",
        "rejected",
        "2026-12-23",
        "https://skyah.net/bazaar/ENCHANTED_INK_PUDDLE",
        "I01: Publicly advertised craft; thin bid vs ask jump on Dec 23. Excluded.",
    ),
    (
        "ENCHANTED_SAND",
        "discovery",
        "2026-12-23",
        "https://hypixelskyblock.minecraft.wiki/w/Enchanted_Sand",
        "G01: Compare 320 Enchanted Sand vs 2 Enchanted Glass before selling.",
    ),
    (
        "COMPOST",
        "discovery",
        "2026-12-23",
        "https://hypixel.net/threads/hypixel-skyblock-0-28-mining-remastered-t5-wolf-slayer-revamps-to-fishing-outpost-pet-luck-clover-helmet.6179435/",
        "S01: 8 Compost + 50k Kat fee for Common->Uncommon Slug; verify George quote & free slot.",
    ),
]


def ensure_route_meta(db: sqlite3.Connection) -> None:
    """Create and seed the non-destructive route_meta provenance table."""
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS route_meta(
            product TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            verified_date TEXT NOT NULL,
            source_url TEXT,
            notes TEXT
        )
        """
    )
    for row in SEED_PROVENANCE:
        db.execute(
            "INSERT OR IGNORE INTO route_meta(product,status,verified_date,source_url,notes) VALUES(?,?,?,?,?)",
            row,
        )
    db.commit()


def get_provenance(db: sqlite3.Connection, product: str) -> dict[str, str]:
    ensure_route_meta(db)
    row = db.execute(
        "SELECT status, verified_date, source_url, notes FROM route_meta WHERE product=?",
        (product,),
    ).fetchone()
    if not row:
        return {"status": "discovery", "verified_date": "", "source_url": "", "notes": ""}
    return {
        "status": row[0],
        "verified_date": row[1],
        "source_url": row[2] or "",
        "notes": row[3] or "",
    }


def _parse_forge_hours(gate: str) -> float:
    m = re.search(r"([0-9]*\.?[0-9]+)\s*h\b", gate or "")
    return float(m.group(1)) if m else 1.0


def forge_screen(desk: Any, allow_npc: bool = False, slots=1, login_hours=0) -> list[dict[str, Any]]:
    """Evaluate all Forge routes by net profit and coins per Forge slot-hour."""
    from math import ceil
    if type(slots) is not int or slots < 1 or not isfinite(login_hours) or login_hours < 0:
        raise ValueError("Invalid slots or login cadence")
    rows: list[dict[str, Any]] = []
    for rid, (method, product, qty, gate, needs) in desk.routes.items():
        if method != "Forge" or not needs or qty <= 0:
            continue
        if str(rid) in desk.blocked or (set(needs) | {product}) & (desk.blocked | desk.hot):
            continue
        needs = {k:n*slots for k,n in needs.items()}
        qty *= slots
        spend = desk.price(needs, 1)
        if not isfinite(spend) or spend <= 0:
            continue
        rev, ch, ok = desk.exit_value(product, qty, allow_npc=allow_npc)
        if not ok:
            continue
        hours = max(_parse_forge_hours(gate), 0.0083333)
        effective = ceil(hours/login_hours)*login_hours if login_hours else hours
        net = rev - spend
        # Include 20s active overhead per Forge claim/start cycle
        active_sec = 25.0 * slots
        rows.append(
            {
                "route_id": rid,
                "product": product,
                "qty": qty,
                "gate": gate,
                "hours": hours, "effective_hours":effective, "slots":slots,
                "spend": spend,
                "revenue": rev,
                "net": net,
                "coins_per_slot_hr": net / (slots * effective),
                "coins_per_active_min": (net * 60.0) / active_sec,
                "channel": ch,
                "buy": dict(needs),
            }
        )
    rows.sort(key=lambda r: r["coins_per_slot_hr"], reverse=True)
    return rows


def npc_arbitrage_screen(desk: Any, min_profit_per_stack: float = 0.0, allowance=None) -> list[dict[str, Any]]:
    """Find Bazaar instant-buy orders priced strictly below NPC sell value."""
    rows: list[dict[str, Any]] = []
    for item, npc_val in desk.npc.items():
        if not npc_val or npc_val <= 0 or item in desk.blocked or item in desk.hot:
            continue
        asks = desk.books.get(item, [[], []])[1]
        if not asks:
            continue
        # Accumulate all levels strictly below NPC value
        units = 0
        spend = 0.0
        for price, avail, _ in asks:
            if price >= npc_val:
                break
            if allowance is not None:
                avail = min(avail, max(0,int(allowance//npc_val)-units))
            units += avail
            spend += price * avail
        if units <= 0:
            continue
        revenue = units * npc_val
        net = revenue - spend
        if net <= min_profit_per_stack:
            continue
        rows.append(
            {
                "item": item,
                "top_ask": asks[0][0],
                "npc_value": npc_val,
                "units_below_npc": int(units),
                "spend": spend,
                "net": net,
                "margin_per_unit": (net / units),
                "warning": "Independent alternative. Check remaining NPC allowance.",
            }
        )
    rows.sort(key=lambda r: r["net"], reverse=True)
    return rows


def ah_comparables(db: sqlite3.Connection, min_lots: int = 2, limit: int = 25) -> list[dict[str, Any]]:
    """Summarize ended BIN Auction House sales; raw PET lots are excluded from averaging."""
    grouped: dict[str, list[int]] = defaultdict(list)
    pet_count = 0
    for item, price, bin_flag in db.execute(
        "SELECT item, price, bin FROM auction_sales WHERE units=1 AND item!='UNKNOWN' AND price > 0"
    ):
        if not bin_flag:
            continue
        if item == "PET":
            pet_count += 1
            continue
        grouped[item].append(int(price))

    rows: list[dict[str, Any]] = []
    for item, prices in grouped.items():
        if len(prices) < min_lots:
            continue
        prices.sort()
        n = len(prices)
        rows.append(
            {
                "item": item,
                "lots": n,
                "min": prices[0],
                "p25": prices[max(0, n // 4)],
                "median": float(median(prices)),
                "p75": prices[min(n - 1, (3 * n) // 4)],
                "max": prices[-1],
                "comparable": True,
            }
        )
    rows.sort(key=lambda r: (r["lots"], r["median"]), reverse=True)
    if pet_count:
        rows.append(
            {
                "item": f"PET ({pet_count} lots excluded)",
                "lots": pet_count,
                "min": 0,
                "p25": 0,
                "median": 0.0,
                "p75": 0,
                "max": 0,
                "comparable": False,
            }
        )
    return rows[:limit]


def estimate_active_time(desk: Any, steps: list[tuple[int, int, float]], buy_basket: dict[str, int]) -> tuple[float, float]:
    """Estimate (active_seconds, idle_seconds) for executing a route plan once.

    Conservative defaults so coins/active minute penalize tedious multi-merge
    or multi-buy chains relative to clean single-step routes.
    """
    active = 20.0 + 6.0 * max(1, len(buy_basket))
    idle = 0.0
    for rid, runs, _ in steps:
        method, product, _, gate, needs = desk.routes[rid]
        if method == "Anvil":
            # Infer merge count from book tier jump if possible (e.g., 16x I -> V = 15 merges)
            total_books = sum(needs.values()) * runs
            merges = max(1, total_books - runs)
            active += 10.0 + 4.0 * merges
        elif method == "Craft":
            active += 5.0 * min(runs, 10)
        elif method == "Salvage":
            active += 18.0 + 2.0 * runs
        elif method == "Forge":
            active += 25.0
            idle += _parse_forge_hours(gate) * 3600.0
        elif method == "Garden":
            active += 20.0
            idle += _parse_forge_hours(gate) * 3600.0
        elif method == "Fusion":
            active += 25.0
    return active, idle


def route_next_test(item: str, method: str, flags: list[str]) -> str:
    if any(f.startswith("DUST_ASK") for f in flags):
        return "Reject dust-ask artifact; check real order depth."
    if item == "ENCHANTMENT_REJUVENATE_5":
        return "R01: Buy 16x I, time merges + XP cost, verify net >100k."
    if item == "ESSENCE_FOSSIL":
        return "F01: Salvage 1 Helix preview, compare NPC vs BZ exit."
    if method == "Anvil":
        return "Time 1 full combine + check book XP cost before scaling."
    if method == "Forge":
        return "Verify HotM tier and slot opportunity cost before starting."
    return "Verify recipe preview and buy 1 unit before scaling."


def forward_validate(db: sqlite3.Connection, tax_pct: float = 1.25) -> list[dict[str, Any]]:
    """Track benchmark hypotheses (R01, F01, UW4, UW5, G01) across all DB snapshots."""
    from apple import Desk

    timestamps = [
        r[0] for r in db.execute("SELECT DISTINCT ts FROM quote ORDER BY ts ASC").fetchall()
    ]
    benchmarks = [
        ("R01_REJUV_I_TO_V", {"ENCHANTMENT_REJUVENATE_1": 16}, {"ENCHANTMENT_REJUVENATE_5": 1}, "16x Rejuvenate I -> V"),
        ("R01_REJUV_III_TO_V", {"ENCHANTMENT_REJUVENATE_3": 4}, {"ENCHANTMENT_REJUVENATE_5": 1}, "4x Rejuvenate III -> V"),
        ("F01_HELIX_SALVAGE", {"HELIX": 1}, {"ESSENCE_FOSSIL": 25}, "1x Helix -> 25 Fossil Essence"),
        ("UW4_II_TO_IV", {"ENCHANTMENT_ULTIMATE_WISE_2": 4}, {"ENCHANTMENT_ULTIMATE_WISE_4": 1}, "4x Ult Wise II -> IV"),
        ("UW5_II_TO_V", {"ENCHANTMENT_ULTIMATE_WISE_2": 8}, {"ENCHANTMENT_ULTIMATE_WISE_5": 1}, "8x Ult Wise II -> V"),
        ("G01_SAND_VS_GLASS", {"ENCHANTED_GLASS": 2}, {"ENCHANTED_SAND": 320}, "320 E-Sand minus 2 E-Glass (bid)"),
    ]
    results: dict[str, list[tuple[int, float]]] = {b[0]: [] for b in benchmarks}
    for ts in timestamps:
        d = Desk(db, ts, set(), tax_pct)
        for key, spend_b, rev_b, _ in benchmarks:
            if key == "G01_SAND_VS_GLASS":
                s_val = d.price(rev_b, 0) * d.tax
                g_val = d.price(spend_b, 0) * d.tax
                if isfinite(s_val) and isfinite(g_val):
                    results[key].append((ts, s_val - g_val))
            else:
                cost = d.price(spend_b, 1)
                rev = d.price(rev_b, 0) * d.tax
                if isfinite(cost) and isfinite(rev) and cost > 0:
                    results[key].append((ts, rev - cost))

    summary: list[dict[str, Any]] = []
    for key, _, _, label in benchmarks:
        pts = results[key]
        if not pts:
            summary.append(
                {
                    "id": key,
                    "label": label,
                    "samples": 0,
                    "positive_pct": 0.0,
                    "median": 0.0,
                    "min": 0.0,
                    "max": 0.0,
                    "latest": 0.0,
                }
            )
            continue
        vals = [v for _, v in pts]
        pos = sum(1 for v in vals if v > 0)
        summary.append(
            {
                "id": key,
                "label": label,
                "samples": len(vals),
                "positive_pct": 100.0 * pos / len(vals),
                "median": float(median(vals)),
                "min": min(vals),
                "max": max(vals),
                "latest": vals[-1],
            }
        )
    return summary


def saturation_alerts(db: sqlite3.Connection, limit: int = 12) -> list[dict[str, Any]]:
    """Detect sudden ask spikes without matching bid support (Ink Puddle pattern)
    comparing the latest snapshot against the earliest snapshot in economy.db."""
    ts_rows = db.execute("SELECT DISTINCT ts FROM quote ORDER BY ts DESC").fetchall()
    if len(ts_rows) < 2:
        return []
    ts_now = ts_rows[0][0]
    ts_prev = ts_rows[min(len(ts_rows) - 1, 5)][0]
    now_map = {
        k: (b, a, json.loads(d))
        for k, b, a, d in db.execute("SELECT id, bid, ask, depth FROM quote WHERE ts=?", (ts_now,))
    }
    prev_map = {
        k: (b, a)
        for k, b, a in db.execute("SELECT id, bid, ask FROM quote WHERE ts=?", (ts_prev,))
    }
    alerts: list[dict[str, Any]] = []
    for k, (bid_n, ask_n, depth_n) in now_map.items():
        if k not in prev_map or not ask_n or not bid_n:
            continue
        bid_p, ask_p = prev_map[k]
        if not ask_p or not bid_p or ask_p < 5000:
            continue
        ask_chg = (ask_n - ask_p) / ask_p
        bid_chg = (bid_n - bid_p) / bid_p
        if ask_chg >= 0.20 and bid_chg <= 0.05:
            ask_levels = depth_n[1] if len(depth_n) > 1 else []
            top_ask_orders = ask_levels[0][2] if ask_levels else 0
            alerts.append(
                {
                    "item": k,
                    "ask_prev": ask_p,
                    "ask_now": ask_n,
                    "ask_pct": ask_chg * 100.0,
                    "bid_pct": bid_chg * 100.0,
                    "top_ask_orders": top_ask_orders,
                    "reason": "Ask jumped ≥20% while bid stayed flat (possible crowding/thin ask).",
                }
            )
    alerts.sort(key=lambda r: r["ask_pct"], reverse=True)
    return alerts[:limit]


def build_review_digest(db: sqlite3.Connection, desk: Any, entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Generate a structured Wednesday/Sunday review digest."""
    from apple import stamp

    ev = db.execute("SELECT ts, mayor, minister FROM events ORDER BY ts DESC LIMIT 1").fetchone()
    n_snaps, ts_min, ts_max = db.execute(
        "SELECT COUNT(DISTINCT ts), MIN(ts), MAX(ts) FROM quote"
    ).fetchone()
    trials = [e for e in entries if e.get("kind") == "trial"]
    total_profit = sum(float(e.get("profit", 0.0)) for e in trials)
    total_active = sum(float(e.get("active", 0.0)) for e in trials)
    pub_cnt = db.execute("SELECT COUNT(*) FROM published").fetchone()[0]
    val = forward_validate(db)
    return {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "snapshot_utc": stamp(ts_max) if ts_max else "unknown",
        "snapshot_range": f"{stamp(ts_min)} → {stamp(ts_max)} ({n_snaps} snapshots)" if ts_min else "none",
        "mayor": f"{ev[1]} (Minister: {ev[2]})" if ev else "unknown",
        "blocked": sorted(desk.blocked),
        "published_exclusions": pub_cnt,
        "journal_entries": len(entries),
        "closed_trials": len(trials),
        "realized_profit": total_profit,
        "realized_cpm": (60.0 * total_profit / total_active) if total_active > 0 else 0.0,
        "validation": val,
        "note": "No unattended background collector running in remote chat. Refresh manually with collect.py.",
        "min_ingame_requests": [
            "G01: One 5-minute Sand run (items collected, travel/sell time, net coins).",
            "M01: One typical placed minion (type, tier, fuel, upgrades, slot count) + 24h hopper delta.",
            "A01: Haste Ring vs Haste Artifact MP check at Maxwell + current bag capacity / spendable coins.",
        ],
    }


# Verified anvil-combinable T1/T2/T3/T4 -> T5 enchantment families.
# Deliberately excludes normal T6->T7 books (Power 7, Protection 7, Sharpness 7, Life Steal 5, etc.)
# and non-combinable drops (e.g. Dedication 4 from Garden Visitors).
VALID_BOOK_PREFIXES: tuple[str, ...] = (
    "ENCHANTMENT_ULTIMATE_WISDOM",
    "ENCHANTMENT_ULTIMATE_LAST_STAND",
    "ENCHANTMENT_REJUVENATE",
    "ENCHANTMENT_ULTIMATE_NO_PAIN_NO_GAIN",
    "ENCHANTMENT_ULTIMATE_WISE",
    "ENCHANTMENT_ULTIMATE_COMBO",
    "ENCHANTMENT_ULTIMATE_BANK",
    "ENCHANTMENT_ULTIMATE_SWARM",
    "ENCHANTMENT_ULTIMATE_SOUL_EATER",
    "ENCHANTMENT_ULTIMATE_LEGION",
    "ENCHANTMENT_ULTIMATE_REND",
    "ENCHANTMENT_ULTIMATE_REFRIGERATE",
    "ENCHANTMENT_ULTIMATE_HABANERO_TACTICS",
    "ENCHANTMENT_CHARM",
    "ENCHANTMENT_FEATHER_FALLING",
    "ENCHANTMENT_INFINITE_QUIVER",
    "ENCHANTMENT_RESPIRATION",
    "ENCHANTMENT_SMARTY_PANTS",
    "ENCHANTMENT_STRONG_MANA",
    "ENCHANTMENT_FEROCIOUS_MANA",
    "ENCHANTMENT_HARDENED_MANA",
    "ENCHANTMENT_MANA_VAMPIRE",
    "ENCHANTMENT_PISCARY",
    "ENCHANTMENT_CAYENNE",
    "ENCHANTMENT_CORRUPTION",
    "ENCHANTMENT_FLASH",
    "ENCHANTMENT_TURBO_WHEAT",
    "ENCHANTMENT_TURBO_CARROT",
    "ENCHANTMENT_TURBO_POTATO",
    "ENCHANTMENT_TURBO_MELON",
    "ENCHANTMENT_TURBO_PUMPKIN",
    "ENCHANTMENT_TURBO_CANE",
    "ENCHANTMENT_TURBO_COCO",
    "ENCHANTMENT_TURBO_CACTUS",
    "ENCHANTMENT_TURBO_MUSHROOMS",
    "ENCHANTMENT_TURBO_WARTS",
)


def ah_bin_net(price: float, derpy: bool = False) -> float:
    """Net AH BIN payout using SkyBlock's tiered creation fee + 1% collection tax (>1M).

    Creation fee: 1% (<10M), 2% (10M-100M), 2.5% (>100M).
    Collection tax: 1% (>1M, capped so payout does not drop below 1M; 4x under Derpy).
    Duration fee (small flat amount) is excluded.
    """
    if price <= 0:
        return 0.0
    if price > 100_000_000:
        creation = price * 0.025
    elif price >= 10_000_000:
        creation = price * 0.02
    else:
        creation = price * 0.01
    if price > 1_000_000:
        tax_rate = 0.04 if derpy else 0.01
        collection = min(price * tax_rate, price - 1_000_000)
    else:
        collection = 0.0
    return price - creation - collection


def book_combines_screen(
    desk: Any, min_net: float = 20_000.0, limit: int = 15
) -> list[dict[str, Any]]:
    """Screen only verified anvil-combinable T1–T4 -> T5 book merges, rejecting dust asks."""
    rows: list[dict[str, Any]] = []
    for pref in VALID_BOOK_PREFIXES:
        out_id = f"{pref}_5"
        if out_id in desk.blocked or out_id in desk.hot:
            continue
        bids = desk.books.get(out_id, [[], []])[0]
        if not bids:
            continue
        rev_net = bids[0][0] * desk.tax
        bid_qty = int(bids[0][1])
        for tier, cnt in ((1, 16), (2, 8), (3, 4), (4, 2)):
            in_id = f"{pref}_{tier}"
            if in_id in desk.blocked or in_id in desk.hot:
                continue
            asks = desk.books.get(in_id, [[], []])[1]
            # Reject dust asks (<1 coin) such as fake 0.1–0.2 listings on Combo/Bank I.
            if not asks or asks[0][0] < 1.0:
                continue
            spend = desk.price({in_id: cnt}, 1)
            if not isfinite(spend) or spend <= 0:
                continue
            net = rev_net - spend
            if net < min_net:
                continue
            merges = cnt - 1
            active_sec = 25.0 + 4.0 * merges
            rows.append(
                {
                    "product": out_id,
                    "input": in_id,
                    "qty": cnt,
                    "tier_jump": f"{cnt}x T{tier}→T5",
                    "spend": spend,
                    "bid_net": rev_net,
                    "bid_qty": bid_qty,
                    "net": net,
                    "roi_pct": (net / spend) * 100.0,
                    "active_sec": active_sec,
                    "cpm": (net * 60.0) / active_sec,
                    "thin_bid": bid_qty <= 2,
                }
            )
    rows.sort(key=lambda r: r["net"], reverse=True)
    return rows[:limit]


_NBT_RISK_KEYWORDS = (
    "HELMET",
    "CHESTPLATE",
    "LEGGINGS",
    "BOOTS",
    "SWORD",
    "BOW",
    "KATANA",
    "GAUNTLET",
    "DRILL",
    "PICKAXE",
    "ROD",
    "AXE",
    "HOE",
    "WAND",
    "STAFF",
    "BLADE",
)


def bz_to_ah_screen(
    desk: Any,
    min_profit: float = 25_000.0,
    min_roi: float = 15.0,
    limit: int = 15,
    derpy: bool = False,
) -> list[dict[str, Any]]:
    """Compare single-step BZ Craft cost against ended AH BIN median payout."""
    grouped: dict[str, list[int]] = defaultdict(list)
    for item, price, bin_flag in desk.db.execute(
        "SELECT item, price, bin FROM auction_sales WHERE units=1 AND item!='UNKNOWN' AND bin=1 AND price>0"
    ):
        if item == "PET":
            continue
        grouped[item].append(int(price))

    rows: list[dict[str, Any]] = []
    for rid, (method, product, qty, gate, needs) in desk.routes.items():
        if method != "Craft" or qty != 1 or not needs or product not in grouped:
            continue
        if str(rid) in desk.blocked or (set(needs) | {product}) & (desk.blocked | desk.hot):
            continue
        spend = desk.price(needs, 1)
        if not isfinite(spend) or spend <= 0:
            continue
        prices = sorted(grouped[product])
        med = float(median(prices))
        payout = ah_bin_net(med, derpy=derpy)
        net = payout - spend
        roi = (net / spend) * 100.0
        if net < min_profit or roi < min_roi:
            continue
        nbt_risk = any(kw in product for kw in _NBT_RISK_KEYWORDS)
        rows.append(
            {
                "product": product,
                "lots": len(prices),
                "ah_min": prices[0],
                "ah_median": med,
                "spend": spend,
                "payout": payout,
                "net": net,
                "roi_pct": roi,
                "gate": gate or "",
                "nbt_risk": nbt_risk,
                "note": "Check clean lowest BIN (NBT/enchants stripped in ended sales)."
                if nbt_risk
                else "Verify clean BIN vs recombed listings before buying inputs.",
            }
        )
    rows.sort(key=lambda r: r["net"], reverse=True)
    return rows[:limit]


def bits_shop_screen(desk: Any) -> dict[str, Any]:
    """Evaluate live coins/bit across liquid Bits Shop exits and Booster Cookie break-even."""
    c_bids = desk.books.get("BOOSTER_COOKIE", [[], []])[0]
    c_asks = desk.books.get("BOOSTER_COOKIE", [[], []])[1]
    cookie_bid = c_bids[0][0] if c_bids else 0.0
    cookie_ask = c_asks[0][0] if c_asks else 0.0

    def ah_med_net(item_id: str) -> tuple[float, int]:
        ps = [
            int(r[0])
            for r in desk.db.execute(
                "SELECT price FROM auction_sales WHERE units=1 AND item!='UNKNOWN' AND item=? AND bin=1 AND price>0 ORDER BY price",
                (item_id,),
            ).fetchall()
        ]
        if not ps:
            return 0.0, 0
        return ah_bin_net(float(median(ps))), len(ps)

    options: list[dict[str, Any]] = []
    gp_net, gp_n = ah_med_net("GOD_POTION_2")
    if gp_n:
        options.append(
            {
                "item": "GOD_POTION_2",
                "bits": 1500,
                "exit": f"AH BIN med (n={gp_n})",
                "net_value": gp_net,
                "coins_per_bit": gp_net / 1500.0,
            }
        )

    kf_bids = desk.books.get("KISMET_FEATHER", [[], []])[0]
    if kf_bids:
        kf_net = kf_bids[0][0] * desk.tax
        options.append(
            {
                "item": "KISMET_FEATHER",
                "bits": 1350,
                "exit": "BZ instant sell",
                "net_value": kf_net,
                "coins_per_bit": kf_net / 1350.0,
            }
        )

    hc_bids = desk.books.get("HYPER_CATALYST", [[], []])[0]
    hc_asks = desk.books.get("HYPER_CATALYST", [[], []])[1]
    cat_bids = desk.books.get("CATALYST", [[], []])[0]
    cat_asks = desk.books.get("CATALYST", [[], []])[1]
    if hc_bids and cat_asks:
        spread_inst = 8.0 * (hc_bids[0][0] * desk.tax - cat_asks[0][0])
        options.append(
            {
                "item": "HYPER_CATALYST_UPGRADE (instant)",
                "bits": 300,
                "exit": "8× Catalyst→Hyper (BZ inst)",
                "net_value": spread_inst,
                "coins_per_bit": spread_inst / 300.0,
            }
        )
    if hc_asks and cat_bids:
        spread_ord = 8.0 * (hc_asks[0][0] * desk.tax - cat_bids[0][0])
        options.append(
            {
                "item": "HYPER_CATALYST_UPGRADE (order)",
                "bits": 300,
                "exit": "8× Catalyst→Hyper (BZ order)",
                "net_value": spread_ord,
                "coins_per_bit": spread_ord / 300.0,
            }
        )

    kat_net, kat_n = ah_med_net("KAT_FLOWER")
    if kat_n:
        options.append(
            {
                "item": "KAT_FLOWER",
                "bits": 500,
                "exit": f"AH BIN med (n={kat_n})",
                "net_value": kat_net,
                "coins_per_bit": kat_net / 500.0,
            }
        )

    abi_net, abi_n = ah_med_net("ABICASE")
    if abi_n:
        options.append(
            {
                "item": "ABICASE (verify model!)",
                "bits": 15000,
                "exit": f"AH BIN med (n={abi_n}, thin)",
                "net_value": abi_net,
                "coins_per_bit": abi_net / 15000.0,
            }
        )

    options.sort(key=lambda r: r["coins_per_bit"], reverse=True)
    return {
        "cookie_bid": cookie_bid,
        "cookie_ask": cookie_ask,
        "breakeven_fame1_4800": (cookie_ask / 4800.0) if cookie_ask else 0.0,
        "breakeven_paragon_11520": (cookie_ask / 11520.0) if cookie_ask else 0.0,
        "options": options,
        "note": "Offline cookies only grant 1 share (30 min) upon login; do not buy Cookies at low Fame expecting passive profit.",
    }
