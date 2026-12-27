from crafts import *
from bz_shopping_calc import walk_ask
from datetime import datetime,timezone
def pretty(k):
 return names.get(k,k.replace('_',' ').title())
def describe(c):
 return ', '.join(f'{q}× {pretty(i)}' for i,q in sorted(c.items()) if q)
def annotate(routes,cat,changes):
 notes={
 'DECENT_BOW':'Gregory · 500 coins in the Dragon’s Nest during a dragon fight. Skip the BIN if he is there.',
 'ADVANCED_GARDENING_AXE':'Garden · SkyMart. 5 Copper for Basic and 20 Copper to upgrade. Check your Copper first.',
 'SERIOUSLY_DAMAGED_AXE':'Galatea · first visit to Swoop may grant one. Amaury sells it for 5,000 if accessible.',
 'FESTIVE_SINKER':'Jerry’s Workshop · Sherry sells it for 50,000 when open.',
 'SPORE_HARVESTER':'Crimson Isle · Mage Emissary, 100,000 before discounts if unlocked.',
 'THORNLEAF_SCYTHE':'Crimson Isle · Barbarian Emissary, 100,000 if unlocked.',
 'ZOMBIE_SWORD':'Compare two additional Zombie’s Hearts + 1 stick. Reserve the first heart for donation.',
 'LAPIS_PICKAXE':'Upgrade a spare Rookie Pickaxe with 64 Gold Ingots and 1 stick. Check Copper II for crafting the base.',
 'ANCESTRAL_SPADE':'Diana · 32 owned Gold Ingots plus the displayed fee while in office.'}
 total=collections.Counter()
 audit=[]
 for label,gain,end,items,prev,key in routes[0]:
  req=collections.Counter()
  for item in items:
   i=item[7]
   if item[3]=='Craft':
    req.update(ingredients(i))
   elif item[2]:
    reason=notes.get(key,'')
    if key in changes:
     reason=changes[key]["note"]
     total.update(changes[key]["extra"])
    elif gate(i) and not gates.get(gate(i)):
     reason=reason or 'Recipe gate unconfirmed or locked · '+gate(i)
    elif i=='ZOMBIE_HEART':
     reason='Crafting needs 256 Enchanted Rotten Flesh. BIN cheaper at quoted asks.'
    if not reason:reason='No direct eligible craft or cheaper verified shop found. Check drops already held on island.'
    notes[key]=reason
    audit.append(f'{item[0]} | {item[1]:,} | {reason}')
  if req:
   notes[key]=describe(req)
   if key=='FARM_ARMOR':notes[key]+='. Make Farm Suit Boots from wheat first.'
   if key=='PROMISING_PICKAXE':notes[key]+='. Convert iron to 3 iron blocks first.'
   total.update(req)
 at=datetime.fromtimestamp(json.load(open('bazaar'))['lastUpdated']/1000,timezone.utc)
 lines=[f'Bazaar snapshot {at} · check quantities again after crafting.','Already held · '+describe(stock&total)]
 spend=0
 for i,q in sorted((total-stock).items()):
  price,_,supply=walk_ask(products[i],q)
  lines.append(f'{q}× {pretty(i)} · {price:,.1f} coins · {supply:,} offered')
  spend+=price
 expected=sum(i[1] for r in routes[0] for i in r[3] if i[3]=='Craft')+sum(c['fee'] for c in changes.values())
 if abs(expected-spend)>0.01:
  lines.append(f'Combined order depth adjustment {spend-expected:,.1f} coins')
  cat['adjustment']=round(spend-expected,1)
 print(spend,changes)
 with open('Museum6.txt','w') as out:
  print(f'Museum 6 · {score(don)} modeled XP · stop at 600 · prices include materials · donations bind gear',file=out)
  for name,gain,end,items,_,key in routes[0]:
   print(f'\n{name} +{gain} XP → {end}',notes.get(key,''),file=out)
   for label,c,uid,seller,*_ in items:
    print(f'{label} | {c:,.1f} | {seller}',file=out)
    if uid:print('/viewauction '+uid,file=out)
 lines.append(f'Instant-buy total {spend:,.1f} coins')
 cat.update(notes=notes,basket='<br>'.join(lines))
 with open('Museum6.txt','a') as out:
  print('\nCRAFT MATERIALS\n'+'\n'.join(lines),file=out)
  for r in routes[0]:
   if any(i[3]=='Craft' for i in r[3]):print(r[0],'—',notes[r[5]],file=out)
  print('\nAUCTION CHECKS\n'+'\n'.join(audit),file=out)
