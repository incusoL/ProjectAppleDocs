"""Read-only batch comparisons. Prices are snapshot scenarios, not sustained fills."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from ah_deal_scanner import get_json
from wood_minions import WOODS

WOOD = dict(WOODS, Fig="FIG_LOG", Mangrove="MANGROVE_LOG", Helix="HELIX_LOG")
MINING = "COBBLESTONE HARD_STONE COAL IRON_INGOT GOLD_INGOT DIAMOND EMERALD MITHRIL_ORE TITANIUM_ORE".split()
# https://hypixelskyblock.minecraft.wiki/w/Bait
BAITS = {"FISH_BAIT":"+45 fishing speed", "SPIKED_BAIT":"+6 sea creature chance",
         "BLESSED_BAIT":"treasure quality", "WORM_BAIT":"worms only, Crystal Hollows",
         "SHARK_BAIT":"sharks, Fishing Festival", "FROZEN_BAIT":"Jerry's Workshop",
         "WHALE_BAIT":"Elusive tracking", "GLOWY_CHUM_BAIT":"chum and sea creatures"}


def walk(products, key, qty, buy=False, tax=.0125):
    if qty == 0:
        return 0
    if qty < 0:
        raise ValueError("Negative quantity")
    side = "buy_summary" if buy else "sell_summary"
    levels = products.get(key, {}).get(side, [])
    value = 0
    for level in sorted(levels, key=lambda x:x["pricePerUnit"], reverse=not buy):
        n = min(qty, level["amount"])
        value += n * level["pricePerUnit"]
        qty -= n
        if not qty:
            return value if buy else value * (1-tax)
    return None


def exits(p, name, n, tax):
    raw = WOOD[name]
    enc = "ENCHANTED_" + name.upper().replace(" ", "_") + "_LOG"
    count, tail = divmod(n, 160)
    full = walk(p, raw, n, tax=tax)
    a = walk(p, enc, count, tax=tax)
    b = walk(p, raw, tail, tax=tax)
    return full, None if None in (a,b) else a+b


def threshold(p, key, goal, tax):
    # Raw only. Compact lots can fall in value at a 160-log boundary.
    qty = 0
    for level in sorted(p.get(key,{}).get("sell_summary",[]),
                        key=lambda x:-x["pricePerUnit"]):
        price = level["pricePerUnit"]*(1-tax)
        if price <= 0:
            break
        if price*level["amount"] > goal:
            return qty + int(goal/price)+1
        goal -= price*level["amount"]
        qty += level["amount"]


def fmt(v):
    return "unfilled" if v is None else f"{v:,.0f}"


def woods(p, n, tax, npc):
    rows = []
    for name,key in WOOD.items():
        enc = "ENCHANTED_" + name.upper().replace(" ", "_") + "_LOG"
        raw,compact = exits(p,name,n,tax)
        count,tail = divmod(n,160)
        values = {"raw":raw, "compact":compact, "NPC":npc.get(key,0)*n,
                  "NPC compact":npc.get(enc,0)*count+npc.get(key,0)*tail}
        mode = max(values,key=lambda k:values[k] or 0)
        rows.append((values[mode] or 0,name,mode,raw,compact,key,enc))
    goal = next(v for v,name,*_ in rows if name=="Spruce")
    print("Equal volume",n,"| best net | exit | BZ raw | BZ compact incl tail | sufficient logs to beat Spruce")
    for best,name,mode,raw,compact,key,enc in sorted(rows,reverse=True):
        targets=[]
        for item,mult in [(key,1),(enc,160)]:
            need=threshold(p,item,goal,tax)
            if need:
                targets.append(need*mult)
            if npc.get(item):
                targets.append((int(goal/npc[item])+1)*mult)
        print(name,fmt(best),mode,fmt(raw),fmt(compact),fmt(min(targets,default=None)),sep=" | ")


def trial(p, row, tax):
    seconds = row["seconds"]
    if not isinstance(seconds,int) or seconds <= 0:
        raise ValueError("Use positive whole seconds")
    net = 0
    for key,buy in (("drops",False),("used",True)):
        for item,n in row.get(key,{}).items():
            if not isinstance(n,int) or n < 0:
                raise ValueError("Use nonnegative whole units")
            v = walk(p,item,n,buy,tax)
            if v is None:
                return None
            net += -v if buy else v
    return net*60/seconds


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["woods","mining","bait","trials"])
    ap.add_argument("files",nargs="*",type=Path)
    ap.add_argument("--qty",type=int)
    ap.add_argument("--tax",type=float,default=1.25)

    ap.add_argument("--target",help="collection ID to rank trials by units/min")
    a=ap.parse_args()
    if not 0<=a.tax<100 or (a.qty is not None and a.qty<1):
        ap.error("Check tax percent and quantity")
    if len(a.files)!={"trials":1}.get(a.mode,0):
        ap.error("trials needs a JSON array file")
    data=[json.loads(f.read_text()) for f in a.files]
    market=get_json("https://api.hypixel.net/v2/skyblock/bazaar")
    p=market["products"]
    tax=a.tax/100
    print(datetime.fromtimestamp(market["lastUpdated"]/1000,timezone.utc),"sale tax assumption",a.tax,"%")
    if a.mode in ("woods","mining"):
        npc={i["id"]:i["npc_sell_price"] for i in get_json("https://api.hypixel.net/v2/resources/skyblock/items")["items"] if i.get("npc_sell_price")}
    if a.mode=="woods":
        woods(p,a.qty or 8708,tax,npc)
    elif a.mode=="bait":
        print("Replacement cost per",a.qty or 100,"consumed")
        for k,note in BAITS.items():
            print(k,fmt(walk(p,k,a.qty or 100,True)),note)
    elif a.mode=="mining":
        print("Net per",a.qty or 1000,"sale units, not per block or hour")
        for k in MINING+sorted(x for x in p if x.startswith("ROUGH_") and x.endswith("_GEM")):
            print(k,"BZ",fmt(walk(p,k,a.qty or 1000,tax=tax)),"NPC",fmt(npc[k]*(a.qty or 1000)) if k in npc else "unknown")
    else:
        results=[]
        for row in data[0]:
            rate=trial(p,row,tax)
            target=row.get("collections",{}).get(a.target)
            progress=None if target is None else target*60/row["seconds"]
            score=progress if a.target else rate
            results.append((score if score is not None else float("-inf"),row["name"],rate,progress))
        for _,name,rate,progress in sorted(results,key=lambda r:r[0],reverse=True):
            print(name,fmt(rate),"net/min", "" if progress is None else f"{progress:.2f} {a.target}/min")


if __name__=="__main__":
    main()
