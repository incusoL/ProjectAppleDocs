"""Project Apple. One-shot public conversion search, local Apple coverage, no orders."""
import json, re, time, zipfile, hashlib, os
from collections import Counter, defaultdict
from itertools import product
from pathlib import Path
from datetime import datetime,timezone
from ah_deal_scanner import get_json
from gather_compare import walk
from museum_live import snapshot,HOME
from progression import counts

ROOT=Path(__file__).resolve().parent
API='https://api.hypixel.net/v2/'
ROMAN='- I II III IV V VI VII VIII IX X XI XII XIII XIV XV XVI XVII XVIII XIX XX'.split()
LOTS=(1,4,12,32,64,100,256,1024,2048)
def parse(item):
    k,_,qty=item.partition(':')
    return re.sub(r'-(\d+)$',r':\1',k),float(qty or 1)

def recipes(z,p):
    crafts=defaultdict(list);shops=[]
    for f in z.namelist():
        if '/items/' not in f or not f.endswith('.json'):continue
        j=json.loads(z.read(f));key=j.get('internalname','')
        for r in ([j['recipe']] if j.get('recipe') else [])+j.get('recipes',[]):
            typ=r.get('type','crafting');src=Counter()
            if typ=='forge' and r.get('duration') and r.get('inputs'):
                for v in r['inputs']:
                    k,q=parse(v);src[k]+=q
                out=r.get('overrideOutputId',key)
                if out in p and src and set(src)<=p.keys()|{'SKYBLOCK_COIN'}:
                    shops.append((out,r.get('count',1),src,'Forge '+(str(int(r['duration']))+'s' if r['duration']<60 else str(round(r['duration']/3600,2))+'h')))
            elif typ=='npc_shop':
                out,n=parse(r['result'])
                if out not in p or not n.is_integer():continue
                for v in r['cost']:
                    k,q=parse(v);src[k]+=q
                if src and set(src)<=p.keys()|{'SKYBLOCK_COIN'}:shops.append((out,int(n),src,key))
            elif typ=='crafting':
                out=r.get('overrideOutputId',key)
                for slot,v in r.items():
                    if v and re.fullmatch('[ABC][123]',slot):
                        k,q=parse(v);src[k]+=int(q)
                if src and out not in src and len(src)<=6:
                    crafts[out].append((r.get('count',1),src,j.get('crafttext','').replace('Requires: ','').strip()))
    return crafts,shops

def trees(out,crafts,p,path=(),depth=2):
    if out in path:return
    for n,src,gate in crafts.get(out,[]):
        choices=[]
        for k,q in src.items():
            opts=[(Counter({k:q}),[])] if k in p else []
            if depth:
                for units,materials,steps in trees(k,crafts,p,path+(out,),depth-1):
                    if units!=1:continue
                    opts.append((Counter({j:v*q for j,v in materials.items()}),[(j,v*q,g) for j,v,g in steps]))
                    if len(opts)>=4:break
            choices.append(opts)
        for combo in product(*choices):
            bag=Counter();steps=[]
            for inputs,s in combo:bag.update(inputs);steps.extend(s)
            if not set(bag).intersection(path+(out,)):
                yield n,bag,steps+[(out,1,gate)]

def quote(p,src,out,units,n,stock,npc=0,limit=12_000_000):
    cost=cash=opp=stresscost=0;need={};held={}
    for k,v in src.items():
        q=v*n
        if k=='SKYBLOCK_COIN':
            cost+=q;cash+=q;stresscost+=q;continue
        if q>71680 or q!=int(q):return
        q=int(q);used=min(q,stock[k]);missing=q-used
        full=walk(p,k,q,True);buy=walk(p,k,missing,True);lost=walk(p,k,used)
        if None in (full,buy,lost) or full<=0:return
        fallback=walk({k:{'buy_summary':p[k]['buy_summary'][1:]}},k,q,True)
        stresscost+=fallback if fallback is not None else float('inf')
        cost+=full;cash+=buy;opp+=lost
        if used:held[k]=used
        if missing:need[k]=missing
    if cost>limit or cost<=0:return
    sale=npc*units*n if npc else walk(p,out,units*n)
    if not sale or sale<=cost:return
    fallback=sale if npc else walk({out:{'sell_summary':p[out]['sell_summary'][1:]}},out,units*n)
    stress=min(sale*(1 if npc else .95),fallback or 0)-stresscost
    return dict(batch=n,output=units*n,spend=round(cash,1),replacement=round(cost,1),sale=round(sale,1),
                net=round(sale-cost,1),adjusted=round(sale-cash-opp,1),stress=round(stress,1) if stresscost!=float('inf') and fallback else None,
                need=need,held=held)

def scan(p,items,col,d,mayor,z):
    gates={}
    for group in col.values():
        for k,row in group['items'].items():
            for t in row['tiers']:
                if t['tier']<len(ROMAN):
                    gates[row['name']+' '+ROMAN[t['tier']]]=d['collections'].get(k,0)>=t['amountRequired']
    crafts,shops=recipes(z,p);stock=counts(d);results=[]
    stock['ENCHANTED_GOLD_BLOCK']=max(0,stock['ENCHANTED_GOLD_BLOCK']-20)
    def check(out,units,src,kind,status,steps=(),npc=0):
        if not npc and not p.get(out,{}).get('sell_summary'):return
        if any(k!='SKYBLOCK_COIN' and not p.get(k,{}).get('buy_summary') for k in src):return
        if sum(v*(1 if k=='SKYBLOCK_COIN' else p[k]['buy_summary'][0]['pricePerUnit']) for k,v in src.items())>=units*(npc or p[out]['sell_summary'][0]['pricePerUnit']*.9875):return
        options=[q for n in ((1,3,6) if kind.startswith("Forge") else LOTS) if (q:=quote(p,src,out,units,n,stock,npc))]
        if options:
            results.append(dict(out=out,kind=kind,status=status,steps=steps,inputs=dict(src),exit='NPC' if npc else 'BZ',lots=options,**max(options,key=lambda r:r['net'])))
    for k in p:
        npc=items.get(k,{}).get('npc_sell_price',0)
        if npc:check(k,1,{k:1},'NPC floor','check NPC cap',npc=npc)
        for s in items.get(k,{}).get('salvages',[]):
            if s['type']=='ESSENCE':check('ESSENCE_'+s['essence_type'],s['amount'],{k:1},'Salvage','verify salvage')
        for n,bag,steps in trees(k,crafts,p):
            missing=[g or 'unknown recipe gate' for _,_,g in steps if not gates.get(g)]
            status=', '.join(sorted(set(missing))) if missing else 'collection met'
            check(k,n,bag,'Craft',status,steps)
            if npc:check(k,n,bag,'Craft','check NPC cap / '+status,steps,npc)
    for k,n,src,merchant in shops:
        status='verify shop and stock'
        if merchant.startswith('Forge'):
            status='check HotM and slots'
            if k in ('TUNGSTEN_KEY','UMBER_KEY'):status='requires HotM VII and collection IV'
            if k in ('GEMSTONE_MIXTURE','POWER_CRYSTAL','BEJEWELED_HANDLE'):status='six slots / check timers' if not d.get('forge_processes',{}).get('forge_1') else 'check occupied slots'
        if merchant=='ODAWA_NPC' and k=='JUNGLE_KEY':status='locate Odawa in Jungle'
        if merchant=='LIZ_NPC' and 'Stock Exchange' not in [v['name'] for v in mayor['perks']]:status='blocked / Stock Exchange'
        if merchant=='MIRIA_NPC' and k=='LARGE_SLOTH_CLAW':status='verify Miria IV'
        if merchant=='VARGUL_NPC':status='seasonal / check Great Spook'
        check(k,n,src,merchant,status)
    return sorted(results,key=lambda x:-x['net'])

def run():
    d,_=snapshot()
    folder=HOME/'oddities';folder.mkdir(exist_ok=True,mode=0o700)
    archive=Path(os.getenv('APPLE_NEU_ZIP',HOME/'museum6-0526'/'repo.zip'))
    items={i['id']:i for i in get_json(API+'resources/skyblock/items')['items']}
    col=get_json(API+'resources/skyblock/collections')['collections']
    mayor=get_json(API+'resources/skyblock/election')['mayor']
    bz=get_json(API+'skyblock/bazaar');ts=bz['lastUpdated']
    if abs(time.time()-ts/1000)>150:raise ValueError('Stale book')
    with zipfile.ZipFile(archive) as z:rows=scan(bz['products'],items,col,d,mayor,z)
    data=dict(ts=ts,profile=d['captured_utc'],mayor=mayor['name'],archive=hashlib.sha256(archive.read_bytes()).hexdigest(),rows=rows)
    data['combat']=dict(xp=d['skills']['SKILL_COMBAT'],purse=d['purse'].get('coin_purse'),floor=d['dungeons']['catacombs'].get('highest_tier_completed'))
    dest=folder/(str(ts)+'.json');tmp=dest.with_suffix('.tmp');tmp.write_text(json.dumps(data,allow_nan=False));tmp.replace(dest)
    print(datetime.fromtimestamp(ts/1000,timezone.utc),len(rows),'candidates',dest)
    for x in rows[:14]:print(x['out'],x['output'],x['status'],x['net'],x['stress'],x['inputs'])
    from oddity_report import publish
    publish(data,folder,items,ROOT)
    return data
if __name__=='__main__':run()
