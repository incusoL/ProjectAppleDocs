import glob,json,os,time,collections
f='inventory.json'
d=json.load(open(f));don=set(json.load(open(f.replace('inventory','museum')))['donation_keys'])
xp={};parent={};sets=collections.defaultdict(set);names={};mapping={}
for i in json.load(open('items')):
 k=i['id'];names[k]=i['name'];a=i.get('museum_data',{})
 parent.update(a.get('parent',{}))
 if a.get('donation_xp'):xp[k]=a['donation_xp']
 for s,v in a.get('armor_set_donation_xp',{}).items():sets[s].add(k);xp[s]=v
 for x in a.get('mapped_item_ids',[]):mapping[x]=k
def expand(keys):
 s=set(keys)
 while True:
  n=s|{k for k,v in parent.items() if v in s}
  if n==s:return s
  s=n
def score(keys):return sum(xp.get(k,0) for k in expand(keys))
owned={i['id']:i for i in d['items'] if not i['location'].startswith(('museum','inventory/backpack_icons'))}
neu=json.load(open('neu'))
for k,v in neu['sets_to_items'].items():sets[k]=set(v)
