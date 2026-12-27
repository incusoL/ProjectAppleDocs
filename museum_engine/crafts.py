from base import *
import zipfile,re
from progression import counts
from functools import lru_cache
z=zipfile.ZipFile('repo.zip')
paths={k.split('/')[-1][:-5]:k for k in z.namelist() if '/items/' in k and k.endswith('.json')}
@lru_cache(None)
def info(k):
 return json.loads(z.read(paths[k])) if k in paths else {}
gates={}
for category in json.load(open('collections'))['collections'].values():
 for k,v in category['items'].items():
  for tier in v['tiers']:
   gate=v['name']+' '+['','I','II','III','IV','V','VI','VII','VIII','IX','X','XI','XII','XIII','XIV','XV','XVI','XVII','XVIII','XIX','XX'][tier['tier']]
   gates[gate]=d['collections'].get(k,0)>=tier['amountRequired']
def gate(k):return info(k).get('crafttext','').replace('Requires: ','').strip()
def recipe(k):
 j=info(k)
 for r in ([j['recipe']] if j.get('recipe') else j.get('recipes',[])):
  if r.get('type','crafting')!='crafting' or r.get('count',1)!=1:continue
  c=collections.Counter()
  for slot,v in r.items():
   if re.fullmatch('[ABC][123]',slot) and v:
    key,qty=v.rsplit(':',1) if ':' in v else (v,1)
    c[re.sub(r'-(\d+)$',r':\1',key)]+=int(qty)
  if c:return c
 return {}
products=json.load(open('bazaar'))['products']
stock=counts(d)
parts={k:sets.get(k,{k}) for k in xp if k not in expand(don)}
if __name__=='__main__':
 for k,group in parts.items():
  req=collections.Counter()
  for i in group-owned.keys():req.update(recipe(i))
  if req and all(recipe(i) for i in group-owned.keys()):
   g=gate(next(iter(group-owned.keys())))
   if gates.get(g):print(k,g,dict(req-stock))

def ingredients(i):
    if i=='PROMISING_PICKAXE':
        return collections.Counter(IRON_INGOT=27,STICK=2)
    if not gates.get(gate(i)) and i not in {'FEL_SWORD','VENOMS_TOUCH','SPIDER_QUEENS_STINGER','WEREWOLF','UNSTABLE_DRAGON','OLD_DRAGON','HOLY_DRAGON','PROTECTOR_DRAGON','STRONG_DRAGON'}:
        return {}
    req=recipe(i)
    if not req:return {}
    if i=='FARM_ARMOR_BOOTS':
        req.pop('FARM_SUIT_BOOTS')
        req.update(recipe('FARM_SUIT_BOOTS'))
    return req

def add_options(book,parts,have):
    from bz_shopping_calc import walk_ask
    remaining=stock.copy()
    options={}
    for k in sorted(parts):
        if k in expand(don):continue
        available=remaining.copy()
        proposal={}
        for i in sorted(parts[k]-have):
            req=ingredients(i)
            if not req:continue
            if any(j in xp and j not in products for j in req):continue
            if any(j not in products for j in req-available):continue
            values=[walk_ask(products[j],q)[0] for j,q in (req-available).items()]
            if None in values:continue
            amount=round(sum(values),1)
            if book[i] and book[i][0][0]<=amount:continue
            proposal[i]=[amount,'','CRAFT',0,names[i]]
            available.subtract(req & available)
        if all(book[i] or i in proposal for i in parts[k]-have):
            remaining=available
            for i,offer in proposal.items():
                book[i].insert(0,offer)
                options[i]=ingredients(i)
    return options
