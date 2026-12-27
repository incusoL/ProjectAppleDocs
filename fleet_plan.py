"""M02 scenario for the Dec 24 island sheet. Supply a private inventory.json and guarded Bazaar response."""
import json,sys
from collections import Counter
from pathlib import Path
from datetime import datetime,timezone
from progression import counts
from bz_shopping_calc import walk_ask

def price(products,basket):
    result={}
    for k,q in basket.items():
        if not q:continue
        total,_,visible=walk_ask(products[k],q)
        result[k]=(q,visible,round(total,2) if total is not None else None)
    return result

def cash(rows):
    if any(v[2] is None for v in rows.values()):raise ValueError('Insufficient visible depth')
    return round(sum(r[2] for r in rows.values()),2)

def sell(products,k,n):
    # Long-run fractional units carried over to next sale.
    result=0
    for lvl in products[k]['sell_summary']:
        take=min(n,lvl['amount']);n-=take
        result+=take*lvl['pricePerUnit']
        if n<=0:return result*.9875
    return None

def harvest(seconds,speed,actions=2):
    return 86400*(1+speed)/seconds/actions

def slime(tier,speed,drop=2,diamond_bases=2):
    return harvest({9:16,11:12}[tier],speed)*(.7*(5*drop+10+1+.1*8*diamond_bases))

def plan(inv,bz,fish=3,upgrades=0,tier=11):
    if fish not in (2,3) or not 0<=upgrades<=8 or tier not in (9,11):raise ValueError('Unknown scenario')
    roster=json.loads(Path(__file__).with_name('fleet_snapshot.json').read_text())['rows']
    if Counter((r['host'].lower(),int(r['tier'])) for r in roster)!=Counter({('slime',9):8,('slime',11):1,('snow',11):7,('snow',6):1,('obsidian',11):1}):raise ValueError('Recheck roster')
    if len(set(inv['crafted_generators']))<300 or max(inv['minion_slot_tiers'])<5:raise ValueError('Recheck capacity')
    products=bz['products'];stock=counts(inv)
    # Retire 5 snow units, plus obsidian ONLY for the exact 3/3 split.
    moved=5+int(fish==3)
    chests=9-moved
    buckets=9+fish-moved
    logs=(18+6+8*chests+3)//4
    if stock['LOG']<logs or stock['ENCHANTED_GOLD']<chests*5:raise ValueError('Reprice wood/gold')
    gold=max(0,stock['ENCHANTED_GOLD_BLOCK']-70)
    hosts={'SLIME_BALL':max(0,1072*9-stock['SLIME_BALL']),
      'ENCHANTED_SLIME_BALL':max(0,9*(992 if tier==11 else 480)+512*upgrades-stock['ENCHANTED_SLIME_BALL']),
      'ENCHANTED_SLIME_BLOCK':max(0,(72 if tier==11 else 0)+8*upgrades-stock['ENCHANTED_SLIME_BLOCK'])}
    kit={'CORRUPT_SOIL':9,'DIAMOND_SPREADING':4,'ENCHANTED_GOLD_BLOCK':max(0,45-gold),
         'ENCHANTED_COAL_BLOCK':max(0,buckets*2-stock['ENCHANTED_COAL_BLOCK']),
         'ENCHANTED_IRON':max(0,buckets*3-stock['ENCHANTED_IRON'])}
    aquatic={'RAW_FISH:2':max(0,960*fish-stock['RAW_FISH:2']),'ENCHANTED_CLOWNFISH':max(0,8*fish-stock['ENCHANTED_CLOWNFISH'])}
    rods=max(0,fish-stock['FISHING_ROD'])*50
    orders=price(products,{**hosts,**kit,**aquatic})
    snowballs=harvest(6.5,.25)*4
    regular=2*snowballs*(600/640+.1*8)
    krampus=snowballs*(1+.1*8)*.5
    gifts=snowballs*.000045
    def fleet(drop,bases):
        return (1+upgrades)*slime(11,.35,drop,bases)+(8-upgrades)*slime(9,.35,drop,bases)+9*slime(tier,.25,drop,bases)
    pool=fleet(2,2)
    income={}
    for actions in [2,1]:
        units=fish*harvest(30,.25,actions)/160
        value=sell(products,'ENCHANTED_CLOWNFISH',units)
        income[actions]=dict(enchanted=units,net=value,daily=pool+regular+krampus+value if value is not None else None)
    return dict(asof=datetime.fromtimestamp(bz['lastUpdated']/1000,timezone.utc).isoformat(),
        orders=orders,hosts=cash(price(products,hosts)),hardware=cash(price(products,kit)),fish=cash(price(products,aquatic))+rods,
        rods=rods,total=cash(orders)+rods,slime=pool,slime_low=fleet(1.75,1.75),slime_high=fleet(2,4),
        snow=regular,krampus=krampus,gifts=gifts,gift_net_if_kept=sell(products,'RED_GIFT',gifts),
        fish_sales=income,hopper_only=pool+3*krampus+fish*harvest(30,.25)*20*.5)

if __name__=='__main__':
    inv,bz=(json.loads(Path(k).read_text()) for k in sys.argv[1:3])
    for args in [(3,0,11),(2,0,11),(3,8,11),(3,0,9)]:
        r=plan(inv,bz,*args)
        if args!=(3,0,11):r.pop('orders')
        print(args,json.dumps(r))
