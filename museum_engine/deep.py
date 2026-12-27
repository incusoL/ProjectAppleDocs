"""Snapshot-only Museum audit. Run via museum_market.py --audit."""
from crafts import *
import numpy as np
from scipy.optimize import milp, Bounds, LinearConstraint
from scipy.sparse import coo_matrix
from datetime import datetime, timezone
from ah_deal_scanner import uuid_to_name

stamp, auctions=json.load(open('ah'))
official=collections.defaultdict(set)
for obj in json.load(open('items')):
 for group in obj.get('museum_data',{}).get('armor_set_donation_xp',{}):
  official[group].add(obj['id'])
prior=expand(don)
targets={k:v for k,v in parts.items() if v and (k not in sets or v==official[k])}
gear=set().union(*targets.values())
offers=collections.defaultdict(list)
for k,c,u,s,e,n in sorted(auctions):
 if e>stamp+120000:offers[k].append((c,u,s,e,n))
shops={}
for npc in sorted(paths):
 if not npc.endswith('_NPC'):continue
 for row in info(npc).get('recipes',[]):
  if row.get('type')!='npc_shop' or len(row.get('cost',[]))!=1:continue
  cost=row['cost'][0]
  if not cost.startswith('SKYBLOCK_COIN:'):continue
  k,_,qty=row['result'].partition(':')
  if k in gear and float(qty or 1)==1:
   shops[k]=min(shops.get(k,(float('inf'),'')),(float(cost.split(':')[1]),npc[:-4]))

for slot,c in zip(['HELMET','CHESTPLATE','LEGGINGS','BOOTS'],[50000,80000,70000,40000]):
 shops['SNORKELING_'+slot]=(c,'NEMO')
shops['FESTIVE_SINKER']=(50000,'SHERRY')

def optimize(mode):
 rows=collections.defaultdict(dict); limits={}; labels=[]; prices=[]; bounds=[]
 def var(label,cost,cap,coeff):
  j=len(labels);labels.append(label);prices.append(round(cost*10));bounds.append(cap)
  for k,v in coeff.items():rows[k][j]=v
 for k,group in targets.items():
  coeff={i:-1 for i in group}
  coeff['goal']=sum(xp.get(x,0) for x in expand([k])-prior)
  for x in expand([k])-prior:coeff['credit/'+x]=1
  var(('donate',k),0,int(mode!='no-axe' or k!='NEX_TITANUM'),coeff)
 limits['goal']=600-score(don)
 todo=list(gear);seen=set()
 while todo:
  i=todo.pop()
  if i in seen:continue
  seen.add(i)
  if i in gear and i in owned:
   var(('held',i),0,1,{i:1})
  elif stock[i]>0 and i in products and i not in ('ENCHANTED_GOLD_BLOCK','ENCHANTED_DIAMOND_BLOCK'):
   var(('stock',i),0,stock[i],{i:1})
  for index,(c,*_) in enumerate(offers[i][:5]):
   var(('bin',i,index),c,1,{i:1})
  if i in shops and mode in ('park','events','compact') and (shops[i][1] in ('NEMO','AMAURY') or mode=='events' and shops[i][1] in ('GREGORY','SHERRY')):
   c,npc=shops[i];var(('shop',i,npc),c,1,{i:1})
  if i in products:
   for j,b in enumerate(products[i]['buy_summary']):
    var(('bz',i,j),b['pricePerUnit'],b['amount'],{i:1})
  if mode=='direct' and i not in gear:continue
  req=recipe(i) if i=='FARM_ARMOR_BOOTS' else ingredients(i)
  if mode=='compact' and i.startswith('ENCHANTED_') and i in products:continue
  if not req or i in req or any(k in gear and k in owned for k in req):continue
  if mode=='direct' and any(k not in products for k in req):continue
  var(('craft',i),0,100000,{i:1,**{k:-q for k,q in req.items()}})
  todo.extend(req)
 # Each credit needs a selected donation. Shared items have one balance constraint.
 rr=[];cc=[];vv=[]
 for j,r in enumerate(rows.values()):
  for col,v in r.items():rr.append(j);cc.append(col);vv.append(v)
 A=coo_matrix((vv,(rr,cc)),shape=(len(rows),len(labels))).tocsc()
 low=np.array([limits.get(k,0) for k in rows])
 high=np.array([1 if k.startswith('credit/') else np.inf if k=='goal' else 0 for k in rows])
 res=milp(prices,integrality=[int(l[0] not in ('bz','stock')) for l in labels],bounds=Bounds(0,bounds),constraints=LinearConstraint(A,low,high),options={'time_limit':30,'mip_rel_gap':0})
 if not res.success:raise ValueError((res.message,res.fun,res.mip_gap))
 x=np.rint(res.x).astype(int)
 assert np.all(A@x>=low) and np.all(A@x<=high) and np.all(x<=bounds) and np.all(x>=0)
 picks=[(l,int(n),int(n)*p/10) for l,n,p in zip(labels,x,prices) if n and l[0]!='xp']
 assert score(don|{l[1] for l,n,c in picks if l[0]=='donate'})>=600
 return round(sum(c for l,n,c in picks),1),picks

def audit():
 from concurrent.futures import ThreadPoolExecutor
 def title(i):
  return {'MELON':'Tater Armor','PUMPKIN':'Sprout Armor','GROWTH':'Armor of Growth'}.get(i,i.replace('_',' ').title() if i in sets else names.get(i,i.replace('_',' ').title()))
 def utc(t):return datetime.fromtimestamp(t/1000,timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
 def describe(req):return ', '.join(f'{q:,} × {title(i)}' for i,q in req.items())
 modes={'direct':'Direct recipes only','deep':'Recursive, no shops','no-axe':'Recursive without Prime Huntaxe or shops','compact':'Galatea, buy enchanted ingredients','park':'Galatea, recursive','events':'Galatea plus Gregory and Sherry if open'}
 results={m:optimize(m) for m in modes}
 lines=['MUSEUM 6    /    Acquisition audit',f"Apple {d['captured_utc']}   •   {score(don)} modeled XP",f"AH {utc(stamp)}   •   Bazaar {utc(json.load(open('bazaar'))['lastUpdated'])}",
 'Snapshot only. Reprice before spending. Use ONE route. Donation permanently binds gear.',
 'Counts verified collection gates and selected ungated recipes. Check recipe previews, shop access and parent credit in game.',
 'Cash only. Excludes labor, resale value, island chests and unverified quest unlocks. Gold and diamond blocks reserved.','']
 for m,(val,p) in results.items():lines.append(f'{val:,.1f}   {modes[m]}')
 players={offers[l[1]][l[2]][2] for m,(val,p) in results.items() for l,n,c in p if l[0]=='bin'}
 sellers=json.load(open('players')) if os.path.exists('players') else {}
 missing=sorted(players-sellers.keys())
 with ThreadPoolExecutor(4) as pool:
  sellers.update(zip(missing,pool.map(uuid_to_name,missing)))
 for m in ('park','compact','deep','no-axe','events'):
  val,p=results[m]
  lines.extend(['','━'*54,modes[m].upper()+f'    {val:,.1f} coins',''])
  bag=collections.Counter();paid=collections.Counter();held=collections.Counter();craft={};bins=[];npc=[];chosen=[]
  for l,n,c in p:
   kind,i=l[:2]
   if kind=='bz':bag[i]+=n;paid[i]+=c
   if kind in ('stock','held'):held[i]+=n
   if kind=='craft':craft[i]=n
   if kind=='donate':chosen.append(i)
   if kind=='shop':npc.append(f'{l[2].title()}    {title(i)}    {c:,}')
   if kind=='bin':
    offers_i=offers[i];price,uid,seller,end,name=offers_i[l[2]]
    nxt=offers_i[1][0] if len(offers_i)>1 else '—'
    bins.append(f'{name}    {price:,}    {sellers[seller]}    ({len(offers_i)} listings, next {nxt})\n/viewauction {uid}')
  lines+=['Deducted once    '+(describe(held) or 'none'),'','Merchants']+sorted(npc)+['','Bazaar instant-buy    '+f'{sum(paid.values()):,.1f}']
  for i in sorted(bag):
   supply=sum(x['amount'] for x in products[i]['buy_summary'])
   lines.append(f'{bag[i]:,} × {title(i)}    {paid[i]:,.1f} coins    {supply:,} offered')
  lines+=['','Craft in order • total inputs per line']
  while craft:
   before=len(craft)
   for i in sorted(craft):
    req=recipe(i) if i=='FARM_ARMOR_BOOTS' else ingredients(i)
    if set(req)&craft.keys():continue
    n=craft.pop(i)
    lines.append(f'{n:,} × {title(i)}    ←    '+describe({k:q*n for k,q in req.items()}))
   if len(craft)==before:raise ValueError('Recipe cycle')
  lines+=['','BIN snapshot • refresh before buying']+sorted(bins)+['','Donate only these final items • check XP before binding']
  seen=set(prior)
  for i in sorted(chosen,key=lambda k:score(expand([k])-prior)):
   gain=score(seen|{i})-score(seen);seen.add(i)
   lines.append(f'{score(seen)}   +{gain}   {title(i)}'+('    '+describe(dict.fromkeys(sorted(targets[i]),1)) if i in sets else ''))
 return '\n'.join(lines)

if __name__=='__main__':
 open('audit.txt','w').write(audit())
