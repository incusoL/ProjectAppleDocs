"""One public market refresh, using the most recent complete local Apple sync."""
import json, os, subprocess, sys, tempfile, time
from pathlib import Path
from bank_sync import HOME

ENGINE = Path(__file__).resolve().parent / 'museum_engine'

def build():
    from museum_live import snapshot
    inv, museum = snapshot()
    with tempfile.TemporaryDirectory(dir=HOME) as folder:
        work = Path(folder)
        for name in ('neu','vendors'):
            (work/name).write_bytes((ENGINE/name).read_bytes())
        (work/'repo.zip').symlink_to(HOME/'museum6-0526'/'repo.zip')
        for name,data in [('inventory',inv),('museum',museum)]:
            (work/(name+'.json')).write_text(json.dumps(data))
        env = dict(os.environ, PYTHONPATH=str(ENGINE.parent))
        for script in ('scan','inputs','plan','cards'):
            subprocess.run([sys.executable,'-B',str(ENGINE/(script+'.py'))],cwd=work,
                           env=env,check=True,timeout=90,stdout=subprocess.DEVNULL)
        stamp=json.loads((work/'ah').read_text())[0]
        data=json.loads((work/'cards').read_text())
        if not -30 <= time.time()-stamp/1000 <= 150:
            raise ValueError('Stale AH')
        if any(p[2] and p[4]<=time.time()*1000 for route in data[0] for row in route for p in row[3]):
            raise ValueError('Expired BIN')
        audit=''
        try:
            subprocess.run([sys.executable,'-B',str(ENGINE/'deep.py')],cwd=work,
                           env=env,check=True,timeout=45,stdout=subprocess.DEVNULL)
            audit=(work/'audit.txt').read_text()
        except (subprocess.SubprocessError,OSError):
            pass  # The direct planner works without SciPy.
        return dict(audit=audit,stamp=stamp,data=data,report=(work/'Museum6.txt').read_text())

if __name__=='__main__':
    print(json.dumps(build()))
