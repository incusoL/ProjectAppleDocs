"""Manual Apple sync. Replace the current local extract, never persist credentials."""
import getpass
import json
import os
from apple_auth import hypixel_key
import sys
from datetime import datetime, timezone
from pathlib import Path
import profile_sync as inv
import museum_sync as mus

HOME = Path.home() / ".projectapple-public"

def subset(obj, *fields):
    return {k:obj[k] for k in fields if isinstance(obj,dict) and k in obj}

def extract(profile, museum):
    if profile.get("profile_id") != inv.PROFILE:
        raise RuntimeError("Wrong profile ID")
    m = mus.find_member(profile["members"], inv.UUID)
    data = inv.snapshot(profile, museum)
    if data["coverage"].get("inventory/inv_contents",{}).get("status")!="decoded":
        raise RuntimeError("No player inventory decoded")
    data["bank"] = subset(profile.get("banking"),"balance","bank_upgrade","upgrade")
    data["profile_upgrades"] = subset(profile,"bank_upgrade","banking_upgrade")
    data["purse"] = subset(m.get("currencies"),"coin_purse")
    data["mining_xp"] = subset(m.get("player_data",{}).get("experience"),"SKILL_MINING")
    data["mining_core"] = m.get("mining_core")
    data["pets"] = [subset(p,"type","tier","exp","active","heldItem") for p in m.get("pets_data",{}).get("pets",[])]
    data["gold_stocks"] = {k:v for k,v in m.get("inventory",{}).get("sacks_counts",{}).items() if k in ("GOLD_INGOT","ENCHANTED_GOLD","ENCHANTED_GOLD_BLOCK")}
    data["collections"]=m.get("collection")
    data["sacks"]=m.get("inventory",{}).get("sacks_counts")
    data["skills"]=m.get("player_data",{}).get("experience")
    data["mining_tree"]=m.get("skill_tree",{}).get("nodes",{}).get("mining")
    data["skill_tree_xp"]=m.get("skill_tree",{}).get("experience")
    data["accessories"]=subset(m.get("accessory_bag_storage"),"highest_magical_power","selected_power","unlocked_powers","tuning")
    data["slayer"]={k:v.get("xp") for k,v in m.get("slayer",{}).get("slayer_bosses",{}).items()}
    data["crafted_generators"]=m.get("player_data",{}).get("crafted_generators")
    data["minion_slot_tiers"]=[x.get("tier") for x in profile.get("community_upgrades",{}).get("upgrade_states",[]) if x.get("upgrade")=="minion_slots"]
    isle=m.get("nether_island_player_data") or {}
    data["crimson_isle"]=subset(isle,"kuudra_completed_tiers","selected_faction")
    kills=(m.get("bestiary") or {}).get("kills")
    data["combat_trial_kills"]={k:v for k,v in (kills or {}).items()
        if k.startswith(("automaton_","sludge_","ice_walker_","zealot_"))}
    data["bank_tasks"]=[k for k in m.get("leveling",{}).get("completed_tasks",[]) if k.startswith("BANK_UPGRADE_")]
    u=m.get("dungeons",{})
    data["dungeons"]=subset(u,"secrets","selected_dungeon_class","player_classes")
    c=u.get("dungeon_types",{}).get("catacombs",{})
    data["dungeons"]["catacombs"]=subset(c,"experience","highest_tier_completed","tier_completions","times_played","best_score")
    return data

def run(key):
    profile = mus.select_profile(mus.get_json(mus.HYPIXEL+"profiles?uuid="+inv.UUID,key),"Apple",inv.UUID)
    if profile["profile_id"] != inv.PROFILE:
        raise RuntimeError("Unexpected profile ID")
    museum = mus.get_json(mus.HYPIXEL+"museum?profile="+inv.PROFILE,key)
    data = extract(profile,museum)
    summary = mus.parse_museum(museum,profile,inv.UUID,inv.player.USERNAME)
    folder = HOME / "current"
    folder.mkdir(parents=True,exist_ok=True,mode=0o700)
    path = folder / "current.json"
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps([data, summary], allow_nan=False))
    temp.replace(path)
    if Path(__file__).with_name("museum_catalog.json").exists():
        try:
            from museum_live import publish
            publish(data, summary)
        except (ImportError, OSError, ValueError, KeyError) as exc:
            print("Museum dashboard update skipped", type(exc).__name__)
    print("Saved",len(data["items"]),"inventory rows. Gold collection",data["collection_gold"])
    print("Local extract in",path)

if __name__ == "__main__":
    os.umask(0o077)
    key = hypixel_key()
    if not key and sys.stdin.isatty():
        key = getpass.getpass("Project Apple • Hypixel API key for one read-only sync (hidden, not saved): ")
    if not key or not key.strip():
        sys.exit("No key supplied")
    try:
        run(key.strip())
    except (RuntimeError,OSError,ValueError,KeyError) as exc:
        sys.exit(str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__)
