"""Local report for oddities.py. No raw profile or credentials in output."""
from datetime import datetime,timezone
from html import escape
import json
from urllib.parse import quote

def publish(data,folder,items,root):
    def name(k):return escape(items.get(k,{}).get('name',k.replace('_',' ').title()))
    def bag(b):return ' · '.join(f'{v:,} × {name(k)}' for k,v in b.items()) or 'None'
    def key(x):return (x['out'],x['kind'],x['exit'],tuple(sorted(x['inputs'].items())))
    history=[]
    for file in sorted(folder.glob('*.json'))[-6:]:
        old=json.loads(file.read_text())
        if 0<=data['ts']-old['ts']<=1800000:
            history.append({key(x):{q['batch'] for q in x['lots']} for x in old['rows']})
    groups={k:[] for k in ('Craft bench','Forge','Merchants','Salvage and NPC','Gates and events')}
    seen=set()
    for r in data['rows']:
        k=r['out'];kind=r['kind'];status=r['status']
        group='Gates and events'
        if status=='collection met':group='Craft bench'
        elif kind.startswith('Forge') and not status.startswith('requires'):group='Forge'
        elif kind.endswith('_NPC') and not status.startswith(('blocked','seasonal')):group='Merchants'
        elif 'NPC cap' in status or kind=='Salvage':group='Salvage and NPC'
        if (k,group,r['exit']) in seen:continue
        seen.add((k,group,r['exit']))
        title=name(k)
        method=escape(kind.replace('_NPC','').replace('_',' ').title())
        hits=sum(r['batch'] in x.get(key(r),set()) for x in history)
        caption=f"{method} → {r['exit']} · {hits}/{len(history)} positive scans"
        stress=r['stress']
        stresslabel='insufficient depth' if stress is None else f'{stress:+,.0f}'
        cls='good' if stress and stress>0 else 'warn'
        detail=''
        for q in r['lots']:
            steps=' → '.join(f'{v*q["batch"]:,} × {name(j)}' for j,v,_ in r['steps'])
            detail+=f"""<details><summary>{q['output']:,} out · {q['spend']:,.0f} cash</summary>
            <p>Need {bag(q['need'])}</p><p>Held {bag(q['held'])}</p><p>{steps}</p>
            <p>After tax {q['sale']:,.0f} · Net with stock at bid value {q['adjusted']:+,.0f} · Repeat {q['net']:+,.0f}</p></details>"""
        groups[group].append(f"""<article><header><img loading=lazy width=52 height=52 alt="" onerror="this.hidden=true" src="https://sky.coflnet.com/static/icon/{quote(k,safe='')}/vanilla"><div><small>{caption}</small><h3>{title}</h3></div></header>
        <div class=inside><small>{escape(status)} · {r['output']:,} out</small><h2>+{r['net']:,.0f}</h2>Repeat profit · {r['replacement']:,.0f} input<p class={cls}>Stress {stresslabel}</p><p>Per run · {bag(r['inputs'])}</p>{detail}</div></article>""")
    stamp=datetime.fromtimestamp(data['ts']/1000,timezone.utc).strftime('%b %d · %H:%M:%S UTC')
    html="""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Oddities · Project Apple</title>
<style>body{background:#0c1019;color:#edf2ff;font:15px/1.5 system-ui;margin:4% auto;padding:0 5%;max-width:1180px}a,.good,h2{color:#73ebc3}a{text-decoration:none;margin-right:14px}h1{font-size:clamp(38px,6vw,74px);letter-spacing:-.055em;margin:22px 0 0}section{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(330px,100%),1fr));gap:16px;align-items:start}article{background:#151c29;border-radius:17px;overflow:hidden;border:1px solid #29364b}header{background:linear-gradient(105deg,#402454,#151c29);display:flex;gap:16px;align-items:center;padding:22px}article:nth-child(3n+2) header{background:linear-gradient(110deg,#164640,#151c29)}article:nth-child(3n) header{background:linear-gradient(110deg,#533023,#151c29)}small,p{color:#acbad0}h2,h3{margin:0}h2{font-size:26px}summary{cursor:pointer;padding:9px 0}details{border-top:1px solid #30384c}.inside{padding:18px}.warn{color:#ffbd73}img{image-rendering:pixelated}</style><a href=AppleDesk.html>← AppleDesk</a><h1>Oddities</h1>"""
    html+=f"""<p>{stamp} · {escape(data['mayor'])} · Profile {escape(data['profile'])}</p>
    <b class=warn id=age>Snapshot only. Run Oddities.command to reprice.</b>
    <p>Independent alternatives. Never combine baskets without recounting stock. Repeat profit charges all inputs at asks and 1.25% Bazaar sale tax. Stress skips the first level on both sides and caps Bazaar proceeds at 95%. Time, travel and XP excluded. NPC caps, stock and unlocks require confirmation. Scan history covers up to six snapshots over 30 minutes.</p>"""
    free=max(0,(data['combat']['purse'] or 0)-25_000_000-8_000_000)
    html+=f'<p>Cash after planned bank and combat reserves · {free:,.0f} coins. Excludes auction proceeds. 20 enchanted gold blocks held back.</p>'
    html+=' '.join(f'<a href="#g{i}">{g}</a>' for i,g in enumerate(groups))
    for i,(g,cards) in enumerate(groups.items()):
        html+=f'<h2 id=g{i} style="margin:36px 0 14px">{g}</h2><section>'+''.join(cards)+'</section>'
    dest=root/'Oddities.html';tmp=dest.with_suffix('.html.tmp');tmp.write_text(html,encoding='utf8');tmp.replace(dest)
