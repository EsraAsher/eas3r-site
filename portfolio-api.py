"""Private Spotify credentials; public, read-only portfolio data."""
import json
import os
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock, Thread

ROOT = Path(__file__).resolve().parent
TOKEN = ROOT / 'spotify-token.json'
CLIENT = 'fb10bebddbfc4c7f85ad15b6b8195a23'
lock = Lock()
cache = {'data': None}
auth_cache = {'access_token': None, 'until': 0}
top_cache = {'artist': None, 'until': 0}

def spotify(path, access):
    request = urllib.request.Request('https://api.spotify.com/v1/' + path, headers={'Authorization': 'Bearer ' + access})
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response) if response.status != 204 else None

def refresh_data():
        now = time.time()
        if auth_cache['until'] <= now:
            saved = json.loads(TOKEN.read_text(encoding='utf-8'))
            body = urllib.parse.urlencode({'grant_type':'refresh_token', 'refresh_token':saved['refresh_token'], 'client_id':CLIENT}).encode()
            with urllib.request.urlopen(urllib.request.Request('https://accounts.spotify.com/api/token', data=body), timeout=10) as response:
                auth = json.load(response)
            if auth.get('refresh_token'):
                saved['refresh_token'] = auth['refresh_token']
                temp = TOKEN.with_suffix('.tmp')
                temp.write_text(json.dumps(saved), encoding='utf-8')
                os.chmod(temp, 0o600)
                temp.replace(TOKEN)
            auth_cache.update(access_token=auth['access_token'], until=now + max(0, auth.get('expires_in', 3600) - 60))
        access = auth_cache['access_token']
        playing = spotify('me/player/currently-playing', access)
        item = playing.get('item') if playing and playing.get('is_playing') else None
        track = None
        if item and item.get('type') == 'track':
            track = {'title':item.get('name'), 'artist':', '.join(a['name'] for a in item.get('artists', [])), 'url':item.get('external_urls', {}).get('spotify')}
        recent = None
        if not track:
            try:
                history = spotify('me/player/recently-played?limit=1', access)
                entries = history.get('items', []) if history else []
                last = entries[0].get('track') if entries else None
                if last:
                    recent = {'title':last.get('name'), 'artist':', '.join(a['name'] for a in last.get('artists', [])), 'url':last.get('external_urls', {}).get('spotify')}
            except (urllib.error.URLError, TimeoutError) as error:
                if isinstance(error, urllib.error.HTTPError) and error.code in (401, 429):
                    raise
                pass
        with lock:
            cache['data'] = {'playing': track, 'last_played': recent, 'top_artist': top_cache['artist']}
        if top_cache['until'] <= now:
            top = spotify('me/top/artists?time_range=short_term&limit=1', access)
            artists = top.get('items', []) if top else []
            top_cache.update(artist={'name': artists[0]['name'], 'url': artists[0].get('external_urls', {}).get('spotify')} if artists else None, until=time.time() + 3600)
            with lock:
                cache['data']['top_artist'] = top_cache['artist']

def refresh_loop():
    while True:
        delay = 15
        try:
            refresh_data()
        except urllib.error.HTTPError as error:
            if error.code == 401:
                auth_cache['until'] = 0
            if error.code == 429:
                try:
                    delay = max(delay, int(error.headers.get('Retry-After', '15')))
                except ValueError:
                    delay = 60
        except Exception:
            delay = 30
        time.sleep(delay)

class Handler(BaseHTTPRequestHandler):
    def reply(self, status, data):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def counter(self, increment=False):
        with sqlite3.connect(ROOT / 'visitors.sqlite3', timeout=10) as db:
            db.execute('CREATE TABLE IF NOT EXISTS counter (id INTEGER PRIMARY KEY, visits INTEGER NOT NULL)')
            db.execute('INSERT OR IGNORE INTO counter (id, visits) VALUES (1, 97)')
            if increment:
                db.execute('UPDATE counter SET visits = visits + 1 WHERE id = 1')
            return db.execute('SELECT visits FROM counter WHERE id = 1').fetchone()[0]

    def do_OPTIONS(self):
        self.reply(200, {})

    def do_POST(self):
        if self.path != '/visitors':
            self.send_error(404)
            return
        try:
            self.reply(200, {'visits': self.counter(True)})
        except Exception:
            self.reply(503, {'error':'counter unavailable'})

    def do_GET(self):
        if self.path == '/visitors':
            try:
                self.reply(200, {'visits': max(98, self.counter())})
            except Exception:
                self.reply(503, {'error':'counter unavailable'})
            return
        if self.path != '/spotify':
            self.send_error(404)
            return
        with lock:
            data = dict(cache['data']) if cache['data'] is not None else None
        status = 200 if data is not None else 503
        if data is None:
            data = {'error':'spotify temporarily unavailable'}
        self.reply(status, data)
    def log_message(self, format, *args):
        pass

if __name__ == '__main__':
    Thread(target=refresh_loop, daemon=True).start()
    ThreadingHTTPServer(('127.0.0.1', 18765), Handler).serve_forever()
