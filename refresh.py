"""One manual staging cycle. Keep active SQLite files off Drive. No player requests."""
import argparse
import hashlib
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path

from apple import ROOT
from bank_sync import HOME

OUTPUTS=('economy.db','AppleMarket.html','AppleDesk.html','aitl_packet.json','profile_brief.json')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def closed(path):
    if any(Path(str(path)+suffix).exists() for suffix in ('-wal','-shm','-journal')):
        raise RuntimeError(f'Active SQLite files next to {path.name}. Stop and reconcile.')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        if db.execute('pragma integrity_check').fetchall()!=[('ok',)] or db.execute('pragma foreign_key_check').fetchone():
            raise RuntimeError('Database verification failed: '+path.name)


def publish(source,dest,expected):
    """One file at a time. Drive is not a distributed lock."""
    if source.suffix=='.db':
        closed(source)
        closed(dest)
    if digest(dest)!=expected:
        raise RuntimeError('Concurrent edit: '+dest.name)
    with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as handle:
        temp=Path(handle.name)
        with source.open('rb') as src:
            shutil.copyfileobj(src,handle)
        handle.flush()
        os.fsync(handle.fileno())
    try:
        if digest(source)!=digest(temp) or digest(dest)!=expected:
            raise RuntimeError('Source changed or copy conflict: '+dest.name)
        if source.suffix=='.db':
            closed(dest)
        os.replace(temp,dest)
        if digest(dest)!=digest(source):
            raise RuntimeError('Readback mismatch: '+dest.name)
    finally:
        temp.unlink(missing_ok=True)
