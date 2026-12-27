from ah_deal_scanner import get_json
import json
for name in ['resources/skyblock/collections','skyblock/bazaar']:
 json.dump(get_json('https://api.hypixel.net/v2/'+name),open(name.split('/')[-1],'w'))

from crafts import stock
import time
e=get_json("https://api.hypixel.net/v2/resources/skyblock/election")["mayor"]
json.dump(dict(timestamp=int(time.time()*1000),gold=stock['GOLD_INGOT'],diana="Diana" in (e["name"],e.get("minister",{}).get("name"))),open("event.json","w"))
