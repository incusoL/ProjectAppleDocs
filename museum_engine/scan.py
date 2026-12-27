from ah_deal_scanner import get_json,decode_extra_attrs
from concurrent.futures import ThreadPoolExecutor
import json,time,datetime
base='https://api.hypixel.net/v2/'
items=get_json(base+'resources/skyblock/items')['items']
json.dump(items,open('items','w'))
wanted={i['id'] for i in items if i.get('museum_data')}
def page(p):
 d=get_json(base+'skyblock/auctions?page='+str(p))
 assert d['page']==p
 a=[]
 for x in d['auctions']:
  if not x.get('bin') or x['bids'] or x.get('claimed') or not x['start']<=time.time()*1000<x['end']:continue
  k=decode_extra_attrs(x['item_bytes']).get('id')
  if k in wanted:a.append([k,x['starting_bid'],x['uuid'],x['auctioneer'],x['end'],x['item_name']])
 return d['lastUpdated'],d['totalPages'],a
with ThreadPoolExecutor(6) as pool:
 t,n,a=page(0)
 for u,m,r in pool.map(page,range(1,n)):
  assert u==t and n==m,(t,u)
  a+=r
 print(n,len(a),datetime.datetime.fromtimestamp(t/1000,datetime.timezone.utc))
 json.dump([t,a],open('ah','w'))
