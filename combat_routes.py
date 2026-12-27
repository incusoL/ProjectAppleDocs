"""Manual, read-only Crimson and non-AH comparisons. No player polling."""
import argparse, json, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from ah_deal_scanner import decode_extra_attrs, get_json, uuid_to_name
from gather_compare import walk
from progression import counts
from museum_live import snapshot

API='https://api.hypixel.net/v2/'
SLOTS=('HELMET','CHESTPLATE','LEGGINGS','BOOTS')
PARTS='SYNTHETIC_HEART CONTROL_SWITCH SUPERLITE_MOTOR ROBOTRON_REFLECTOR FTX_3070 ELECTRON_TRANSMITTER'.split()
MIX={'SLUDGE_JUICE':320,**{'FINE_'+k+'_GEM':4 for k in ('JADE','AMBER','AMETHYST','SAPPHIRE')}}

def utc(t):
    return datetime.fromtimestamp(t/1000,timezone.utc).isoformat(timespec='seconds')

def price(p,k,n,buy=False):
    v=walk(p,k,n,buy)
    if v is None:
        raise ValueError(f'No visible depth for {n} {k}')
    return v

def forge(p,stock,n):
    need={k:max(0,v*n-stock[k]) for k,v in MIX.items()}
    full=sum(price(p,k,v*n,True) for k,v in MIX.items())
    buy={k:price(p,k,v,True) for k,v in need.items()}
    lost=sum(price(p,k,v*n-need[k]) for k,v in MIX.items())
    sale=price(p,'GEMSTONE_MIXTURE',n)
    return need,buy,sale,sale-full,sale-sum(buy.values())-lost

def farms(p,d):
    print('Profile',d['captured_utc'],d.get('crimson_isle'))
    print('Forge state',len(d.get('forge_processes',{}).get('forge_1',{})),'jobs')
    need,buy,sale,margin,net=forge(p,counts(d),6)
    for k in need:
        print(k,need[k],round(buy[k],1),'visible asks',sum(x['amount'] for x in p[k]['buy_summary']))
    print('6 mixtures, spend / instant proceeds / full-input margin / owned-adjusted margin',
          *(round(x,1) for x in (sum(buy.values()),sale,margin,net)))
    tool=next((i for i in d['items'] if i['id']=='GEMSTONE_GAUNTLET' and not i['location'].startswith('museum')),None)
    if tool and 'AMETHYST_0' not in (tool['attributes'].get('gems') or {}):
        print('Empty amethyst. Held rough',counts(d)['ROUGH_AMETHYST_GEM'],'ask',price(p,'ROUGH_AMETHYST_GEM',1,True),p['ROUGH_AMETHYST_GEM']['buy_summary'][0]['amount'],'available at ask')
    print('6 output bid level',p['GEMSTONE_MIXTURE']['sell_summary'][0])
    print('Input break-even per mixture incl tax, full replacement',round((sale-margin)/6/.9875,1))
    print('16 jewels',price(p,'GLACITE_JEWEL',16),'3 eyes',price(p,'SUMMONING_EYE',3))
    for n in (1,10):
        print(n,'matched parts vs apparatus',sum(price(p,k,n) for k in PARTS),price(p,'PRECURSOR_APPARATUS',n))
    print('Sludge 1000',price(p,'SLUDGE_JUICE',1000))

def scan():
    def page(idx):
        data=get_json(API+'skyblock/auctions?page='+str(idx))
        if data['page']!=idx:raise ValueError('Page mismatch')
        rows=[]
        for a in data['auctions']:
            if not a.get('bin') or a['bids'] or a.get('claimed') or not a['start']<=time.time()*1000<a['end']:continue
            if 'crimson' not in a['item_name'].lower():continue
            ea=decode_extra_attrs(a['item_bytes'])
            if ea.get('id','').endswith(tuple('CRIMSON_'+k for k in SLOTS)):
                rows.append((ea['id'],a['starting_bid'],a['uuid'],a['auctioneer'],a['end'],ea))
        return data['lastUpdated'],data['totalPages'],rows
    ts,n,rows=page(0)
    with ThreadPoolExecutor(5) as pool:
        for u,m,page_rows in pool.map(page,range(1,n)):
            if (u,m)!=(ts,n):raise ValueError('Mixed auction generation')
            rows.extend(page_rows)
    if abs(time.time()-ts/1000)>150:raise ValueError('Stale auction generation')
    return ts,sorted(r for r in rows if r[4]>time.time()*1000)

def armor(p,items,ts,rows):
    print('BIN snapshot',utc(ts),'benchmark only, verify Kuudra first')
    for tier in ('','HOT_','BURNING_','FIERY_','INFERNAL_'):
        sets=[[r for r in rows if r[0]==tier+'CRIMSON_'+s] for s in SLOTS]
        print(tier or 'Basic',sum(b[0][1] for b in sets) if all(sets) else 'missing slot',[len(b) for b in sets])
        if tier or not all(sets):continue
        # Standardize to at least 5 stars, Ancient and 10 HPBs. No resale credit for surplus upgrades.
        # Assumes Growth V + Protection V via table. XP and any removal costs excluded.
        def inputs(r):
            ea=r[-1];stars=ea.get('upgrade_level',0)
            essence=sum(x['amount'] for step in items[r[0]]['upgrade_costs'][stars:5] for x in step if x['type']=='ESSENCE')
            return int(ea.get('modifier')!='ancient'),max(0,10-ea.get('hot_potato_count',0)),essence
        def cost(a,h,e):
            return a*250000+price(p,'PRECURSOR_GEAR',a,True)+min(price(p,'HOT_POTATO_BOOK',h,True),price(p,'ENCHANTED_BAKED_POTATO',h,True)+price(p,'SUGAR_CANE',3*h,True))+price(p,'ESSENCE_CRIMSON',e,True)
        # Keep the cheapest listing per exact incremental input vector, then walk joint depth.
        from itertools import product
        options=[]
        for b in sets:
            unique={}
            for r in b:
                # Cata 9 cannot purchase Crimson Essence on the Bazaar.
                if r[-1].get('upgrade_level',0)>=5:
                    unique.setdefault(inputs(r),r)
            options.append(list(unique.values()))
        if not all(options):
            print('Incomplete 5-star market')
            continue
        def total(rs):
            return sum(r[1] for r in rs)+cost(*map(sum,zip(*(inputs(r) for r in rs))))
        chosen=min(product(*options),key=total)
        for r,b in zip(chosen,sets):
            print(r[0],r[1],r[-1].get('upgrade_level',0),'stars',uuid_to_name(r[3]),r[2],'next 5+ star',next((other[1] for other in b if other[2]!=r[2] and other[-1].get('upgrade_level',0)>=5),None))
        print('5+ base subtotal',sum(r[1] for r in chosen))
        print('Ancient stones, HPBs, essence',list(map(sum,zip(*(inputs(r) for r in chosen)))),'model',round(total(chosen),1))
        print('40 books vs potato craft',price(p,'HOT_POTATO_BOOK',40,True),price(p,'ENCHANTED_BAKED_POTATO',40,True)+price(p,'SUGAR_CANE',120,True))
        print('4 precursor',price(p,'PRECURSOR_GEAR',4,True))

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--armor',action='store_true')
    args=ap.parse_args()
    d,_=snapshot()
    if args.armor: ts,rows=scan()
    bz=get_json(API+'skyblock/bazaar')
    if abs(time.time()-bz['lastUpdated']/1000)>150:raise ValueError('Stale book')
    print('Bazaar',utc(bz['lastUpdated']),'sell tax assumption 1.25%')
    p=bz['products']
    if args.armor:
        items={x['id']:x for x in get_json(API+'resources/skyblock/items')['items']}
    if args.armor:armor(p,items,ts,rows)
    farms(p,d)
