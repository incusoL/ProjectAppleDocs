"""Decode current inventory and Museum items for the manual profile import."""

import argparse
import base64
import gzip
import io
import json
from apple_auth import hypixel_key
import struct
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

from museum_sync import HYPIXEL, ROOT, find_member, get_json, select_profile

import player_config as player
UUID = player.UUID
PROFILE = player.PROFILE

def decode_items(payload):
    with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode(payload))) as src:
        raw = src.read(8_388_609)
    if len(raw) > 8_388_608:
        raise ValueError("NBT exceeds size limit")
    f = io.BytesIO(raw)
    def read(n):
        a = f.read(n)
        if len(a) != n:
            raise ValueError("Truncated NBT")
        return a
    def num(fmt):
        return struct.unpack(">"+fmt, read(struct.calcsize(">"+fmt)))[0]
    def string():
        return read(num("H")).decode("utf8", "replace")
    def count():
        n = num("i")
        if not 0 <= n <= 1_048_576:
            raise ValueError("NBT length out of bounds")
        return n
    def tag(kind, depth=0):
        if depth > 48:
            raise ValueError("NBT nesting limit")
        if 1 <= kind <= 6:
            return num("bhiqfd"[kind-1])
        if kind == 8:
            return string()
        if kind == 10:
            result = {}
            while (child := num("B")):
                key = string()
                result[key] = tag(child, depth+1)
            return result
        if kind == 9:
            child = num("B")
            return [tag(child, depth+1) for _ in range(count())]
        if kind in (7,11,12):
            read(count()*{7:1,11:4,12:8}[kind])
            return None
        raise ValueError("Unsupported NBT tag")
    root = num("B")
    string()
    result = tag(root)
    if not isinstance(result, dict) or not isinstance(result.get("i"), list):
        raise ValueError("Unexpected inventory root")
    return result["i"]

def scan(section, path, rows, coverage):
    if isinstance(section, dict):
        if isinstance(section.get("data"), str):
            try:
                items = decode_items(section["data"])
                coverage[path] = {"status":"decoded", "slots":len(items)}
                for slot, item in enumerate(items):
                    if not isinstance(item, dict) or not item:
                        continue
                    tag = item.get("tag", {})
                    if not isinstance(tag, dict):
                        continue
                    extra = tag.get("ExtraAttributes", {})
                    display = tag.get("display", {})
                    if not isinstance(extra, dict) or not extra.get("id"):
                        continue
                    if not isinstance(display, dict):
                        display = {}
                    rows.append({
                        "location":path, "slot":item.get("Slot",slot),
                        "id":extra["id"], "count":item.get("Count"),
                        "name":display.get("Name"), "lore":display.get("Lore"),
                        "attributes":{k:extra[k] for k in
                            ("upgrade_level","dungeon_item_level","dungeon_item","item_tier","modifier","enchantments","gems","rarity_upgrades",
                             "drill_part_engine","drill_part_fuel_tank",
                             "drill_part_upgrade_module","drill_fuel") if k in extra}
                    })
            except (ValueError, TypeError, EOFError, OSError, struct.error) as exc:
                coverage[path] = {"status":"decode_failed", "reason":str(exc)}
            return
        for key, value in section.items():
            if isinstance(value, (dict,list)):
                scan(value, f"{path}/{key}", rows, coverage)
    elif isinstance(section, list):
        for i,value in enumerate(section):
            scan(value, f"{path}/{i}", rows, coverage)

def snapshot(profile, museum):
    member = find_member(profile.get("members"), UUID)
    if not member or profile.get("cute_name","").casefold() != "apple":
        raise RuntimeError("Unexpected profile or missing member")
    rows, coverage = [], {}
    inv = member.get("inventory")
    if isinstance(inv,dict):
        scan(inv,"inventory",rows,coverage)
    else:
        coverage["inventory"] = {"status":"not_returned"}
    for source in ("loadout","shared_inventory"):
        if source in member:
            scan(member[source],source,rows,coverage)
    mm = find_member(museum.get("members"), UUID)
    if mm is None and "members" not in museum and len(profile.get("members",{})) == 1:
        mm = museum.get("profile")
    if isinstance(mm,dict):
        scan(mm.get("items"), "museum/items", rows, coverage)
        scan(mm.get("special"), "museum/special", rows, coverage)
    else:
        coverage["museum"] = {"status":"not_returned"}
    mc = member.get("mining_core") or {}
    if not isinstance(mc,dict):
        mc = {}
    forge = member.get("forge") or {}
    return {
        "source":"Official Hypixel v2 API; manual user-authorized profile sync",
        "captured_utc":datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "username":player.USERNAME,"profile":"Apple","profile_id":PROFILE,
        "coverage":coverage,"items":rows,"collection_gold":(member.get("collection") or {}).get("GOLD_INGOT"),
        "mining_core":{k:mc[k] for k in ("experience","nodes","powder_mithril","powder_gemstone","powder_glacite","tokens") if k in mc},
        "forge_processes":forge.get("forge_processes") if isinstance(forge,dict) else None,
        "limitations":"Missing fields and parse failures are unknown, not proof of absence. Physical island chests, trades and historical ownership are not covered."
    }
