"""Independent, unaffiliated market sampler. python collect.py [watch]
See https://developer.hypixel.net/policies/ before operating. Keyless market
and election endpoints only. AH observations are sampled lots, never complete
volume or matched upgrade prices. No buyer, seller or item UUID retained.
"""
import base64
import gzip
import hashlib
import io
import json
import re
import sqlite3
import struct
import sys
import time
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.request import Request
from api_guard import fetch

FEEDS = {
    "skyblock/bazaar": 180,
    "resources/skyblock/election": 3600,
    "skyblock/auctions_ended": 120,
}
HOUR = 3600000


def setup(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS cooldown(feed TEXT PRIMARY KEY, until REAL);
    CREATE TABLE IF NOT EXISTS sampled(feed TEXT, ts INTEGER, received INTEGER,
        PRIMARY KEY(feed,ts));
    CREATE TABLE IF NOT EXISTS auction_sales(lot TEXT PRIMARY KEY, ts INTEGER,
        item TEXT, units INTEGER, price INTEGER, bin INTEGER);
    CREATE INDEX IF NOT EXISTS by_sale ON auction_sales(ts);
    CREATE TABLE IF NOT EXISTS price_hour(ts INTEGER,id TEXT, samples INTEGER,
        min_bid REAL, avg_bid REAL, max_bid REAL, min_ask REAL, avg_ask REAL,
        max_ask REAL, PRIMARY KEY(ts,id));
    CREATE TABLE IF NOT EXISTS lot_hour(ts INTEGER,item TEXT,bin INTEGER,
        samples INTEGER, coins INTEGER, units INTEGER, PRIMARY KEY(ts,item,bin));
    -- Hypixel quick_status mapping (verified live Dec 24, 2026):
    --   bid_price=sellPrice (instant-sell), ask_price=buyPrice (instant-buy)
    --   bid_vol=sellVolume (units in open BUY orders), ask_vol=buyVolume (units in open SELL offers)
    --   inst_sold_week=sellMovingWeek (7d proxy + live state), inst_bought_week=buyMovingWeek (7d proxy + live state)
    --   bid_orders=sellOrders (BUY order count), ask_orders=buyOrders (SELL offer count)
    CREATE TABLE IF NOT EXISTS bz_flow(
        ts INTEGER,
        id TEXT,
        bid_price REAL,
        ask_price REAL,
        bid_vol INTEGER,
        ask_vol INTEGER,
        inst_sold_week INTEGER,
        inst_bought_week INTEGER,
        bid_orders INTEGER,
        ask_orders INTEGER,
        PRIMARY KEY(ts, id)
    );
    CREATE INDEX IF NOT EXISTS by_flow_id ON bz_flow(id, ts);
    CREATE TABLE IF NOT EXISTS flow_hour(
        ts INTEGER,
        id TEXT,
        samples INTEGER,
        avg_bid REAL,
        avg_ask REAL,
        avg_bid_vol REAL,
        avg_ask_vol REAL,
        max_inst_bought_week INTEGER,
        max_inst_sold_week INTEGER,
        avg_bid_orders REAL,
        avg_ask_orders REAL,
        PRIMARY KEY(ts, id)
    );
    """)


def lot_info(payload):
    # Decode the exact NBT path. Nested items may have their own ids.
    with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode(payload))) as src:
        f = io.BytesIO(src.read(1048576))

    def number(fmt):
        return struct.unpack('>'+fmt, f.read(struct.calcsize('>'+fmt)))[0]

    def string():
        return f.read(number('H')).decode('utf8','replace')

    def tag(kind, level=0):
        if level > 48:
            raise ValueError('NBT nesting')
        if 1 <= kind <= 6:
            return number('bhiqfd'[kind-1])
        if kind == 8:
            return string()
        if kind == 10:
            out = {}
            while (child := number('B')):
                key = string()
                out[key] = tag(child,level+1)
            return out
        if kind in (7,9,11,12):
            child = number('B') if kind == 9 else {7:1,11:3,12:4}[kind]
            n = number('i')
            if not 0 <= n <= 1048576:
                raise ValueError('NBT length')
            if kind == 9:
                return [tag(child,level+1) for _ in range(n)]
            f.seek(n*{7:1,11:4,12:8}[kind],1)
            return None
        raise ValueError('NBT type')

    root = number('B')
    string()
    item = tag(root)['i'][0]
    return item['tag']['ExtraAttributes']['id'], item['Count']


def ingest(db,feed,d):
    if not d.get('success'):
        raise ValueError('unsuccessful response')
    t = int(d['lastUpdated'])
    if db.execute('select 1 from sampled where feed=? and ts=?',(feed,t)).fetchone():
        return
    if feed.endswith('bazaar'):
        if len(d['products']) < 100:
            raise ValueError('incomplete snapshot')
        for item,p in d['products'].items():
            depth = [[[v['pricePerUnit'],v['amount'],v['orders']] for v in p[side]]
                     for side in ('sell_summary','buy_summary')]
            db.execute('insert or ignore into quote values(?,?,?,?,?)',
                       (t,item,*(s[0][0] if s else None for s in depth),
                        json.dumps(depth,separators=(',',':'))))
            qs = p.get('quick_status') or {}
            if qs:
                db.execute(
                    'insert or ignore into bz_flow values(?,?,?,?,?,?,?,?,?,?)',
                    (
                        t,
                        item,
                        qs.get('sellPrice'),
                        qs.get('buyPrice'),
                        int(qs.get('sellVolume') or 0),
                        int(qs.get('buyVolume') or 0),
                        int(qs.get('sellMovingWeek') or 0),
                        int(qs.get('buyMovingWeek') or 0),
                        int(qs.get('sellOrders') or 0),
                        int(qs.get('buyOrders') or 0),
                    ),
                )
    elif feed.endswith('election'):
        m = d['mayor']
        db.execute('insert or ignore into events values(?,?,?,?)',
                   (t,m['name'],(m.get('minister') or {}).get('name'),json.dumps(m)))
    else:
        for a in d['auctions']:
            if not a.get('buyer') or a['price'] <= 0:
                continue
            try:
                item,count = lot_info(a['item_bytes'])
            except (ValueError,TypeError,KeyError,IndexError,struct.error,OSError,EOFError):
                item,count = 'UNKNOWN',None
            lot = hashlib.sha256(a['auction_id'].encode()).hexdigest()
            db.execute('insert or ignore into auction_sales values(?,?,?,?,?,?)',
                       (lot,a['timestamp'],item,count,a['price'],a['bin']))
    db.execute('insert into sampled values(?,?,?)',(feed,t,int(time.time()*1000)))


def compact(db):
    # Close whole UTC hours only. Preserve the original six research snapshots.
    for table,summary,days,fields,group in [
        ('quote','price_hour',7,'id,count(*),min(bid),avg(bid),max(bid),min(ask),avg(ask),max(ask)','id'),
        ('bz_flow','flow_hour',7,'id,count(*),avg(bid_price),avg(ask_price),avg(bid_vol),avg(ask_vol),max(inst_bought_week),max(inst_sold_week),avg(bid_orders),avg(ask_orders)','id'),
        ('auction_sales','lot_hour',30,'item,bin,count(*),sum(price),sum(units)','item,bin')]:
        latest = db.execute(f'select max(ts) from {table}').fetchone()[0]
        if not latest:
            continue
        cutoff = (latest//HOUR - days*24)*HOUR
        where = 'ts < ?'
        if table in ('quote','bz_flow'):
            where += ' and ts != 1798073886407'
        if table == 'quote':
            where += ' and ts > 1798068706439'
        # A late arrival in an already-rolled bucket cannot be merged safely
        # from rounded averages. Keep that raw row instead of silently deleting it.
        join = " AND ".join(f"s.{col}={table}.{col}" for col in group.split(","))
        where += (f" AND NOT EXISTS (SELECT 1 FROM {summary} s "
                  f"WHERE s.ts={table}.ts/{HOUR}*{HOUR} AND {join})")
        db.execute("CREATE TEMP TABLE IF NOT EXISTS roll_ids(r INTEGER PRIMARY KEY)")
        db.execute("DELETE FROM roll_ids")
        db.execute(f"INSERT INTO roll_ids SELECT rowid FROM {table} WHERE {where}",(cutoff,))
        db.execute(f"""insert into {summary}
            select ts/{HOUR}*{HOUR},{fields} from {table}
            where rowid IN (SELECT r FROM roll_ids) group by 1,{group}""")
        db.execute(f'delete from {table} where rowid IN (SELECT r FROM roll_ids)')


def defer(db,key,delay):
    db.execute('insert or replace into cooldown values(?,?)',(key,time.time()+delay,))


def cycle(db):
    for feed,period in FEEDS.items():
        with db:
            db.execute('begin immediate')
            if db.execute('select 1 from cooldown where feed in (?,?) and until>?',
                          (feed,'*',time.time())).fetchone():
                continue
            defer(db,feed,period)
        try:
            req = Request('https://api.hypixel.net/v2/'+feed,
                          headers={'User-Agent':'ApplePrivateResearch/1.0'})
            with fetch(req,timeout=30) as response:
                d = json.load(response)
                age = re.search(r'max-age=(\d+)',response.headers.get('Cache-Control',''))
                with db:
                    defer(db,feed,max(period,int(age[1]) if age else 0))
                    if response.headers.get('RateLimit-Remaining') == '0':
                        defer(db,'*',max(900,int(response.headers.get('RateLimit-Reset','900'))))
                    ingest(db,feed,d)
            print(feed,d['lastUpdated'],flush=True)
        except Exception as exc:
            h = getattr(exc,'headers',{}) or {}
            retry = h.get('Retry-After','0')
            try:
                wait = int(retry) if retry.isdigit() else parsedate_to_datetime(retry).timestamp()-time.time()
            except (ValueError,TypeError,OverflowError):
                wait = 900
            with db:
                defer(db,'*',max(900,wait))
            print('Paused collection',feed,exc,flush=True)
            break
    with db:
        compact(db)


if __name__ == '__main__':
    db = sqlite3.connect(Path(__file__).with_name('economy.db').as_uri()+'?mode=rw',uri=True,timeout=20)
    setup(db)
    while True:
        cycle(db)
        if sys.argv[1:] != ['watch']:
            break
        time.sleep(30)
