from crafts import *
from ah_deal_scanner import uuid_to_name
from bz_shopping_calc import walk_ask
import time
def improve(rows):
    used={i[2] for r in rows for i in r[3]}
    changes={}
    for key,base,extra in [('LAPIS_PICKAXE','ROOKIE_PICKAXE',collections.Counter(GOLD_INGOT=64,STICK=1)),('ZOMBIE_SWORD','ZOMBIE_HEART',collections.Counter(ENCHANTED_ROTTEN_FLESH=256,STICK=1))]:
        row=next((r for r in rows if r[0]==names[key]),None)
        if not row or not row[3][0][2] or not gates.get(gate(key)):continue
        if stock['GOLD_INGOT']<96 or stock['STICK']<6:continue
        offers=sorted(a for a in json.load(open('ah'))[1] if a[0]==base and a[2] not in used and a[4]>time.time()*1000+120000)
        if not offers:continue
        _,cost,uid,player,end,name=offers[0]
        missing=extra-stock
        fee=sum(walk_ask(products[j],n)[0] for j,n in missing.items())
        old=row[3][0][1]
        if cost+fee>=old:continue
        used.add(uid)
        row[3][0]=[name+' → '+names[key],cost+fee,uid,uuid_to_name(player),end,len(offers),offers[1][1] if len(offers)>1 else 0]
        note=f'Base BIN {cost:,} coins. '
        if key=='ZOMBIE_SWORD':
            note+='Use this separate heart plus a crafted heart (256 Enchanted Rotten Flesh) and 1 stick. Reserve the first heart for donation.'
        else:note+='Add 64 Gold Ingots and 1 stick to this Ripper.'
        changes[key]=dict(extra=extra,note=note,fee=fee,base=base,uid=uid)
    return changes
