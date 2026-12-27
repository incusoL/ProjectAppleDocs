"""Local Museum page. Saved profile and public markets only."""
import json
import os
import time
import webbrowser
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer
from datetime import datetime, timezone

from bank_sync import HOME
from progression import counts

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'Museum6-data.js'


def snapshot():
    inv, museum = json.loads((HOME/"current"/"current.json").read_text())
    if inv['profile'] != 'Apple' or inv['username'].lower() != __import__('player_config').USERNAME.lower():
        raise ValueError('Wrong profile')
    return inv, museum


def publish(inv, museum, catalog=None):
    private = catalog is not None
    catalog = catalog or json.loads((ROOT/'museum_catalog.json').read_text())
    donated = set(museum['donation_keys'])
    for key in list(donated):
        donated.update(catalog['credit'].get(key, []))
    locations = {}
    for item in inv['items']:
        location = item['location']
        if location.startswith(('museum/', 'inventory/backpack_icons')):
            continue
        if item['id'] in catalog['tracked']:
            locations[item['id']] = location
    stock = counts(inv)
    state = dict(at=inv['captured_utc'], xp=sum(catalog['xp'].get(k,0) for k in donated),
                 donated=sorted(donated), locations=locations,
                 stock={k:stock[k] for k in catalog['materials']})
    if private:
        return state
    tmp = DATA.with_suffix(f'.{os.getpid()}.tmp')
    tmp.write_text('window.appleMuseumUpdate('+json.dumps(state)+')')
    tmp.replace(DATA)
    return state


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, value, mime='application/json'):
        self.send_response(code)
        self.send_header('Content-Type', mime)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Frame-Options','DENY')
        self.end_headers()
        self.wfile.write(value)

    def do_GET(self):
        if self.headers.get('Host') != self.server.host:
            return self.reply(403,b'{}')
        if self.path == '/':
            return self.reply(200,(ROOT/'Museum6.html').read_bytes(),'text/html; charset=utf-8')
        if self.path == '/market' and self.headers.get('X-Apple-Market') == '1':
            if time.monotonic() >= self.server.next_market:
                self.server.next_market = time.monotonic()+120
                self.server.market = None
                try:
                    from museum_market import build
                    self.server.market = build()
                except Exception as exc:
                    print('Museum refresh failed',type(exc).__name__)
            if not self.server.market:
                return self.reply(503,b'{}')
            return self.reply(200,json.dumps(self.server.market).encode())
        if self.path == '/state':
            try:
                return self.reply(200,json.dumps(publish(*snapshot(), self.server.market["data"][1] if getattr(self.server,"market",None) else json.loads((ROOT/"museum_catalog.json").read_text()))).encode())
            except (OSError,ValueError,KeyError):
                return self.reply(503,b'{}')
        self.reply(404,b'{}')

    def do_POST(self):
        self.reply(403,b'{}')  # No authenticated dashboard actions.


if __name__ == '__main__':
    os.umask(0o077)
    with HTTPServer(('127.0.0.1',0),Handler) as server:
        server.host = f'127.0.0.1:{server.server_port}'
        server.next_market = server.next_sync = 0
        webbrowser.open('http://'+server.host+'/')
        server.serve_forever()
