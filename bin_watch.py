"""Single coherent BIN scan for clean, single-unit accessories. No player polling."""
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from collections import defaultdict
from ah_deal_scanner import get_json
from profile_sync import decode_items
from bank_sync import HOME

URL="https://api.hypixel.net/v2/skyblock/auctions?page="
TARGETS = {
    "SCARF_STUDIES":"Scarf's Studies", "SCARF_THESIS":"Scarf's Thesis",
    "SCARF_GRIMOIRE":"Scarf's Grimoire", "PERSONAL_DELETOR_4000":"Personal Deletor 4000",
    "PERSONAL_COMPACTOR_COMBAT_4000":"Personal Combat Compactor 4000",
    "AUTOSTEP_TALISMAN":"Autostep Talisman", "CATACOMBS_EXPERT_RING":"Catacombs Expert Ring",
    "BAT_TALISMAN":"Bat Talisman", "BAIT_ARTIFACT":"Bait Artifact",
    "FIRE_TALISMAN":"Fire Talisman", "CROPIE_TALISMAN":"Cropie Talisman",
    "DEVOUR_RING":"Devour Ring", "POTATO_TALISMAN":"Potato Talisman",
    "SEA_CREATURE_ARTIFACT":"Sea Creature Artifact", "HUNTER_TALISMAN":"Ethologist Talisman",
    "SPIDER_ARTIFACT":"Spider Artifact", "ZOMBIE_ARTIFACT":"Zombie Artifact",
    "WOLF_ARTIFACT":"Wolf Artifact", "HEALING_RING":"Healing Ring",
    "TITANIUM_RING":"Titanium Ring", "MINERAL_TALISMAN":"Mineral Talisman",
    "POWER_TALISMAN":"Talisman of Power", "FROZEN_CHICKEN":"Frozen Chicken",
    "CANDY_RELIC":"Candy Relic", "JERRY_TALISMAN_GREEN":"Green Jerry Talisman"
}


def candidate(a, now, targets):
    if (not a.get('bin') or a.get('claimed') or a.get('bids') or a.get('highest_bid_amount')
        or not a['start']<=now<a['end'] or a['starting_bid']<=0):
        return
    if a['item_name'].casefold() not in targets:
        return
    items=decode_items(a['item_bytes'])
    if len(items)!=1 or items[0].get('Count')!=1:
        return
    ea=items[0]['tag']['ExtraAttributes']
    item=ea['id']
    if item!=targets[a['item_name'].casefold()] or any(ea.get(k) for k in
        ('rarity_upgrades','modifier','enchantments','gems','skin','art_of_peace_count','upgrade_level','talisman_enrichment')):
        return
    return item,dict(price=a['starting_bid'],end=a['end'],auction=a['uuid'])


def scan(get=get_json,clock=time.time,targets=TARGETS):
    names={name.casefold():k for k,name in targets.items()}
    first=get(URL+'0')
    ts=first['lastUpdated']
    if not 0<=clock()*1000-ts<=90000 or not 1<=first['totalPages']<=100:
        raise ValueError('Stale or unexpected auction catalogue')
    seen=set()
    lots=defaultdict(list)
    for index in range(first['totalPages']):
        page=first if not index else get(URL+str(index))
        if (not page['success'] or page['page']!=index or
            any(page[k]!=first[k] for k in ('lastUpdated','totalPages','totalAuctions'))):
            raise ValueError('Auction rollover, no quote published')
        for a in page['auctions']:
            seen.add(a['uuid'])
            match=candidate(a,ts,names)
            if match:
                lots[match[0]].append(match[1])
    now=int(clock()*1000)
    if len(seen)!=first['totalAuctions'] or now-ts>90000:
        raise ValueError('Incomplete or stale auction catalogue')
    return dict(ts=ts,checked=now,pages=first['totalPages'],count=len(seen),
                matches={k:sorted([x for x in v if x['end']>now],key=lambda x:x['price'])
                         for k,v in lots.items()})


if __name__=='__main__':
    result=scan()
    path=HOME/('bins-'+str(result['ts'])+'.json')
    path.write_text(json.dumps(result))
    print(datetime.fromtimestamp(result['ts']/1000,timezone.utc), result['pages'],result['count'])
    for k,v in result['matches'].items():
        print(k,len(v),[a['price'] for a in v[:3]])
