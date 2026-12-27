#!/usr/bin/env python3
"""Reusable live Bazaar shopping-list calculator for Project Apple.

Compares walked Instant-Buy cost vs. Buy Order cost, spread, order-book supply,
and 7-day fill velocity (sellMovingWeek = instant-sells filling buy orders).
Pass --profile to subtract items you already own in sacks, inventory, ender chest,
and backpacks with an approved local key.
Strictly read-only (public Hypixel v2 Bazaar + optional authenticated profile).

Usage:
    python3 bz_shopping_calc.py ENCHANTED_COAL:224 ENCHANTED_LEATHER:13
    python3 bz_shopping_calc.py --profile ENCHANTED_COAL:112 ENCHANTED_LEATHER:1
"""
import argparse
from profile_sync import decode_items
from api_guard import fetch
import json
from apple_auth import hypixel_key
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone

UA = {"User-Agent": "ProjectApple/1.0"}
import player_config as player
DEFAULT_UUID = player.UUID
DEFAULT_PROFILE_ID = player.PROFILE

# Verified raw -> enchanted crafting ratios for common comparisons
RAW_PAIRS = {
    "ENCHANTED_SPIDER_EYE": ("SPIDER_EYE", 160),
    "FLAWED_RUBY_GEM": ("ROUGH_RUBY_GEM", 80),
    "ENCHANTED_COAL": ("COAL", 160),
    "ENCHANTED_LEATHER": ("LEATHER", 160),
    "ENCHANTED_STRING": ("STRING", 160),
    "ENCHANTED_GOLD": ("GOLD_INGOT", 160),
    "ENCHANTED_GOLD_BLOCK": ("ENCHANTED_GOLD", 160),
    "ENCHANTED_IRON": ("IRON_INGOT", 160),
    "ENCHANTED_DIAMOND": ("DIAMOND", 160),
    "ENCHANTED_REDSTONE": ("REDSTONE", 160),
    "ENCHANTED_LAPIS_LAZULI": ("INK_SACK:4", 160),
    "ENCHANTED_EMERALD": ("EMERALD", 160),
    "ENCHANTED_COBBLESTONE": ("COBBLESTONE", 160),
    "ENCHANTED_OBSIDIAN": ("OBSIDIAN", 160),
    "ENCHANTED_MITHRIL": ("MITHRIL_ORE", 160),
    "ENCHANTED_TITANIUM": ("TITANIUM_ORE", 160),
    "ENCHANTED_SLIME_BALL": ("SLIME_BALL", 160),
    "ENCHANTED_SLIME_BLOCK": ("ENCHANTED_SLIME_BALL", 160),
}


def fetch_bazaar():
    req = urllib.request.Request("https://api.hypixel.net/v2/skyblock/bazaar", headers=UA)
    with fetch(req, timeout=25) as r:
        return json.load(r)


def walk_ask(product, qty):
    """Walk sell offers (buy_summary) to get exact instant-buy cost."""
    bs = product.get("buy_summary", [])
    total_avail = sum(l["amount"] for l in bs)
    top_ask = float(bs[0]["pricePerUnit"]) if bs else None
    if type(qty) is not int or qty<=0:
        raise ValueError("Quantity must be a positive integer")
    rem = qty
    cost = 0.0
    for lvl in bs:
        take = min(rem, lvl["amount"])
        cost += take * float(lvl["pricePerUnit"])
        rem -= take
        if rem <= 0:
            break
    return (cost if rem <= 0 else None), top_ask, total_avail


def quote_item(products, key, qty):
    p = products.get(key)
    if not p:
        return None
    inst_cost, top_ask, ask_avail = walk_ask(p, qty)
    ss = p.get("sell_summary", [])
    top_bid = float(ss[0]["pricePerUnit"]) if ss else None
    bid_avail = sum(l["amount"] for l in ss)
    order_unit = round(top_bid + 0.1, 1) if top_bid is not None else None
    if top_ask is not None and order_unit is not None and order_unit>=top_ask:
        order_unit=None
    order_cost = (order_unit * qty) if order_unit is not None else None
    qs = p.get("quick_status", {})
    # Verified Hypixel quick_status mapping:
    # sellMovingWeek = instant-sells (fills your buy order)
    # buyMovingWeek  = instant-buys (demand)
    inst_sells_hr = (qs.get("sellMovingWeek") or 0) / 168.0
    savings = (inst_cost - order_cost) if (inst_cost is not None and order_cost is not None) else None
    spread_pct = (100.0 * savings / inst_cost) if (savings is not None and inst_cost > 0) else None
    return {
        "key": key,
        "qty": qty,
        "inst_cost": inst_cost,
        "top_ask": top_ask,
        "ask_avail": ask_avail,
        "top_bid": top_bid,
        "order_unit": order_unit,
        "order_cost": order_cost,
        "bid_avail": bid_avail,
        "savings": savings,
        "spread_pct": spread_pct,
        "inst_sells_hr": inst_sells_hr,
    }


def verdict(q):
    if q["inst_cost"] is None:
        return "SHORT_BOOK"
    if q["spread_pct"] is None:
        return "NO_PASSIVE_PRICE"
    if q["spread_pct"] <= 5.0 and q["savings"] < 25_000:
        return "INSTANT_BUY (negligible)"
    if q["savings"] < 15_000:
        return "INSTANT_BUY (tiny coins)"
    return "BUY_ORDER (save spread)"


def _add_blob(owned, where, label, blob):
    if not blob:
        return
    for it in decode_items(blob):
        if not isinstance(it, dict):
            continue
        ea = ((it.get("tag") or {}).get("ExtraAttributes") or {})
        iid = ea.get("id")
        if iid:
            cnt = int(it.get("Count", 1))
            owned[iid] += cnt
            where[iid][label] += cnt


def fetch_owned_counts(uuid=DEFAULT_UUID, profile_id=DEFAULT_PROFILE_ID):
    key = hypixel_key()
    if not key:
        raise SystemExit("No Hypixel key available; cannot check live owned stock.")
    req = urllib.request.Request(
        f"https://api.hypixel.net/v2/skyblock/profiles?uuid={uuid}",
        headers={**UA, "API-Key": key},
    )
    with fetch(req, timeout=25) as r:
        data = json.load(r)
    prof = next(p for p in data["profiles"] if p["profile_id"] == profile_id)
    inv = prof["members"][uuid].get("inventory") or {}
    if not (inv.get("inv_contents") or {}).get("data") or "sacks_counts" not in inv:
        raise SystemExit("Inventory or sacks unavailable. Cannot compute net shopping quantities.")
    owned = defaultdict(int)
    where = defaultdict(lambda: defaultdict(int))
    for k, v in (inv.get("sacks_counts") or {}).items():
        if v and v > 0:
            owned[k] += int(v)
            where[k]["sacks"] += int(v)
    _add_blob(owned, where, "inv", (inv.get("inv_contents") or {}).get("data"))
    _add_blob(owned, where, "ec", (inv.get("ender_chest_contents") or {}).get("data"))
    for k, v in (inv.get("backpack_contents") or {}).items():
        _add_blob(owned, where, f"bp{k}", (v or {}).get("data"))
    return owned, where


def requests_by_id(specs):
    basket=defaultdict(int)
    for spec in specs:
        key, _, qty=spec.rpartition(":")
        if not key or not qty.isdecimal() or int(qty)<1:
            raise ValueError("Expected ITEM_ID:positive_quantity")
        basket[key.upper()]+=int(qty)
    return basket


def total(rows,key):
    return None if any(r[key] is None for r in rows) else sum(r[key] for r in rows)


def money(value):
    return "unavailable" if value is None else f"{value:,.1f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("items", nargs="+", help="ITEM_ID:QTY pairs")
    ap.add_argument("--raw", action="store_true", help="Also compare raw crafting input cost")
    ap.add_argument("--profile", action="store_true", help="Subtract items owned in sacks/inv/EC/backpacks")
    ap.add_argument("--json", action="store_true", help="Emit JSON instead of text table")
    args = ap.parse_args()

    try:
        basket=requests_by_id(args.items)
    except ValueError as exc:
        ap.error(str(exc))
    owned, where = fetch_owned_counts() if args.profile else ({}, {})
    bz = fetch_bazaar()
    products = bz["products"]
    ts = datetime.fromtimestamp(bz["lastUpdated"] / 1000, tz=timezone.utc).isoformat(timespec="seconds")

    rows = []
    for k,need in basket.items():
        have = owned.get(k, 0) if args.profile else 0
        have_locs = dict(where.get(k, {})) if args.profile else {}
        buy_qty = max(0, need - have)
        if buy_qty == 0:
            rows.append({
                "key": k,
                "need": need,
                "have": have,
                "have_locs": have_locs,
                "qty": 0,
                "inst_cost": 0.0,
                "order_cost": 0.0,
                "savings": 0.0,
                "spread_pct": 0.0,
                "verdict": "ALREADY_OWNED",
            })
            continue
        q = quote_item(products, k, buy_qty)
        if not q:
            raise SystemExit(f"Unknown Bazaar item: {k}")
        q["need"] = need
        q["have"] = have
        q["have_locs"] = have_locs
        q["verdict"] = verdict(q)
        if args.raw and k in RAW_PAIRS:
            rk, ratio = RAW_PAIRS[k]
            rq = quote_item(products, rk, buy_qty * ratio)
            if rq:
                q["raw"] = rq
        rows.append(q)

    if args.json:
        print(json.dumps({"bz_ts": ts, "profile_checked": args.profile, "items": rows}, indent=2))
        return

    print(f"BZ={ts} | profile_checked={args.profile}")
    for r in rows:
        print(f"{r['key']} shortfall {r['qty']:,} | {r['verdict']}")
        if r["qty"]:
            print(f"  Instant {money(r['inst_cost'])} across {r['ask_avail']:,} visible units")
            print(f"  Passive {money(r['order_cost'])} at {money(r['order_unit'])} each if filled")
    print("Basket instant",money(total(rows,'inst_cost')))
    print("Basket passive",money(total(rows,'order_cost')))
    if args.raw:
        print("Separate recipe comparison only. Raw counts excluded from shopping quantities.")
        for r in rows:
            if 'raw' in r:
                rw=r['raw']
                print(f"{rw['key']} x{rw['qty']:,} instant {money(rw['inst_cost'])}, passive {money(rw['order_cost'])}")


if __name__ == "__main__":
    main()
