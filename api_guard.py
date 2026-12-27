"""Small shared per-Mac request ledger. No credentials, requests or bodies on disk."""
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler

LEDGER = Path.home() / "Library/Application Support/ProjectApple/request_counts.sqlite3"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def reserve(path, now, pause=0):
    path.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS recent(ts REAL)')
        db.execute('CREATE TABLE IF NOT EXISTS cooldown(until REAL)')
        db.execute('DELETE FROM recent WHERE ts<=?',(now-300,))
        db.execute('DELETE FROM cooldown WHERE until<=?',(now,))
        if pause:
            db.execute('INSERT INTO cooldown VALUES (?)',(now+pause,))
            return
        if db.execute('SELECT 1 FROM cooldown').fetchone():
            raise RuntimeError("Hypixel cooldown active")
        if db.execute('SELECT count(*) FROM recent').fetchone()[0] >= 240:
            raise RuntimeError("Local five-minute request budget reached")
        db.execute('INSERT INTO recent VALUES (?)',(now,))


def fetch(req,timeout=25):
    url = urlsplit(req.full_url)
    if url.scheme!='https' or url.netloc!='api.hypixel.net':
        raise ValueError("Only official Hypixel HTTPS supported")
    reserve(LEDGER,time.time())
    try:
        response=build_opener(NoRedirect()).open(req,timeout=timeout)
    except HTTPError as exc:
        if exc.code==429 or exc.code>=500:
            retry=exc.headers.get('Retry-After','')
            reserve(LEDGER,time.time(),max(900,int(retry) if retry.isdigit() else 0))
        raise
    if response.headers.get('RateLimit-Remaining')=='0':
        reset=response.headers.get('RateLimit-Reset','')
        reserve(LEDGER,time.time(),max(300,int(reset) if reset.isdigit() else 0))
    return response
