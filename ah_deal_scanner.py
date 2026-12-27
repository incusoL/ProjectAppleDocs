#!/usr/bin/env python3
"""Reusable live AH BIN vs. Bazaar rebuild-cost scanner for Project Apple.

Strictly read-only (public Hypixel v2 Bazaar/Auctions + Mojang UUID lookup).
Usage:
    python3 ah_deal_scanner.py --item GEMSTONE_GAUNTLET --top 8
    python3 ah_deal_scanner.py --item GEMSTONE_GAUNTLET --max-price 65000000 --resolve-names
"""
from bz_shopping_calc import walk_ask
from collections import Counter
import argparse
from api_guard import fetch
from profile_sync import decode_items
import json
import time
import urllib.request
from datetime import datetime, timezone

UA = {"User-Agent": "ProjectApple/1.0"}


def get_json(url, timeout=25):
    req = urllib.request.Request(url, headers=UA)
    opener = fetch if url.startswith("https://api.hypixel.net/") else urllib.request.urlopen
    with opener(req, timeout=timeout) as r:
        return json.load(r)


def decode_extra_attrs(b64_bytes):
    nbt = {"i":decode_items(b64_bytes)}
    it = (nbt.get("i") or [None])[0]
    if not it or not isinstance(it, dict) or it.get("Count") != 1:
        return {}
    return (it.get("tag") or {}).get("ExtraAttributes") or {}


def uuid_to_name(u):
    u = u.replace("-", "")
    try:
        return get_json(f"https://sessionserver.mojang.com/session/minecraft/profile/{u}", timeout=15).get("name", u)
    except Exception:
        return u


class Unpriced(ValueError):
    pass


def bz_ask(products, key, qty=1):
    cost, _, _ = walk_ask(products.get(key) or {}, qty)
    if cost is None or cost <= 0:
        raise Unpriced(f"insufficient visible asks for {qty} x {key}")
    return cost


def clean_price(items):
    return min((x["price"] for x in items if not any((
        x["rc"], x["ench"], x["gems"], x["unlocked_slots"], x["mod"] != "none"
    ))), default=None)


def extract_gems(ea):
    gems = {}
    for gk, gv in (ea.get("gems") or {}).items():
        if gk.endswith("_slot") or gk == "unlocked_slots":
            continue
        if isinstance(gv, str):
            gems[gk] = gv
        elif isinstance(gv, dict) and "quality" in gv:
            gems[gk] = gv["quality"]
    return gems


def compute_rebuild_cost(item, base_bin, products):
    """Partial component screen. Does not price XP, slots or earned progress."""
    if base_bin is None:
        raise Unpriced("no clean base BIN")
    parts = {"base": base_bin}
    rc = item["rc"]
    mod = item["mod"]
    ench = item["ench"]

    if rc:
        parts["recomb"] = bz_ask(products, "RECOMBOBULATOR_3000")

    reforge_map = {
        "auspicious": ("ROCK_GEMSTONE", 600_000 if rc else 300_000),
        "fleet": ("DIAMONITE", 500_000 if rc else 250_000),
        "ambered": ("AMBER_MATERIAL", 450_000 if rc else 250_000),
        "lustrous": ("GLEAMING_CRYSTAL", 600_000 if rc else 300_000),
        "scraped": ("POCKET_ICEBERG", 200_000),
        "refined": (None, 1_010_000),
    }
    if mod != "none" and mod not in reforge_map:
        raise Unpriced("unsupported modifier " + mod)
    if mod in reforge_map:
        stone, apply_fee = reforge_map[mod]
        stone_cost = bz_ask(products, stone) if stone else 0.0
        parts[f"reforge_{mod}"] = stone_cost + apply_fee

    gems = Counter(f"{q}_{gk.split('_')[0]}_GEM" for gk, q in item["gems"].items())
    gem_total = sum(bz_ask(products, key, qty) for key, qty in gems.items())
    if gem_total:
        parts["gems"] = gem_total

    if ench.get("efficiency", 0) > 5:
        parts["silex"] = bz_ask(products, "SIL_EX", ench["efficiency"] - 5)
    if ench.get("ultimate_flowstate", 0) >= 1:
        lvl = ench["ultimate_flowstate"]
        parts[f"flowstate{lvl}"] = bz_ask(products, f"ENCHANTMENT_ULTIMATE_FLOWSTATE_{lvl}")
    if ench.get("fortune", 0) >= 4:
        parts["fortune4"] = bz_ask(products, "ENCHANTMENT_FORTUNE_4")
    if ench.get("compact", 0) >= 1:
        parts["compact"] = bz_ask(products, "ENCHANTMENT_COMPACT_1")
    if ench.get("lapidary", 0) >= 1:
        lvl = ench["lapidary"]
        parts[f"lapidary{lvl}"] = bz_ask(products, f"ENCHANTMENT_LAPIDARY_{lvl}")
    if ench.get("experience", 0) >= 4:
        parts["exp4"] = bz_ask(products, "ENCHANTMENT_EXPERIENCE_4")
    if ench.get("paleontologist", 0) >= 1:
        lvl = ench["paleontologist"]
        parts[f"paleo{lvl}"] = bz_ask(products, f"ENCHANTMENT_PALEONTOLOGIST_{lvl}")
    if ench.get("pristine", 0) >= 1:
        lvl = ench["pristine"]
        parts[f"pristine{lvl}"] = bz_ask(products, f"ENCHANTMENT_PRISTINE_{lvl}")

    return sum(parts.values()), parts


def scan_item(item_id, name_hint=None):
    bz = get_json("https://api.hypixel.net/v2/skyblock/bazaar")
    products = bz["products"]
    bz_ts = datetime.fromtimestamp(bz["lastUpdated"] / 1000, tz=timezone.utc).isoformat(timespec="seconds")

    now_ms = int(time.time() * 1000)
    p0 = get_json("https://api.hypixel.net/v2/skyblock/auctions?page=0")
    ah_ts = datetime.fromtimestamp(p0["lastUpdated"] / 1000, tz=timezone.utc).isoformat(timespec="seconds")
    hint = (name_hint or item_id.replace("_", " ")).lower()

    items = []
    for p in range(p0["totalPages"]):
        data = p0 if p == 0 else get_json(f"https://api.hypixel.net/v2/skyblock/auctions?page={p}")
        if data.get("lastUpdated") != p0["lastUpdated"] or data.get("page") != p:
            raise RuntimeError("Auction pages changed during scan. Discard mixed snapshot.")
        for a in data.get("auctions", []):
            if a.get("bids") or a.get("start", 0) > now_ms or not a.get("bin") or a.get("claimed") or a.get("end", 0) <= now_ms:
                continue
            if hint not in a.get("item_name", "").lower():
                continue
            ib = a.get("item_bytes")
            if not ib:
                continue
            try:
                ea = decode_extra_attrs(ib)
            except Exception:
                continue
            if ea.get("id") != item_id:
                continue
            items.append({
                "end": a["end"],
                "price": a["starting_bid"],
                "name": a["item_name"],
                "auc_id": a["uuid"],
                "seller_uuid": a["auctioneer"],
                "mod": ea.get("modifier") or "none",
                "rc": ea.get("rarity_upgrades", 0),
                "ench": ea.get("enchantments") or {},
                "gems": extract_gems(ea),
                "unlocked_slots": (ea.get("gems") or {}).get("unlocked_slots") or [],
                "compact_blocks": ea.get("compact_blocks"),
            })

    finished = int(time.time() * 1000)
    items = [x for x in items if x["end"] > finished]
    if not 0<=finished-p0["lastUpdated"]<=90000 or not 0<=finished-bz["lastUpdated"]<=180000:
        raise RuntimeError("Market data aged out during scan. Discarding comparison.")
    if not items:
        return {"ah_ts": ah_ts, "bz_ts": bz_ts, "base_bin": None, "results": []}

    base_bin = clean_price(items)
    results = []
    for x in items:
        try:
            rc_cost, parts = compute_rebuild_cost(x, base_bin, products)
        except Unpriced as exc:
            results.append(dict(x, savings=None, rebuild_cost=None, parts={}, reason=str(exc)))
            continue
        results.append({
            "savings": rc_cost - x["price"],
            "rebuild_cost": rc_cost,
            "parts": parts,
            **x,
        })
    results.sort(key=lambda r: (r["savings"] is None, -(r["savings"] or 0), r["price"]))
    return {"ah_ts": ah_ts, "bz_ts": bz_ts, "base_bin": base_bin, "results": results}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--item", default="GEMSTONE_GAUNTLET")
    ap.add_argument("--name-hint", default=None)
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--max-price", type=float, default=None)
    ap.add_argument("--auc-id", default=None)
    ap.add_argument("--resolve-names", action="store_true")
    args = ap.parse_args()

    out = scan_item(args.item, args.name_hint)
    rows = out["results"]
    if args.auc_id:
        rows = [r for r in rows if r["auc_id"] == args.auc_id]
    if args.max_price is not None:
        rows = [r for r in rows if r["price"] <= args.max_price]

    print(f"AH={out['ah_ts']} | BZ={out['bz_ts']} | item={args.item} | clean_base_BIN={out['base_bin']} | matched={len(out['results'])}")
    print("Partial screen only. Apply fees assumed. XP, unlocks, earned levels and unmodeled enchants excluded.")
    for r in rows[: args.top]:
        if r["end"] <= time.time()*1000:
            continue
        if r["savings"] is None:
            print(f"  AH={r['price']:,} | comparison unavailable: {r['reason']} | {r['auc_id']}")
            continue
        seller = uuid_to_name(r["seller_uuid"]) if args.resolve_names else r["seller_uuid"][:8]
        parts_str = ", ".join(f"{k}={v/1e6:.2f}M" for k, v in r["parts"].items() if k != "base" and v >= 10_000)
        print(f"  AH={r['price']/1e6:.2f}M | BZ={r['rebuild_cost']/1e6:.2f}M | modeled_difference={r['savings']/1e6:+.2f}M | seller={seller} | /viewauction {r['auc_id']}")
        print(f"    mod={r['mod']} rc={r['rc']} compact_blocks={r['compact_blocks']} unlocked={r['unlocked_slots']}")
        print(f"    gems={r['gems']}")
        print(f"    ench={r['ench']}")
        print(f"    parts: {parts_str}")


if __name__ == "__main__":
    main()
