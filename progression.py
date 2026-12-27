"""Turn one approved Apple extract into a small, dated, offline desk brief."""
import argparse
import json
import math
import re
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from apple import Desk, ROOT, stamp, journal
from profile_sync import PROFILE

BAG='inventory/bag_contents/talisman_bag'
CATA=[50,125,235,395,625,955,1425,2095,3045,4385,6275,8940,12700,17960,25340]
# NEU 4ac32841 constants/leveling.json, cumulative through Catacombs 15.
FAMILIES=[
    ('PERSONAL_COMPACTOR_COMBAT_4000','Personal Combat Compactor 4000',3,
     'SPIDER_EYE',1000,{'ENCHANTED_SPIDER_EYE':6},[]),
    ('POWER_TALISMAN','Talisman of Power',3,'GEMSTONE_COLLECTION',2500,
     {'FLAWED_RUBY_GEM':45},['POWER_RING','POWER_ARTIFACT','POWER_RELIC']),
    ('PERSONAL_DELETOR_4000','Personal Deletor 4000',5,'IRON_INGOT',250,
     {'ENCHANTED_COBBLESTONE':7,'ENCHANTED_IRON':1,'LAVA_BUCKET':1},
     ['PERSONAL_DELETOR_'+str(x) for x in (5000,6000,7000)]),
    ('AUTOSTEP_TALISMAN','Autostep Talisman',3,'COPPER_INGOT',1000,
     {'ENCHANTED_COPPER_INGOT':4},[]),
    ('SCARF_STUDIES',"Scarf's Studies",8,None,None,{},['SCARF_THESIS','SCARF_GRIMOIRE']),
    ('BAIT_ARTIFACT','Bait Artifact',12,None,None,{},['BAIT_RING','BAIT_TALISMAN']),
]


def counts(d):
    """Liquid inventory only. No Museum references, loadouts or icons."""
    result=Counter(d.get('sacks') or {})
    for row in d['items']:
        loc=row['location']
        if loc in ('inventory/inv_contents','inventory/ender_chest_contents','inventory/personal_vault_contents') or loc.startswith('inventory/backpack_contents/'):
            if type(row.get('count')) is int and row['count']>0:
                result[row['id']]+=row['count']
    return result


def quote(desk,basket):
    cost=desk.price(basket,1)
    return round(cost,2) if math.isfinite(cost) else None


def confirmed_owned(entries):
    """Last explicit observation wins. Missing API rows cannot revoke it."""
    seen=set()
    for entry in entries:
        for key,value in entry.get('ownership',{}).items():
            if value is True:
                seen.add(key)
            elif value is False:
                seen.discard(key)
    return seen


def accessories(d,desk,entries=None):
    ids={i['id'] for i in d['items']}
    ids.update(confirmed_owned(journal() if entries is None else entries))
    stock=counts(d)
    rows=[]
    for key,name,mp,gate,minimum,recipe,related in FAMILIES:
        if ids.intersection([key,*related]):
            continue
        level=(d.get('collections') or {}).get(gate)
        met=gate and level is not None and level>=minimum
        missing=Counter(recipe)-stock
        cost=quote(desk,missing) if met else None
        inputs=', '.join(f"{q} {k.replace('_',' ').title()}" for k,q in recipe.items())
        detail='Recipe inputs held' if not missing else 'Short '+', '.join(
            f"{q} {k.replace('_',' ').title()}" for k,q in missing.items())
        if met and not missing and recipe:
            proceeds=sum(desk.exit_value(k,n)[0] for k,n in recipe.items())
            if math.isfinite(proceeds):
                detail+=f" • Selling the inputs would return about {proceeds:,.0f} coins."
        if key=='PERSONAL_DELETOR_4000':
            detail+=' • Use an ordinary Lava Bucket. Keep the deletion list empty.'
        if not gate:
            inputs='Check the exact clean variant and confirm no higher tier in storage.'
            detail='Reprice active BINs before spending.'
        if gate and not met:
            detail=f"Unlock unconfirmed • {gate.replace('_',' ').title()} {level if level is not None else 'unknown'} / {minimum:,}"
        rows.append(dict(id=key,name=name,mp=mp,effort='Verify ownership' if met else 'Research',
                         cost=cost,cost_per_mp=None if cost is None else cost/mp,
                         source='Additional cash only' if cost is not None else 'Price unavailable',
                         prereq=inputs, acquisition=detail))
    return sorted(rows,key=lambda r:(r['cost'] is None,r['cost_per_mp'] or 0))


def exit_split(bids,qty,npc,net_factor):
    """Compare marginal net bids to an eligible NPC floor, even with partial visible depth."""
    if qty<=0 or not 0<net_factor<=1:
        raise ValueError('Bad quantity or tax')
    left=qty
    bz=0
    for price,size,_ in bids:
        if npc is not None and price*net_factor<=npc:
            break
        take=min(size,left)
        bz+=take*price*net_factor
        left-=take
        if not left:
            break
    return dict(qty=qty,bazaar=qty-left,npc=left if npc is not None else 0,
                unpriced=left if npc is None else 0,
                proceeds=round(bz+(npc or 0)*left,2),
                all_npc=qty*npc if npc is not None else None)


def gems(d,desk):
    rows=[]
    for key,n in sorted(counts(d).items()):
        if n<=0 or not re.fullmatch(r'(ROUGH|FLAWED|FINE|FLAWLESS|PERFECT)_[A-Z]+_GEM',key):
            continue
        bids=desk.books.get(key,[[],[]])[0]
        rows.append(dict(item=key.replace('_',' ').title(),**exit_split(bids,n,desk.npc.get(key),desk.tax)))
    return rows


def armor_gates(items,level,floor):
    """Lore can raise a requirement above the base item, even within one outfit."""
    result=[]
    for row in items:
        identity=row['id']
        if not row['location'].startswith('loadout/armor/'):
            continue
        lines=[re.sub('§.', '',x) for x in row.get('lore') or []]
        levels=[int(n) for x in lines for n in re.findall(r"Requires Catacombs Skill (\d+)",x)]
        required=max(levels+[9 if identity.startswith('ZOMBIE_SOLDIER_') else 0])
        clear=5 if identity.startswith('STARRED_SHADOW_ASSASSIN_') else 2 if identity=='GOLD_SCARF_HEAD' else 0
        if not (required or clear):
            continue
        if required and (level is None or level<required) or clear and (floor is None or floor<clear):
            result.append(dict(item=identity.replace('STARRED_','').replace('_',' ').title(),
                               gate='F'+str(clear)+' clear' if clear else 'Catacombs '+str(required),
                               loadout=row['location'].split('/')[2]))
    return result


def summary(d,desk):
    if d.get('profile_id')!=PROFILE or d.get('profile')!='Apple':
        raise ValueError('Unexpected profile')
    if not d.get('collections') or d.get('sacks') is None or not d.get('mining_tree'):
        raise ValueError('Run the expanded bank_sync before generating the desk brief')
    if any(v['status']!='decoded' for v in d['coverage'].values()) or not all(
        loc in d['coverage'] for loc in (BAG,'inventory/inv_contents','inventory/ender_chest_contents')):
        raise ValueError('Incomplete profile coverage')
    c=d['dungeons']['catacombs']
    xp=c.get('experience')
    lvl=sum(xp>=n for n in CATA) if xp is not None else None
    fish=d['collections'].get('RAW_FISH:2')
    bag=sum(i['location']==BAG for i in d['items'])
    sacks=[i['id'].replace('_',' ').title() for i in d['items'] if i['id'].endswith('_SACK')
           and i['location']=='inventory/inv_contents']
    return dict(captured=d['captured_utc'], market=stamp(desk.ts), tax_pct=round(100*(1-desk.tax),3),
        bank=d.get('bank_tasks',[]),gold=d.get('collection_gold'),balance=d['bank'].get('balance'),
        fish=fish,fish_left=max(0,100-fish) if fish is not None else None,
        sacks=sacks,accessory_rows=bag,slots=d['coverage'][BAG]['slots'],
        peak_mp=d['accessories'].get('highest_magical_power'),power=d['accessories'].get('selected_power'),
        gear_locks=armor_gates(d['items'],lvl,c.get('highest_tier_completed')),
        dungeon_xp=xp,cata=lvl,highest_floor=c.get('highest_tier_completed'),
        next_xp=math.ceil(CATA[lvl]-xp) if lvl is not None and lvl<len(CATA) else None,
        crafts=len(set(d['crafted_generators'])) if d.get('crafted_generators') is not None else None,
        gems=gems(d,desk),accessories=accessories(d,desk))


def load_brief():
    path=ROOT/'profile_brief.json'
    return json.loads(path.read_text()) if path.exists() else {}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inventory',type=Path)
    parser.add_argument('--tax',type=float,default=1.25)
    args=parser.parse_args()
    if not 0<=args.tax<100:
        parser.error('Invalid tax')
    with closing(sqlite3.connect((ROOT/'economy.db').as_uri()+'?mode=ro',uri=True)) as db:
        desk=Desk(db,db.execute('select max(ts) from quote').fetchone()[0],set(),args.tax)
        brief=summary(json.loads(args.inventory.read_text()),desk)
    print(json.dumps(brief,indent=2,allow_nan=False))
    (ROOT/'profile_brief.json').write_text(json.dumps(brief,indent=2,allow_nan=False)+'\n')
