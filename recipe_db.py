#!/usr/bin/env python3
"""Local SQLite recipe cache with version history for Project Apple.

Kept separate from economy.db to avoid single-writer conflicts.
Records verified recipes as we access them, archives corrections in
recipe_history, and expands nested crafting chains into flat shopping lists.

Usage:
    python3 recipe_db.py seed
    python3 recipe_db.py get SMALL_MINING_SACK
    python3 recipe_db.py chain LARGE_MINING_SACK
    python3 recipe_db.py list
    python3 recipe_db.py set SMALL_MINING_SACK --name "Small Mining Sack" \\
        --version 0.28 --confidence verified_ingame --source "in-game Recipe Book" \\
        --ingredients '[{"id":"BEGINNER_MINING_SACK","qty":1},{"id":"ENCHANTED_COAL","qty":16},{"id":"ENCHANTED_LEATHER","qty":1}]'
"""
import argparse
import json
import pathlib
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone

DB_PATH = pathlib.Path(__file__).resolve().parent / "recipes.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS recipes (
    item_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    craft_type TEXT NOT NULL DEFAULT 'crafting',   -- crafting | forge | npc | drop
    skyblock_version TEXT NOT NULL DEFAULT '0.28',
    unlock_req TEXT DEFAULT '',
    npc_cost REAL,                                  -- if craft_type == 'npc'
    ingredients_json TEXT NOT NULL DEFAULT '[]',    -- [{"id": "...", "qty": N}]
    notes TEXT DEFAULT '',
    source TEXT NOT NULL,
    confidence TEXT NOT NULL DEFAULT 'verified_028', -- verified_ingame | verified_028 | stale
    updated_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS recipe_history (
    hist_id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT NOT NULL,
    previous_row_json TEXT NOT NULL,
    replaced_utc TEXT NOT NULL
);
"""

# Verified 0.28 seed recipes from this session (2026-12-24 UTC)
SEEDS = [
    dict(
        item_id="BEGINNER_MINING_SACK",
        display_name="Beginner Mining Sack",
        craft_type="npc",
        skyblock_version="0.28",
        unlock_req="",
        npc_cost=250.0,
        ingredients=[],
        notes="Sold by Mining Merchant in the Hub for 250 coins (added in 0.28).",
        source="https://hypixel.net/threads/hypixel-skyblock-0-28-mining-remastered-t5-wolf-slayer-revamps-to-fishing-outpost-pet-luck-clover-helmet.6179435/",
        confidence="verified_028",
    ),
    dict(
        item_id="SMALL_MINING_SACK",
        display_name="Small Mining Sack",
        craft_type="crafting",
        skyblock_version="0.28",
        unlock_req="Coal IV",
        npc_cost=None,
        ingredients=[
            {"id": "BEGINNER_MINING_SACK", "qty": 1},
            {"id": "ENCHANTED_COAL", "qty": 16},
            {"id": "ENCHANTED_LEATHER", "qty": 1},
        ],
        notes="0.28 added Beginner Mining Sack as base input; Fandom wiki was stale.",
        source="https://outcrocalculator.com/wiki/small-mining-sack",
        confidence="verified_028",
    ),
    dict(
        item_id="MEDIUM_MINING_SACK",
        display_name="Medium Mining Sack",
        craft_type="crafting",
        skyblock_version="0.28",
        unlock_req="Coal VI",
        npc_cost=None,
        ingredients=[
            {"id": "SMALL_MINING_SACK", "qty": 1},
            {"id": "ENCHANTED_COAL", "qty": 32},
        ],
        notes="Upgrades from Small Mining Sack.",
        source="https://hypixel.net/threads/hypixel-skyblock-0-28-mining-remastered-t5-wolf-slayer-revamps-to-fishing-outpost-pet-luck-clover-helmet.6179435/",
        confidence="verified_028",
    ),
    dict(
        item_id="LARGE_MINING_SACK",
        display_name="Large Mining Sack",
        craft_type="crafting",
        skyblock_version="0.28",
        unlock_req="Coal VIII",
        npc_cost=None,
        ingredients=[
            {"id": "MEDIUM_MINING_SACK", "qty": 1},
            {"id": "ENCHANTED_COAL", "qty": 64},
        ],
        notes="Raw-material sack required for Personal Mining Compactor to auto-compact.",
        source="https://hypixel.net/threads/hypixel-skyblock-0-28-mining-remastered-t5-wolf-slayer-revamps-to-fishing-outpost-pet-luck-clover-helmet.6179435/",
        confidence="verified_028",
    ),
    dict(
        item_id="LARGE_ENCHANTED_MINING_SACK",
        display_name="Large Enchanted Mining Sack",
        craft_type="crafting",
        skyblock_version="0.28",
        unlock_req="Coal IX",
        npc_cost=None,
        ingredients=[
            {"id": "ENCHANTED_COAL", "qty": 112},
            {"id": "ENCHANTED_LEATHER", "qty": 12},
            {"id": "ENCHANTED_STRING", "qty": 16},
        ],
        notes="Stores compacted enchanted mining items (holds 20,160 each). Verified Dec 21 2026 crafty.gg & Dec 17 2026 outcrocalculator.",
        source="https://outcrocalculator.com/wiki/large-enchanted-mining-sack",
        confidence="verified_028",
    ),
    dict(
        item_id="MINERAL_HELMET",
        display_name="Mineral Helmet",
        craft_type="crafting",
        skyblock_version="0.28",
        unlock_req="",
        npc_cost=None,
        ingredients=[
            {"id": "HARDENED_DIAMOND_HELMET", "qty": 1},
            {"id": "REFINED_MINERAL", "qty": 5},
        ],
        notes="+100 Mining Spread on Ores & Blocks.",
        source="https://hypixel-skyblock.fandom.com/wiki/Mineral_Armor",
        confidence="verified_028",
    ),
    dict(
        item_id="MINERAL_CHESTPLATE",
        display_name="Mineral Chestplate",
        craft_type="crafting",
        skyblock_version="0.28",
        unlock_req="",
        npc_cost=None,
        ingredients=[
            {"id": "HARDENED_DIAMOND_CHESTPLATE", "qty": 1},
            {"id": "REFINED_MINERAL", "qty": 8},
        ],
        notes="+100 Mining Spread on Ores & Blocks.",
        source="https://hypixel-skyblock.fandom.com/wiki/Mineral_Armor",
        confidence="verified_028",
    ),
    dict(
        item_id="MINERAL_LEGGINGS",
        display_name="Mineral Leggings",
        craft_type="crafting",
        skyblock_version="0.28",
        unlock_req="",
        npc_cost=None,
        ingredients=[
            {"id": "HARDENED_DIAMOND_LEGGINGS", "qty": 1},
            {"id": "REFINED_MINERAL", "qty": 7},
        ],
        notes="+100 Mining Spread on Ores & Blocks.",
        source="https://hypixel-skyblock.fandom.com/wiki/Mineral_Armor",
        confidence="verified_028",
    ),
    dict(
        item_id="MINERAL_BOOTS",
        display_name="Mineral Boots",
        craft_type="crafting",
        skyblock_version="0.28",
        unlock_req="",
        npc_cost=None,
        ingredients=[
            {"id": "HARDENED_DIAMOND_BOOTS", "qty": 1},
            {"id": "REFINED_MINERAL", "qty": 4},
        ],
        notes="+100 Mining Spread on Ores & Blocks.",
        source="https://hypixel-skyblock.fandom.com/wiki/Mineral_Armor",
        confidence="verified_028",
    ),
]


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(db_path=DB_PATH):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def upsert_recipe(conn, rec):
    if any(not ing.get("id") or type(ing.get("qty")) is not int or ing["qty"]<=0
           for ing in rec.get("ingredients",[])):
        raise ValueError("Invalid recipe ingredient")
    now = utc_now()
    existing = conn.execute("SELECT * FROM recipes WHERE item_id = ?", (rec["item_id"],)).fetchone()
    if existing:
        conn.execute(
            "INSERT INTO recipe_history (item_id, previous_row_json, replaced_utc) VALUES (?, ?, ?)",
            (rec["item_id"], json.dumps(dict(existing)), now),
        )
    conn.execute(
        """
        INSERT INTO recipes (item_id, display_name, craft_type, skyblock_version, unlock_req,
                             npc_cost, ingredients_json, notes, source, confidence, updated_utc)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(item_id) DO UPDATE SET
            display_name=excluded.display_name,
            craft_type=excluded.craft_type,
            skyblock_version=excluded.skyblock_version,
            unlock_req=excluded.unlock_req,
            npc_cost=excluded.npc_cost,
            ingredients_json=excluded.ingredients_json,
            notes=excluded.notes,
            source=excluded.source,
            confidence=excluded.confidence,
            updated_utc=excluded.updated_utc
        """,
        (
            rec["item_id"],
            rec["display_name"],
            rec.get("craft_type", "crafting"),
            rec.get("skyblock_version", "0.28"),
            rec.get("unlock_req", ""),
            rec.get("npc_cost"),
            json.dumps(rec.get("ingredients", [])),
            rec.get("notes", ""),
            rec["source"],
            rec.get("confidence", "verified_028"),
            now,
        ),
    )
    conn.commit()


def expand_chain(conn, item_id, qty=1, seen=None):
    """Expand nested crafting recipes into flat leaf inputs (BZ/NPC/base)."""
    if type(qty) is not int or qty<1:
        raise ValueError("Quantity must be a positive integer")
    seen = seen or set()
    if item_id in seen:
        raise ValueError(f"Cycle detected at {item_id}")
    row = conn.execute("SELECT * FROM recipes WHERE item_id = ?", (item_id,)).fetchone()
    totals = defaultdict(int)
    npc_items = defaultdict(float)
    steps = []
    if not row or row["craft_type"] == "npc":
        if row and row["craft_type"] == "npc":
            npc_items[item_id] += (row["npc_cost"] or 0.0) * qty
        totals[item_id] += qty
        return totals, npc_items, steps

    ings = json.loads(row["ingredients_json"])
    if not ings:
        totals[item_id] += qty
        return totals, npc_items, steps

    seen = seen | {item_id}
    for ing in ings:
        sub_t, sub_npc, sub_steps = expand_chain(conn, ing["id"], ing["qty"] * qty, seen)
        for k, v in sub_t.items():
            totals[k] += v
        for k, v in sub_npc.items():
            npc_items[k] += v
        steps.extend(sub_steps)
    steps.append((item_id, qty, ings))
    return totals, npc_items, steps


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("seed", help="Seed verified 0.28 recipes into recipes.db")
    sub.add_parser("list", help="List cached recipes")

    p_get = sub.add_parser("get")
    p_get.add_argument("item_id")

    p_chain = sub.add_parser("chain")
    p_chain.add_argument("item_id")
    p_chain.add_argument("--qty", type=int, default=1)

    p_set = sub.add_parser("set")
    p_set.add_argument("item_id")
    p_set.add_argument("--name", required=True)
    p_set.add_argument("--craft-type", default="crafting")
    p_set.add_argument("--version", default="0.28")
    p_set.add_argument("--unlock", default="")
    p_set.add_argument("--npc-cost", type=float, default=None)
    p_set.add_argument("--ingredients", default="[]", help="JSON list of {id, qty}")
    p_set.add_argument("--notes", default="")
    p_set.add_argument("--source", required=True)
    p_set.add_argument("--confidence", default="unverified")

    args = ap.parse_args()
    if args.cmd in ("get","chain","list"):
        conn=sqlite3.connect(DB_PATH.as_uri()+"?mode=ro",uri=True)
        conn.row_factory=sqlite3.Row
    else:
        conn = connect()

    if args.cmd == "seed":
        for rec in SEEDS:
            if not conn.execute("SELECT 1 FROM recipes WHERE item_id=?",(rec["item_id"],)).fetchone():
                upsert_recipe(conn, rec)
        print(f"Checked {len(SEEDS)} recipes into {DB_PATH}")
    elif args.cmd == "list":
        rows = conn.execute("SELECT item_id, display_name, skyblock_version, confidence, updated_utc FROM recipes ORDER BY item_id").fetchall()
        for r in rows:
            print(f"  {r['item_id']:30s} v{r['skyblock_version']} [{r['confidence']}] {r['updated_utc']}")
    elif args.cmd == "get":
        r = conn.execute("SELECT * FROM recipes WHERE item_id = ?", (args.item_id.upper(),)).fetchone()
        if not r:
            raise SystemExit(f"Not in recipes.db: {args.item_id}")
        d = dict(r)
        d["ingredients"] = json.loads(d.pop("ingredients_json"))
        print(json.dumps(d, indent=2))
    elif args.cmd == "chain":
        totals, npc_items, steps = expand_chain(conn, args.item_id.upper(), args.qty)
        print(f"CHAIN for {args.qty}x {args.item_id.upper()}:")
        for sid, sq, sings in steps:
            print(f"  Craft {sq}x {sid} from " + ", ".join(f"{i['qty']}x {i['id']}" for i in sings))
        print("FLAT LEAF INPUTS:")
        for k, v in sorted(totals.items()):
            extra = f" (NPC: {npc_items[k]:,.0f} coins)" if k in npc_items else ""
            print(f"  {k}: {v}{extra}")
    elif args.cmd == "set":
        upsert_recipe(conn, {
            "item_id": args.item_id.upper(),
            "display_name": args.name,
            "craft_type": args.craft_type,
            "skyblock_version": args.version,
            "unlock_req": args.unlock,
            "npc_cost": args.npc_cost,
            "ingredients": json.loads(args.ingredients),
            "notes": args.notes,
            "source": args.source,
            "confidence": args.confidence,
        })
        print(f"Saved {args.item_id.upper()} (previous version archived if existed).")


if __name__ == "__main__":
    main()
