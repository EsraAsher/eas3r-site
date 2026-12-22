"""One-time Spotify PKCE authorization. Tokens are saved outside this repository."""
import base64
import hashlib
import json
import os
import secrets
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

CLIENT_ID = 'fb10bebddbfc4c7f85ad15b6b8195a23'
REDIRECT = 'http://127.0.0.1:8765/callback'
verifier = secrets.token_urlsafe(64)
challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
state = secrets.token_urlsafe(24)
params = urllib.parse.urlencode({'client_id': CLIENT_ID, 'response_type': 'code', 'redirect_uri': REDIRECT, 'scope': 'user-read-currently-playing user-read-playback-state user-top-read user-read-recently-played', 'state': state, 'code_challenge_method': 'S256', 'code_challenge': challenge})

class Callback(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        query = urllib.parse.parse_qs(parsed.query)
        if parsed.path != '/callback' or query.get('state', [''])[0] != state or not query.get('code'):
            self.send_error(400)
            return
        body = urllib.parse.urlencode({'client_id': CLIENT_ID, 'grant_type': 'authorization_code', 'code': query['code'][0], 'redirect_uri': REDIRECT, 'code_verifier': verifier}).encode()
        try:
            with urllib.request.urlopen(urllib.request.Request('https://accounts.spotify.com/api/token', data=body), timeout=15) as response:
                token = json.load(response)
            dest = Path(os.environ['USERPROFILE']) / '.eas3r-spotify-token.json'
            dest.write_text(json.dumps(token), encoding='utf-8')
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'Connected. You can close this tab.')
            self.server.connected = True
        except Exception:
            self.send_error(500, 'Token exchange failed')
    def log_message(self, format, *args):
        pass

server = HTTPServer(('127.0.0.1', 8765), Callback)
server.connected = False
server.timeout = 600
webbrowser.open('https://accounts.spotify.com/authorize?' + params)
while not server.connected:
    server.handle_request()
