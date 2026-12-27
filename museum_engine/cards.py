from base import *
from museum_live import ROOT,publish,snapshot
from pathlib import Path
def title(k):return k.replace('_',' ').title() if k in sets else names[k]
lookup={title(k):k for k in xp}
book={a[2]:a[0] for a in json.load(open('ah'))[1]}
routes=json.load(open('routes'))
from upgrades import improve
changes=improve(routes[0])
for key,c in changes.items():book[c['uid']]=key
tracked=set()
for route in routes:
 for row in route:
  k=lookup[row[0]]
  row.append(k)
  parts=set(sets.get(k,{k}))
  for item in row[3]:
   i=book[item[2]] if item[2] else next(j for j in parts if names[j]==item[0].split(' · ')[0])
   parts.remove(i)
   item.append(i)
   tracked.add(i)
  assert not parts
cat=dict(tracked=sorted(tracked),credit={k:sorted(expand([k])) for k in xp},xp=xp,materials=['ENCHANTED_SUGAR','SUGAR_CANE','STICK','PRISMARINE_SHARD'])
from report import annotate
annotate(routes,cat,changes)
state=publish(d,json.load(open('museum.json')),cat)
print(state['stock'])
Path('cards').write_text(json.dumps([routes,cat,state]).replace('<','\\u003c'))
