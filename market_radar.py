"""One-shot research screens over independent local Bazaar books. No orders."""
from math import isfinite
from apple import Desk,stamp,fill


def comparable_books(db,desk):
    times=[row[0] for row in db.execute(
        'SELECT DISTINCT ts FROM quote WHERE ts BETWEEN ? AND ? ORDER BY ts DESC LIMIT 6',
        (desk.ts-1800000,desk.ts))]
    return [desk if t==desk.ts else Desk(db,t,desk.blocked,(1-desk.tax)*100) for t in times]


def margins(d,inputs,out,units):
    if out in d.blocked|d.hot or set(inputs)&(d.blocked|d.hot):
        return
    for item in [*inputs,out]:
        bids,asks=d.books.get(item,[[],[]])
        if not bids or not asks or bids[0][0]>=asks[0][0] or asks[0][0]<1:
            return
    spend=d.price(inputs,1)
    sale=d.price({out:units},0)*d.tax
    fallback=d.price({out:units},0,1)*d.tax
    if not all(isfinite(x) and x>0 for x in [spend,sale,fallback]):
        return
    return dict(cost=round(spend,2),net=round(sale-spend,2),
                stress=round(min(sale*.90,fallback)-spend,2))


def shifts(books):
    """Top increases in executable instant-sale value, excluding single-level spikes."""
    if len(books)<3 or books[0].ts-books[-1].ts<300000:
        return []
    rows=[]
    for key,(bids,asks) in books[0].books.items():
        if not bids or not asks or key in books[0].blocked|books[0].hot:
            continue
        if bids[0][0]<10 or bids[0][0]>=asks[0][0]:
            continue
        n=max(1,int(100000/bids[0][0]))
        values=[]
        raw=[]
        for book in books:
            b,a=book.books.get(key,[[],[]])
            if not b or not a or b[0][0]>=a[0][0] or sum(r[1] for r in b)<n*20:
                break
            v=fill(b[1:],n)
            if not isfinite(v) or v<=0:
                break
            values.append(v)
            raw.append(fill(b,n))
        if len(values)!=len(books):
            continue
        # A new one-unit bid can push a stationary wall into second place.
        # Require both the real and the stressed bid to have actually moved.
        change=min(min(values[:2])/values[-1],min(raw[:2])/raw[-1])-1
        if change>=.10:
            rows.append(dict(item=key,qty=n,gain_pct=round(change*100,1)))
    return sorted(rows,key=lambda r:-r['gain_pct'])[:8]


def radar(db,desk):
    books=comparable_books(db,desk)
    tests=[('Mithril Plate • 18 h',{'REFINED_MITHRIL':5,'REFINED_TITANIUM':1,
             'GOLDEN_PLATE':1,'ENCHANTED_IRON_BLOCK':1},'MITHRIL_PLATE',1),
           ('Golden → Mithril • 6 + 18 h',{'REFINED_MITHRIL':5,'REFINED_TITANIUM':1,
             'ENCHANTED_GOLD_BLOCK':2,'GLACITE_JEWEL':5,'REFINED_DIAMOND':1,
             'ENCHANTED_IRON_BLOCK':1},'MITHRIL_PLATE',1),
           ('Helix salvage',{'HELIX':1},'ESSENCE_FOSSIL',25),
           ('Rejuvenate I → V',{'ENCHANTMENT_REJUVENATE_1':16},'ENCHANTMENT_REJUVENATE_5',1),
           ('Rejuvenate II → V',{'ENCHANTMENT_REJUVENATE_2':8},'ENCHANTMENT_REJUVENATE_5',1)]
    rows=[]
    for label,inputs,out,qty in tests:
        series=[margins(b,inputs,out,qty) for b in books]
        valid=[s for s in series if s]
        rows.append(dict(label=label,available=len(valid),positive=sum(s['stress']>0 for s in valid),
                         latest=series[0] if series else None))
    return dict(since=stamp(books[-1].ts) if books else None,count=len(books),routes=rows,
                moves=shifts(books))
