"""Exact mixed-tier search for one level V. Costs exclude XP unless specified."""
from apple import ROOT,Desk,stamp,status,journal,sqlite3,isfinite,argparse

def mixes(weight=16,tier=3):
    if tier==0:
        yield (weight,)
        return
    for count in range(weight//(2**tier)+1):
        for smaller in mixes(weight-count*2**tier,tier-1):
            yield smaller+(count,)

def frontier(d,prefix,seconds=3,setup=30,xp=0):
    ids=[prefix+'_'+str(i) for i in range(1,6)]
    if ids[-1] in d.hot|d.blocked:return []
    gross=d.price({ids[-1]:1},0)
    if not isfinite(gross):return []
    points=[]
    for mix in mixes():
        basket={k:q for k,q in zip(ids,mix) if q}
        if set(basket)&(d.hot|d.blocked):continue
        merges=sum(mix)-1
        spend=d.price(basket,1)+xp*merges
        if not isfinite(spend):continue
        net=gross*d.tax-spend
        active=setup+seconds*merges
        points.append((net*60/active,net,merges,mix,spend))
    return sorted(points,reverse=True)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('prefix',nargs='?',default='ENCHANTMENT_REJUVENATE')
    for key,v in dict(seconds=3.,setup=30.,xp=0.,tax=1.25).items():
        p.add_argument('--'+key,type=float,default=v)
    a=p.parse_args()
    if min(a.seconds,a.xp,a.tax)<0 or a.setup<=0 or a.tax>=100:p.error('Invalid costs')
    db=sqlite3.connect(ROOT/'economy.db')
    blocked=status(journal())
    if any(i.isdigit() for i in blocked):p.error('Review blocked route IDs before using independent book model')
    print('Modeled coins/min     Net   Merges   I II III IV     Spend • fixed setup, no extra order handling')
    for (ts,) in db.execute('select distinct ts from quote order by ts desc limit 12'):
        d=Desk(db,ts,blocked,a.tax)
        seen=set()
        print(stamp(ts))
        for rate,net,n,mix,cost in frontier(d,a.prefix.upper(),a.seconds,a.setup,a.xp):
            if n in seen or net<=0:continue
            seen.add(n)
            print(f'{rate:15,.0f} {net:10,.0f} {n:5}   {str(mix):16} {cost:10,.0f}')
            if len(seen)==3:break
        if not seen:print('No positive covered mix')
