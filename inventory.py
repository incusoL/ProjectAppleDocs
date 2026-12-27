"""Read a local fleet export."""
import csv, json, os, math, pathlib, tempfile

from datetime import datetime, timezone
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parent
CACHE = ROOT / 'fleet_snapshot.json'

def number(value):
    s = value.lower().replace(',','').strip()
    if not s:
        return None
    scale = {'k':1000,'m':1000000,'b':1000000000}.get(s[-1])
    n = float(s[:-1])*scale if scale else float(s)
    if not math.isfinite(n) or n < 0:
        raise ValueError('Expected a nonnegative number')
    return n

def inventory(values):
    header = [str(x).strip().lower() for x in values[0]]
    if not {'slot','purpose','minion_type','tier','hopper_coins_before_collect','days_since_last_collect'} <= set(header):
        raise ValueError('Missing inventory columns')
    rows, warnings, seen = [], [], set()
    for cells in values[1:]:
        r = dict(zip(header,[str(x or '').strip() if x!=0 else '0' for x in cells]+['']*len(header)))
        slot = r.pop('slot')
        if slot.upper().startswith('EXAMPLE') or not any(r.values()):
            continue
        if not slot.isdigit() or int(slot)<1 or int(slot) in seen:
            raise ValueError('Missing or duplicate slot '+slot)
        seen.add(int(slot))
        purpose = r['purpose'].lower()
        if not r['minion_type'] or not r['tier'] or purpose not in ('money','collection'):
            warnings.append(f'Slot {slot} incomplete. Excluded from baseline.')
            continue
        coins = number(r['hopper_coins_before_collect'])
        days = number(r['days_since_last_collect'])
        daily = coins/days if coins is not None and days and purpose=='money' else None
        if purpose=='money' and daily is None:
            warnings.append(f'Slot {slot} has no timed hopper measurement.')
        if 'soulflow' in (r.get('upgrade_1','')+r.get('upgrade_2','')).lower() and r.get('hopper','').lower() not in ('','none','no'):
            warnings.append(f'Slot {slot} risks losing Soulflow on overflow.')
        rows.append(dict(slot=slot,purpose=purpose,host=r['minion_type'],tier=r['tier'],daily=daily,
                         hopper_coins=coins,days=days,setup=r))
    return dict(rows=rows,warnings=warnings)

def sync(source):
    if source == 'sheet':
        raise ValueError('Use a local CSV or JSON file')
    else:
        path=pathlib.Path(source)
        with path.open(encoding='utf-8-sig',newline='') as f:
            export=json.load(f) if path.suffix=='.json' else {}
            values=export['values'] if path.suffix=='.json' else list(csv.reader(f))
    result=inventory(values)
    if source!='sheet' and export.get('profile_observation'):
        result['profile_observation']=export['profile_observation']
    result.update(imported=datetime.now(timezone.utc).isoformat(timespec='seconds'),source='Sheet' if source=='sheet' else 'Export')
    with tempfile.NamedTemporaryFile(mode='w',dir=ROOT,delete=False) as f:
        json.dump(result,f,allow_nan=False)
    pathlib.Path(f.name).replace(CACHE)
    return result

def summary():
    data=json.loads(CACHE.read_text()) if CACHE.exists() else dict(rows=[],warnings=[],imported=None)
    rates=[r['daily'] for r in data['rows'] if r['daily'] is not None]
    cash=[r.get('hopper_coins') for r in data['rows'] if r.get('hopper_coins') is not None]
    return dict(imported=data['imported'],hopper_cash_listed=sum(cash) if cash else None,
                cash_slots=len(cash),profile_observation=data.get('profile_observation'),counts=dict(Counter(r['purpose'] for r in data['rows'])),
                measured=len(rates),hopper_daily=sum(rates)/len(rates) if rates else None,warnings=data['warnings'])

if __name__=='__main__':
    import sys
    if len(sys.argv)>1: sync(sys.argv[1])
    print(json.dumps(summary(),indent=2))
