"""One-off official Hypixel API Museum import for the user's own profile.

Run locally in the shared Apple folder. No key is saved, printed or sent anywhere
except Hypixel's official API in the API-Key header. Do not schedule polling.
"""
import argparse
import getpass
from api_guard import fetch
import json
from apple_auth import hypixel_key
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
HYPIXEL = "https://api.hypixel.net/v2/skyblock/"
MOJANG = "https://api.mojang.com/users/profiles/minecraft/"

def norm_uuid(s):
    return str(s).replace("-", "").lower()

def get_json(url, key=None):
    headers = {"User-Agent": "ProjectApple/1.0 (manual read-only profile lookup)", "Accept": "application/json"}
    if key and not url.startswith(HYPIXEL):
        raise ValueError("Invalid credential destination")
    if key:
        headers["API-Key"] = key
    try:
        with (fetch if url.startswith(HYPIXEL) else urlopen)(Request(url, headers=headers), timeout=25) as response:
            result = json.load(response)
    except HTTPError as exc:
        if exc.code in (400, 403):
            raise RuntimeError(f"HTTP {exc.code}: check your local API key and account API settings.") from None
        if exc.code == 429:
            raise RuntimeError("API rate limit reached. Stop and retry later.") from None
        raise RuntimeError(f"HTTP {exc.code}; lookup failed.") from None
    if not isinstance(result, dict) or result.get("success") is False:
        raise RuntimeError("API returned an unsuccessful or unexpected response.")
    return result

def find_member(members, uuid):
    if not isinstance(members, dict):
        return None
    matches = [v for k,v in members.items() if norm_uuid(k)==norm_uuid(uuid)]
    if len(matches)!=1 or not isinstance(matches[0],dict):
        return None
    return matches[0]

def select_profile(response, name, uuid):
    profiles = response.get("profiles")
    if not isinstance(profiles,list):
        raise RuntimeError("Profile API returned no profiles; check visibility.")
    matches = [p for p in profiles if p.get("cute_name","").casefold()==name.casefold()
               and find_member(p.get("members"),uuid) is not None]
    if len(matches)!=1:
        raise RuntimeError(f"Expected exactly one matching profile named {name}.")
    return matches[0]

def parse_museum(response, profile, uuid, name):
    member = find_member(response.get("members"),uuid)
    # The API docs also describe a legacy single-profile envelope. Accept only
    # for a verified single-member profile; never guess whose donations they are.
    if member is None and "members" not in response and len(profile.get("members",{}))==1:
        member = response.get("profile")
    if not isinstance(member,dict) or not isinstance(member.get("items"),dict):
        raise RuntimeError("No Museum member item map returned. Enable Museum API for this profile and retry.")
    items = member["items"]
    summary = {}
    for k,v in items.items():
        if not isinstance(v,dict):
            raise RuntimeError("Unexpected Museum entry format; preserve existing snapshot.")
        # Keep all factual donation keys, but do not copy NBT or inventory blobs.
        summary[k] = {f:v[f] for f in ("donated_time","borrowing","featured_slot","donated","borrowed") if f in v}
    pm = find_member(profile["members"],uuid)
    collection=pm.get("collection") if isinstance(pm,dict) else None
    return {
        "source":"Official Hypixel v2 API",
        "captured_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "username":name,"uuid":norm_uuid(uuid),"profile":profile["cute_name"],
        "profile_id":profile["profile_id"],"donations":summary,
        "donation_keys":sorted(summary),"donation_key_count":len(summary),
        "special_item_count":len(member["special"]) if isinstance(member.get("special"),list) else None,
        "museum_value":member.get("value"),"appraisal":member.get("appraisal"),
        "gold_collection":collection.get("GOLD_INGOT") if isinstance(collection,dict) else None,
        "note":"Donation keys are not XP or unique armor piece counts. Resolve set IDs, upgrade parents and XP against current item metadata."
    }

def sync(username, profile_name, key, get=get_json):
    if not re.fullmatch(r"[A-Za-z0-9_]{1,16}", username):
        raise ValueError("Invalid Minecraft username.")
    user = get(MOJANG+quote(username))
    uuid=user.get("id","")
    if not re.fullmatch(r"[0-9a-fA-F]{32}",uuid):
        raise RuntimeError("Mojang did not resolve the username.")
    profiles=get(HYPIXEL+"profiles?"+urlencode({"uuid":uuid}),key)
    profile=select_profile(profiles,profile_name,uuid)
    museum=get(HYPIXEL+"museum?"+urlencode({"profile":profile["profile_id"]}),key)
    return parse_museum(museum,profile,uuid,user.get("name",username))
