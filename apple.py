"""Apple private research console. All amounts in coins, times in UTC."""
import argparse, json, sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from math import ceil, isfinite

ROOT = Path(__file__).resolve().parent
LOG = ROOT / 'field.jsonl'
def stamp(ts):
    return datetime.fromtimestamp(ts/1000,timezone.utc).isoformat(timespec='seconds')

def market_id(item, books):
    # NEU damage values use a hyphen. Only bridge when the BZ variant exists.
    base, sep, suffix=item.rpartition("-")
    alt=base+":"+suffix
    return alt if sep and suffix.isdecimal() and item not in books and alt in books else item

def fill(levels,n):
    total=0
    for price,units,_ in levels:
        take=min(n,units)
        total+=take*price
        n-=take
        if n==0: return total
    return float('inf')

def journal():
    return [json.loads(line) for line in LOG.read_text(encoding='utf8').splitlines() if line]

def append(entry):
    entry['utc']=datetime.now(timezone.utc).isoformat(timespec='seconds')
    with LOG.open('a',encoding='utf8') as f:
        print(json.dumps(entry),file=f)

def status(entries):
    blocked=set()
    for e in entries:
        if e['kind']=='block': blocked.add(e['id'])
        if e['kind']=='resume': blocked.discard(e['id'])
    return blocked

class Desk:
    def __init__(self,db,ts,blocked,tax,methods=('Anvil','Craft','Salvage')):
        self.db=db
        self.ts=ts
        self.books={k:json.loads(v) for k,v in db.execute('select id,depth from quote where ts=?',(ts,))}
        self.npc=dict(db.execute('select item,coins from npc'))
        self.tax=1-tax/100
        if db.execute("select 1 from sqlite_master where name='demand_watch'").fetchone():
            blocked=set(blocked)|{r[0] for r in db.execute("select item from demand_watch where status in ('paused','rejected')")}
        self.blocked=blocked
        self.hot={x[0] for x in db.execute('select item from published where ts between ? and ?',(ts-86400000,ts))}
        self.hot.add('ENCHANTED_INK_PUDDLE')
        self.routes={}
        self.makers=defaultdict(list)
        needs=defaultdict(Counter)
        for i,k,q in db.execute('select * from inputs'):
            needs[i][market_id(k,self.books)]+=int(q)
        for i,m,k,y,g in db.execute('select * from routes'):
            k=market_id(k,self.books)
            self.routes[i]=(m,k,y,g,needs[i])
            if str(i) in blocked or (set(needs[i])|{k}) & (blocked|self.hot):continue
            if m in methods and needs[i] and y>0:
                self.makers[k].append(i)

    def price(self,basket,side,skip=0):
        return sum(fill(self.books.get(k,[[],[]])[side][skip:],n) for k,n in basket.items())

    def exit_value(self,item,qty,allow_npc=True):
        bz=self.price({item:qty},0)
        bz_net=bz*self.tax if isfinite(bz) else -1.0
        npc_val=self.npc.get(item,0.0)*qty if allow_npc else 0.0
        if npc_val>bz_net and npc_val>0:
            return npc_val,'NPC',True
        if isfinite(bz):
            return bz_net,'BZ',True
        return float('-inf'),'NONE',False

    def risk_flags(self,basket,out_item,steps):
        flags=[]
        for k in basket:
            asks=self.books.get(k,[[],[]])[1]
            if asks and asks[0][0]<1.0:
                flags.append(f'DUST_ASK:{k}@{asks[0][0]}')
        bids=self.books.get(out_item,[[],[]])[0]
        if bids:
            top3=sum(x[1] for x in bids[:3])
            if top3>0 and bids[0][1]/top3>0.8 and bids[0][2]==1:
                flags.append('SINGLE_TOP_BID')
        for i,_,_ in steps:
            g=self.routes[i][3] or ''
            if any(w in g for w in ('Requires:','HotM','verify','Verify','h')):
                flags.append('CHECK_GATE')
                break
        return flags

    def paths(self,k,n,depth,seen=frozenset()):
        if k in seen:return
        if seen and k in self.books: yield Counter({k:n}),[]
        if depth<=0:return
        for i in self.makers[k]:
            m,_,y,_,needs=self.routes[i]
            runs=ceil(n/y)
            plans=[(Counter(),[])]
            for item,q in needs.items():
                choices=list(self.paths(item,q*runs,depth-1,seen|{k}))
                plans=[(a+b,c+d) for a,c in plans for b,d in choices]
                plans=sorted(plans,key=lambda p:self.price(p[0],1))[:16]
                if not plans:break
            for a,c in plans:
                yield a,c+[(i,runs,runs*y-n)]

    def scan(self,args):
        rows=[]
        allow_npc=getattr(args,'npc',False)
        for k in list(self.makers):
            if args.item and k!=args.item:continue
            if k not in self.books and not (allow_npc and k in self.npc):continue
            out=Counter({k:args.units})
            gross_net,channel,ok=self.exit_value(k,args.units,allow_npc=allow_npc)
            if not ok:continue
            if channel=='BZ':
                fallback=self.price(out,0,1)
                fallback_net=fallback*self.tax if isfinite(fallback) else 0.0
                stress_rev=min(gross_net*0.9,fallback_net)
            else:
                stress_rev=gross_net
            best=None
            for basket,steps in self.paths(k,args.units,args.depth):
                cost=self.price(basket,1)
                if not 0<cost<=args.budget:continue
                net=gross_net-cost
                stress=stress_rev-cost
                if best is None or net>best[1]:best=(stress,net,k,cost,basket,steps,channel)
            if best and (args.item or best[0]>0):rows.append(best)
        chosen=[]
        bought=Counter()
        from analysis import estimate_active_time, get_provenance
        for stress,net,k,cost,basket,steps,channel in sorted(rows,reverse=True):
            incremental=self.price(bought+basket,1)-self.price(bought,1)
            slip=incremental-cost
            if self.price(bought+basket,1)>args.budget or (not args.item and stress<=slip):continue
            bought.update(basket)
            chosen.append((k,steps))
            flags=self.risk_flags(basket,k,steps)
            active_s,idle_s=estimate_active_time(self,steps,basket)
            cpm=(net-slip)*60.0/active_s if active_s>0 else 0.0
            prov=get_provenance(self.db,k)['status']
            flag_str='  ['+','.join(flags)+']' if flags else ''
            print(f'{k} × {args.units} ({channel}, {prov})   spend {incremental:,.0f}   net {net-slip:+,.0f}   stressed {stress-slip:+,.0f}   ~{active_s:.0f}s ({cpm:,.0f}/min){flag_str}')
            print('  Buy',dict(basket))
            for i,r,left in steps:
                m,p,y,g,_=self.routes[i]
                print(f'  #{i} {m} × {r} → {p}   {g}   excess {left:g}')
            if len(chosen)>=args.limit:break
        if not chosen:print('No covered route within filters. Check depth, exclusions and capital.')
        return chosen

def main():
    from research_models import accessory_paths, composter_screen, gathering_screen, minion_screen
    from analysis import (
        ah_comparables,
        bits_shop_screen,
        book_combines_screen,
        build_review_digest,
        bz_to_ah_screen,
        ensure_route_meta,
        forge_screen,
        forward_validate,
        npc_arbitrage_screen,
        saturation_alerts,
    )
    from demand import (
        build_aitl_packet,
        demand_report,
        ensure_demand_tables,
        watch_add,
        watch_set_status,
    )
    p=argparse.ArgumentParser()
    p.add_argument('action',choices=['scan','show','slug','block','resume','note','trial','brief','publish','gather','minions','accessories','forge','npcarb','ah','validate','saturation','review','import-report','composter','bits','books','bzah','demand','watch','aitl'],default='brief',nargs='?')
    p.add_argument('item',nargs='?',default='',type=str)
    p.add_argument('text',nargs='?',default='')
    for key,default in dict(units=1,depth=3,limit=8,budget=1000000.,tax=1.25,target=100000.,entry=250000.,snapshot=0,qty=5000,mins=5.0,count=1,speed=25.0,upgrade=1000000.,base=30000.,hopper=0.70,unlock=0.0,cap=0.0).items():
        p.add_argument('--'+key,type=type(default),default=default)
    p.add_argument('--methods',default='Anvil,Craft,Salvage')
    p.add_argument('--status',default='')
    p.add_argument('--trigger',default='')
    p.add_argument('--stop',default='')
    p.add_argument('--npc',action='store_true')
    p.add_argument('--hardware',action='store_true')
    p.add_argument('--closed',nargs=4,type=float,metavar=('SPENT','NET_RECEIPTS','ACTIVE_SEC','WAIT_SEC'))
    p.add_argument('--measured', action='store_true')
    p.add_argument('--login-hours', type=float, default=0)
    p.add_argument('--allowance', type=int)
    a=p.parse_args()
    if not (0<=a.tax<100 and 1<=a.depth<=4 and min(a.units,a.limit,a.budget,a.qty,a.mins,a.count)>0 and a.entry>=0 and a.cap>=0 and 0<=a.hopper<=1):p.error('Invalid inputs')
    db=sqlite3.connect(ROOT/'economy.db')
    ensure_route_meta(db)
    ensure_demand_tables(db)
    snapshots=db.execute('select distinct ts from quote order by ts desc').fetchall()
    if not 0<=a.snapshot<len(snapshots):p.error('Snapshot unavailable')
    ts=snapshots[a.snapshot][0]
    entries=journal()
    blocked=status(entries)
    print('APPLE /',stamp(ts),'  research estimates • access and crowding unknown')
    if a.action=='import-report':
        if not a.item:p.error('Provide path to AppleFieldReport.json')
        rpt_path=Path(a.item)
        if not rpt_path.exists():p.error(f'Report file not found: {rpt_path}')
        rpt=json.loads(rpt_path.read_text(encoding='utf8'))
        notes=(rpt.get('notes') or '').strip()
        checked=rpt.get('checked') or []
        summary_parts=[]
        if notes:summary_parts.append(notes)
        if checked:summary_parts.append('Checked: '+', '.join(checked))
        if not summary_parts:return print('Report had no notes or checked items; nothing appended.')
        append(dict(kind='note',id='FIELD_REPORT',text=' | '.join(summary_parts),snapshot=ts,source_snapshot=rpt.get('snapshot','')))
        print('Imported field report into field.jsonl.')
        return
    item_upper=a.item.upper()
    if a.action in ['block','resume','note','trial','publish']:
        if not item_upper or not a.text:p.error('Provide ID and quoted evidence')
        e=dict(kind=a.action,id=item_upper,text=a.text,snapshot=ts)
        if a.action=='trial':
            if not a.closed or not all(isfinite(x) and x>=0 for x in a.closed) or a.closed[2]<=0:p.error('Require closed cash flows and positive active seconds')
            cost,rev,s,w=a.closed
            e.update(spent=cost,receipts=rev,active=s,wait=w,profit=rev-cost)
        if a.action=='publish':
            with db:db.execute('insert or ignore into published values(?,?,?,?)',(ts,a.text,item_upper,0))
        append(e)
        return
    methods=('Anvil','Craft','Salvage','Forge','Fusion','Garden') if a.methods.lower()=='all' else tuple(m.strip() for m in a.methods.split(',') if m.strip())
    desk=Desk(db,ts,blocked,a.tax,methods=methods)
    a.item=item_upper
    if a.action=='brief':
        ev=db.execute('select ts,mayor,minister from events where ts<=? order by ts desc limit 1',(ts,)).fetchone()
        if ev:print(f'Mayor {ev[1]} • Minister {ev[2]} (election snapshot {stamp(ev[0])})')
        pub_cnt=db.execute('select count(*) from published').fetchone()[0]
        print('Blocked',sorted(blocked),'• Published exclusions',pub_cnt)
        totals=defaultdict(Counter)
        for e in entries:
            print(e['utc'],e['kind'],e['id'],e['text'])
            if e['kind']=='trial': totals[e['id']].update({k:e[k] for k in ['profit','active','wait']})
        for k,t in totals.items(): print(k,t,f"{60*t['profit']/t['active']:,.0f} realized coins/active min")
    elif a.action=='scan':desk.scan(a)
    elif a.action=='gather':
        print(f'Gathering screen ({a.qty:,} items in {a.mins:g} min, {a.tax}% tax, BZ vs NPC):')
        for r in gathering_screen(desk,qty=a.qty,mins=a.mins)[:a.limit]:
            rate=f"{r['items_per_sec_1m_hr']:5.1f}/s" if isfinite(r['items_per_sec_1m_hr']) else '   inf'
            print(f"  {r['label']:20} raw {r['raw_coins']:9,.0f}  compact {r['compact_coins']:9,.0f}  best/min {r['coins_per_min']:8,.0f}  5xslip {r['volume_slip_pct']:+5.1f}%  1M/h@{rate}  [{r['best_mode']}]")
    elif a.action=='minions':
        if a.measured:
            from inventory import summary
            baseline=summary()
            if not baseline['measured']:p.error('No timed money slots. Run inventory.py with a completed sheet first.')
            a.base=baseline['hopper_daily']
            a.count=baseline['measured']
            print('Hopper cash only, excludes unsold items. Imported',baseline['imported'])
        print(f"Minion screen ({a.count} slots, +{a.speed:g}% speed, base fleet cost {a.count*a.upgrade+a.unlock:,.0f}, base {a.base:,.0f}/d, hopper {a.hopper*100:.0f}%, hardware={'on' if a.hardware else 'off'}):")
        for r in minion_screen(desk,count=a.count,speed_bonus=a.speed,upgrade_cost=a.upgrade,base_daily=a.base,hopper_rate=a.hopper,unlock_cost=a.unlock,include_hardware=a.hardware):
            pb=f"{r['payback_days']:5.1f}d" if isfinite(r['payback_days']) else '   inf'
            print(f"  {r['setup']:34} {r['slot_daily']:8,.0f}/slot/d  fleet {r['fleet_daily']:9,.0f}/d  gain {r['gain_per_slot']:+8,.0f}  payback {pb}  [{r['exit']}]")
    elif a.action=='accessories':
        from progression import load_brief
        brief=load_brief()
        print('Profile',brief.get('captured','unavailable'),'additional cash at',brief.get('market','unknown'))
        for p_item in brief.get('accessories',[]):
            c_str=f"{p_item['cost']:9,.0f}" if p_item['cost'] is not None else '   AH/var'
            cpm=f"{p_item['cost_per_mp']:7,.0f}/MP" if p_item['cost_per_mp'] is not None else '       —'
            print(f"  [{p_item['effort']:7}] {p_item['name']:36} +{p_item['mp']} MP  cost {c_str}  {cpm}  [{p_item['source']}]")
    elif a.action=='forge':
        print(f'Forge slot-hour screen ({a.tax}% tax, check HotM gate & slot opportunity cost):')
        for r in forge_screen(desk,allow_npc=a.npc,slots=a.count,login_hours=a.login_hours)[:a.limit]:
            print(f"  {r['product']:26} {r['hours']:5.2f}h  spend {r['spend']:10,.0f}  net {r['net']:+10,.0f}  {r['coins_per_slot_hr']:+10,.0f}/slot-h  [{r['gate']}]")
    elif a.action=='npcarb':
        print('NPC arbitrage screen (Bazaar ask strictly below NPC sell value; each alternative uses its own allowance, uncapped unless --allowance supplied):')
        rows=npc_arbitrage_screen(desk,allowance=a.allowance)[:a.limit]
        if not rows:print('  No ask levels currently below NPC sell value.')
        for r in rows:
            print(f"  {r['item']:26} ask {r['top_ask']:7,.1f}  npc {r['npc_value']:7,.1f}  units {r['units_below_npc']:6,}  net {r['net']:+9,.0f}")
    elif a.action=='ah':
        print('Ended Auction House BIN comparables (raw PET lots excluded from averaging):')
        for r in ah_comparables(db,min_lots=2,limit=a.limit):
            if not r['comparable']:print(f"  {r['item']} — uncomparable without rarity/level/skin metadata")
            else:print(f"  {r['item']:26} n={r['lots']:2}  med {r['median']:10,.0f}  p25-p75 {r['p25']:9,.0f}..{r['p75']:9,.0f}")
    elif a.action=='validate':
        print('Forward validation across saved Bazaar snapshots:')
        for r in forward_validate(db,tax_pct=a.tax):
            print(f"  {r['id']:20} n={r['samples']:2}  pos {r['positive_pct']:5.1f}%  med {r['median']:+10,.0f}  min {r['min']:+10,.0f}  latest {r['latest']:+10,.0f}")
    elif a.action=='saturation':
        print('Saturation / ask-spike alerts (ask >= +20% with flat bid):')
        alerts=saturation_alerts(db,limit=a.limit)
        if not alerts:print('  No ask-spike anomalies detected across saved snapshots.')
        for r in alerts:
            print(f"  {r['item']:26} ask {r['ask_prev']:9,.1f} -> {r['ask_now']:9,.1f} ({r['ask_pct']:+5.1f}%)  bid {r['bid_pct']:+5.1f}%  topAskOrders={r['top_ask_orders']}")
    elif a.action=='review':
        rev=build_review_digest(db,desk,entries)
        print(f"Review digest · {rev['generated_utc']}")
        print(f"  Snapshots: {rev['snapshot_range']}")
        print(f"  Mayor: {rev['mayor']}")
        print(f"  Blocked: {rev['blocked']} · Published exclusions: {rev['published_exclusions']}")
        print(f"  Journal entries: {rev['journal_entries']} · Closed trials: {rev['closed_trials']} · Realized: {rev['realized_profit']:+,.0f} ({rev['realized_cpm']:,.0f}/active min)")
        print('  Benchmark stability:')
        for r in rev['validation']:
            print(f"    {r['id']:20} pos {r['positive_pct']:5.1f}%  med {r['median']:+10,.0f}  latest {r['latest']:+10,.0f}")
        print('  Note:',rev['note'])
        print('  Minimal in-game checks requested:')
        for m in rev['min_ingame_requests']:print('   -',m)
    elif a.action=='composter':
        c=composter_screen(desk)
        print('Garden Composter live screen (base 1.67h tank vs maxed 5h tank):')
        print(f"  Cheapest OM (4k):   {c['best_om']:24} {c['best_om_cost_4k']:8,.0f} coins")
        print(f"  Cheapest Fuel (2k): {c['best_fuel']:24} {c['best_fuel_cost_2k']:8,.0f} coins")
        print(f"  Compost exit (net): bid {c['compost_bid_net']:,.0f} · ask {c['compost_ask_net']:,.0f}")
        print(f"  Base (6/h, 1.67h):  {c['base_profit_each']:+,.0f}/ea · {c['base_profit_hr']:+,.0f}/h")
        print(f"  Maxed (63/h, 5h):   {c['max_profit_each']:+,.0f}/ea · {c['max_profit_hr']:+,.0f}/h · {c['max_cycle_5h']:+,.0f} per 5h cycle")
        print('  Top OM options:',[(o['item'],round(o['cost_4k'])) for o in c['om_options'][:4]])
        print('  Fuel options:  ',[(o['item'],round(o['cost_2k'])) for o in c['fuel_options']])
    elif a.action=='bits':
        b=bits_shop_screen(desk)
        print(f"Bits Shop screen (Cookie bid {b['cookie_bid']:,.0f} · ask {b['cookie_ask']:,.0f}):")
        print(f"  Break-even: Fame 1 (4,800b) = {b['breakeven_fame1_4800']:,.1f}/b · Paragon (11,520b) = {b['breakeven_paragon_11520']:,.1f}/b")
        for o in b['options']:
            print(f"  {o['item']:34} {o['bits']:5}b  net {o['net_value']:10,.0f}  {o['coins_per_bit']:7,.1f}/bit  [{o['exit']}]")
        print('  Note:',b['note'])
    elif a.action=='books':
        print('Valid anvil-combinable book screen (T1–T4 -> T5 only; excludes T6->T7 & dust asks):')
        rows=book_combines_screen(desk,min_net=20000.0,limit=a.limit)
        if not rows:print('  No combinable T5 book spreads >= 20k net.')
        for r in rows:
            thin=' [THIN_BID]' if r['thin_bid'] else ''
            print(f"  {r['product']:38} {r['tier_jump']:9} spend {r['spend']:9,.0f}  net {r['net']:+9,.0f} ({r['roi_pct']:5.1f}%)  bidQ={r['bid_qty']:2}  ~{r['cpm']:,.0f}/m{thin}")
    elif a.action=='bzah':
        ev=db.execute('select mayor from events order by ts desc limit 1').fetchone()
        is_derpy=bool(ev and ev[0]=='Derpy')
        print(f"BZ-Craft -> AH-BIN screen (ended BIN median, tiered AH fees, Derpy={is_derpy}):")
        rows=bz_to_ah_screen(desk,min_profit=25000.0,min_roi=15.0,limit=a.limit,derpy=is_derpy)
        if not rows:print('  No BZ->AH crafts matched filters.')
        for r in rows:
            nbt=' [NBT_RISK]' if r['nbt_risk'] else ''
            print(f"  {r['product']:28} n={r['lots']:2}  craft {r['spend']:10,.0f}  medPayout {r['payout']:10,.0f}  net {r['net']:+10,.0f} ({r['roi_pct']:5.1f}%){nbt}")
    elif a.action=='demand':
        rep=demand_report(db,desk,limit=a.limit)
        print(f"Supply & Demand / Hot Items (bz_flow snapshots={rep['flow_snapshots']}):")
        if rep['flow_ts']:print('  Flow UTC:',stamp(rep['flow_ts']),'· prev:',stamp(rep['flow_prev_ts']) if rep['flow_prev_ts'] else 'none')
        print('\n  [Meetable hot demand — direct routes]')
        for r in rep['meetable']:
            rt=r['route']
            print(f"    {r['item']:28} ask {r['top_ask']:10,.0f}  turn {r['daily_turnover']/1e9:5.2f}B/d  D/S {r['ds_ratio']:4.2f}  sup {r['days_supply']:4.2f}d  {rt['method']:7} bid {rt['bid_net']:+9,.0f} / offer {rt['offer_net']:+9,.0f}  [{r['outcome']}]")
        print('\n  [Hot structural deficits — ask>=50k, D/S>=1.2, <=1.5d wall]')
        for r in rep['hot_deficit']:
            print(f"    {r['item']:28} ask {r['top_ask']:10,.0f}  turn {r['daily_turnover']/1e9:5.2f}B/d  D/S {r['ds_ratio']:4.2f}  sup {r['days_supply']:4.2f}d  spr {r['spread_net_pct']:+5.1f}%  [{r['outcome']}]")
        print('\n  [Passive market-make — liquid tight spreads]')
        for r in rep['market_make']:
            print(f"    {r['item']:28} ask {r['top_ask']:10,.0f}  turn {r['daily_turnover']/1e9:5.2f}B/d  D/S {r['ds_ratio']:4.2f}  spr {r['spread_net_pct']:+5.1f}%  bO={r['bid_orders']} aO={r['ask_orders']}")
        print('\n  [Squeeze / shortage watch — <6h sell wall]')
        for r in rep['squeeze_watch']:
            print(f"    {r['item']:28} ask {r['top_ask']:10,.0f}  turn {r['daily_turnover']/1e9:5.2f}B/d  D/S {r['ds_ratio']:4.2f}  wall {r['days_supply']*24:4.1f}h  aO={r['ask_orders']}")
        print('\n  [Saturation traps — supply>=2x demand]')
        for r in rep['saturation_traps']:
            print(f"    {r['item']:28} ask {r['top_ask']:8,.1f}  D/S {r['ds_ratio']:4.2f}  sup {r['days_supply']:5.1f}d  [{r['outcome']}]")
        print('\n  [Sampled AH ended-BIN turnover — PET excluded]')
        for r in rep['ah_hot']:
            print(f"    {r['item']:28} n={r['lots']:2}  sum {r['total_coins']/1e6:7,.1f}M  med {r['median']:10,.0f}")
    elif a.action=='watch':
        if not a.item or a.item=='LIST':
            rep=demand_report(db,desk,limit=a.limit)
            print('AITL Demand Watchlist:')
            for w in rep['watchlist']:
                m=w['metrics']
                mtxt=f"D/S={m['ds_ratio']:.2f} sup={m['days_supply']:.2f}d offer={m['offer_net']:+,.0f}" if (m and m['offer_net'] is not None) else (f"D/S={m['ds_ratio']:.2f} sup={m['days_supply']:.2f}d ask={m['top_ask']:,.0f}" if m else 'no-data')
                print(f"  [{w['signal']:9}] {w['item']:26} ({w['status']:8}) {mtxt}")
                if w['matched']:print('             matched:',', '.join(w['matched']))
                if w['outcome_note']:print('             note:',w['outcome_note'])
        else:
            st=a.status or 'watching'
            if not a.text:p.error('Provide hypothesis or outcome note for watch update')
            if not a.trigger and not a.stop and a.cap==0.0 and watch_set_status(db,a.item,st,a.text):
                print(f'Updated {a.item} -> {st}')
            else:
                watch_add(db,a.item,a.text,status=st,trigger_rule=a.trigger,stop_rule=a.stop,max_capital=a.cap)
                print(f'Saved {a.item} ({st}) in demand_watch')
    elif a.action=='aitl':
        pkt=build_aitl_packet(db,desk,entries,limit=a.limit)
        from progression import load_brief
        from market_radar import radar
        pkt.update(profile_brief=load_brief(),research_radar=radar(db,desk))
        out_path=ROOT/'aitl_packet.json'
        out_path.write_text(json.dumps(pkt,indent=2,allow_nan=False),encoding='utf8')
        fr=pkt['freshness']
        ws=pkt['watchlist_summary']
        print(f"AITL Packet ({pkt['protocol']}) -> {out_path.name}")
        print(f"  Flow UTC: {fr['flow_utc']} (age {fr['flow_age_min']}m, stale={fr['stale']}, snaps={fr['flow_snapshots']}) · Mayor: {fr['mayor']}")
        print(f"  Watchlist: {ws['total']} total · TRIGGERED={ws['triggered']} · STOP_HIT={ws['stop_hit']}")
        print(f"  Unwatched new leads: meetable={[r['item'] for r in pkt['new_candidates']['meetable']]} · deficit={[r['item'] for r in pkt['new_candidates']['hot_deficit']]}")
        print(f"  Next human decision: {pkt['next_human_decision']}")
    elif a.action=='slug':
        if blocked & {'S01','SLUG','COMPOST'} or 'COMPOST' in desk.hot:return print('Held for review')
        cost=desk.price({'COMPOST':8},1)
        if not isfinite(cost):return print('Missing Compost depth')
        print(f'8 Compost {cost:,.1f} • max Common paid for {a.target:,.0f} surplus {450000-cost-a.target:,.1f}')
        print(f'At assumed entry {a.entry:,.0f}, projected {450000-cost-a.entry:+,.1f} before time and displaced Kat use. Verify menus.')
    else:
        k=a.item or 'HELIX'
        for ts_row,bid,ask,b in db.execute('select ts,bid,ask,depth from quote where id=? and ts<=? order by ts desc limit 24',(k,ts)):
            print(stamp(ts_row),'bid',bid,'ask',ask,'top bid share / orders',end=' ')
            levels=json.loads(b)[0]
            print((round(levels[0][1]/sum(x[1] for x in levels),3),levels[0][2]) if levels else '—')
        if k in desk.npc:print('NPC sell value:',desk.npc[k])
        ah=db.execute('select bin,count(*),min(price),max(price) from auction_sales where item=? group by bin',(k,)).fetchall()
        for b_flag,cnt,lo,hi in ah:print(f"Ended AH ({'BIN' if b_flag else 'Auction'}): {cnt} lots, {lo:,}..{hi:,}")
        for i,(m,out,y,g,needs) in desk.routes.items():
            if out==k or k in needs:print(i,m,dict(needs),'→',y,out,g)
if __name__=='__main__':main()
