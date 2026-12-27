from base import *
import sys
t,a=json.load(open('ah'))
book=collections.defaultdict(list)
for k,*r in sorted(a):
 if r[3]>time.time()*1000+120000:book[k].append(r)
sets['END'].update(['ENDER_'+k for k in ['BELT','CLOAK','NECKLACE','GAUNTLET']])
exclude=set()
if os.path.exists('allow'):exclude.update(sets.keys()-set(open('allow').read().split()))
if 'only' not in sys.argv:
 for k,(price,seller) in json.load(open('vendors')).items():
  if seller not in ('SHERRY','GREGORY') and (not book[k] or price<book[k][0][0]):book[k].insert(0,[int(price),'',seller,0,names[k]])
if 'mixed' in sys.argv and os.path.exists('event.json'):
 event=json.load(open("event.json"))
 if abs(event["timestamp"]-t)<300000 and event["diana"] and event["gold"]>=32:
  book["ANCESTRAL_SPADE"].insert(0,[5000,'','DIANA',0,names['ANCESTRAL_SPADE']])
parts={k:sets.get(k,{k}) for k in xp}
have=set(owned)
if 'safe' in sys.argv:have={k for k in have if 'soulbound' in str(owned[k]).lower()}
from crafts import add_options
crafts=add_options(book,parts,have) if "mixed" in sys.argv else {}
missing={k:sorted(v-have) for k,v in parts.items()}
cost={k:sum(book[i][0][0] for i in v) for k,v in missing.items() if k not in exclude and all(book[i] for i in v)}
free={k for k,v in cost.items() if not v}-expand(don)
start=expand(don|free)
def merge(a,b):
 r={}
 for x,(v,p) in a.items():
  for y,(w,q) in b.items():
   if v+w<r.get(x+y,(float('inf'),))[0]:r[x+y]=(v+w,p+q)
 return r
def dp(k):
 r={0:(0,[])}
 for child in children[k]:r=merge(r,dp(child))
 if k in cost and k not in start:
  x=score(expand([k])-start) if not expand([k])&start else sum(xp.get(j,0) for j in expand([k])-start)
  if r.get(x,(float('inf'),))[0]>cost[k]:r[x]=cost[k],[k]
 return r
children=collections.defaultdict(list)
for c,p in parent.items():children[p].append(c)
result={0:(0,[])}
for k in sorted((set(xp)|set(parent.values()))-parent.keys()):result=merge(result,dp(k))
v,keys=min(pair for x,pair in result.items() if x+score(start)>=600)
keys.sort(key=lambda k:cost[k]/sum(xp.get(j,0) for j in expand([k])-start))
assert score(start|set(keys))>=600
if __name__=='__main__':
 print(free,score(start),v,len(keys),sum(len(missing[k]) for k in keys))
 print([(k,cost[k]) for k in keys if k in sets])
 print(' '.join(k for k in keys if k not in sets))
