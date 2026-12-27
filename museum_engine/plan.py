import sys,runpy,os,json,time
from ah_deal_scanner import uuid_to_name
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
cache=json.load(open('players')) if os.path.exists('players') else {}
routesout=[]
def place(i):
 s=i['location'].replace('inventory/backpack_contents/','Backpack index ').replace('inventory/ender_chest_contents','Ender Chest').replace('loadout/','').replace('inventory/','')
 return ' · '+s
def title(k):
 return k.replace('_',' ').title() if k in sets else names[k]
for tag in ['mixed','only','safe']:
 sys.argv=['solve.py',tag]
 globals().update({k:v for k,v in runpy.run_path(os.path.join(os.path.dirname(__file__),'solve.py')).items() if not k.startswith('_')})
 chosen=sorted(free,key=lambda k:(any('soulbound' not in str(owned.get(i)).lower() for i in parts[k]),title(k)))+ sorted(keys,key=lambda k:any(book[i][0][1] for i in missing[k]))
 seen=set(don);rows=[];used=set()
 for k in chosen:
  items=[]
  for i in sorted(parts[k]):
   assert i not in used
   used.add(i)
   if i in have:
    items.append([names[i]+place(owned[i]),0,'','Held' if 'soulbound' in str(owned.get(i)).lower() else 'Binds on donation',0,0,0])
   else:
    r=book[i];price,uid,seller,end,name=r[0]
    items.append([name,price,uid,seller if uid else seller.replace('_',' ').title(),end,len(r) if uid else 0,r[1][0] if uid and len(r)>1 else 0])
  gain=score(seen|{k})-score(seen)
  other=expand([k])-expand(seen)-{k}
  seen.add(k)
  rows.append([title(k),gain,score(seen),items,', '.join(title(j) for j in sorted(other))])
 ids=[i for r in rows for i in r[3] if i[2]]
 assert len(set(i[2] for i in ids))==len(ids) and score(seen)>=600
 total=sum(i[1] for r in rows for i in r[3])
 assert abs(total-v)<0.01
 print(tag,score(start),score(seen),total,len(ids),sum(i[1] for i in ids),min((i[4] for i in ids),default=0),flush=True)
 routesout.append(rows)
need={i[3] for rows in routesout for r in rows for i in r[3] if i[2]}-cache.keys()
with ThreadPoolExecutor(5) as pool:
 for u,name in zip(sorted(need),pool.map(uuid_to_name,sorted(need))):cache[u]=name
json.dump(cache,open('players','w'))
for rows in routesout:
 for r in rows:
  for i in r[3]:
   if i[2]:i[3]=cache[i[3]]
print('unresolved',sum(len(n)>16 for n in cache.values()))
json.dump(routesout,open('routes','w'))
print(datetime.fromtimestamp(t/1000,timezone.utc))
