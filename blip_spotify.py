"""Spotify for Blip: find songs and start them on the Spotify web player in Blip's player
window, through Spotify's Web API.

Setup, once: you make a free app at developer.spotify.com (any name, redirect URI
REDIRECT, Web API ticked) and give Blip its Client ID. Blip then opens Spotify's own
sign-in and consent page; Blip never sees your password, and there's no client secret
(PKCE). The tokens are kept in blip_spotify.json, which never goes into git or updates.
Starting playback this way needs Spotify Premium.
"""

import base64
import hashlib
import json
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

PORT = 43879
REDIRECT = f"http://127.0.0.1:{PORT}/callback"
SCOPES = ("user-modify-playback-state user-read-playback-state "
          "user-read-currently-playing user-library-read")
DASHBOARD = "https://developer.spotify.com/dashboard"
WEB_PLAYER = "https://open.spotify.com/"
TOKEN_FILE = Path(__file__).with_name("blip_spotify.json")
ACCOUNTS = "https://accounts.spotify.com"
API = "https://api.spotify.com/v1"
SIGN_IN_WAIT = 10 * 60        # seconds the sign-in page has to come back
DEVICE_WAIT = 40              # seconds for the web player to show up as a device
CLIENT_ID = re.compile(r"[0-9a-f]{32}")

DONE_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Blip + Spotify</title>
<meta http-equiv="refresh" content="2;url={next}"></head>
<body style="font:16px Segoe UI,sans-serif;background:#121212;color:#fff;padding:40px">
<h2>{title}</h2><p>{text}</p></body></html>"""


class SpotifyError(Exception):
    pass


class Spotify:
    """Talks to Spotify. Everything here may block: call it off the Tk thread."""

    def __init__(self, log):
        self.log = log
        self.lock = threading.Lock()
        self.data = {}
        try:
            self.data = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        self.server = None

    # -- what we have

    def client_id(self):
        return self.data.get("client_id") or ""

    def connected(self):
        return bool(self.client_id() and self.data.get("refresh_token"))

    def save(self):
        TOKEN_FILE.write_text(json.dumps(self.data), encoding="utf-8")

    def set_client(self, client_id):
        """True if it looks like a Client ID (32 hex characters)."""
        client_id = client_id.strip().lower()
        if not CLIENT_ID.fullmatch(client_id):
            return False
        with self.lock:
            if client_id != self.client_id():
                self.data = {"client_id": client_id}
                self.save()
        return True

    def forget(self):
        with self.lock:
            self.data = {}
            try:
                TOKEN_FILE.unlink()
            except OSError:
                pass

    # -- signing in

    def sign_in(self, events):
        """Start the sign-in: returns the page to open. `events` gets ("connected",)
        or ("error", message) when it comes back (or times out)."""
        verifier = secrets.token_urlsafe(64)[:96]
        challenge = base64.urlsafe_b64encode(
            hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
        state = secrets.token_urlsafe(16)
        url = f"{ACCOUNTS}/authorize?" + urllib.parse.urlencode({
            "client_id": self.client_id(), "response_type": "code",
            "redirect_uri": REDIRECT, "code_challenge_method": "S256",
            "code_challenge": challenge, "state": state, "scope": SCOPES})
        self.listen(state, verifier, events)
        return url

    def listen(self, state, verifier, events):
        """A one-off web server on 127.0.0.1 for Spotify to send the answer back to."""
        self.stop_listening()
        spotify = self

        class Callback(BaseHTTPRequestHandler):
            def do_GET(self):
                parts = urllib.parse.urlsplit(self.path)
                if parts.path != "/callback":
                    self.send_error(404)
                    return
                answer = dict(urllib.parse.parse_qsl(parts.query))
                ok, message = False, answer.get("error") or "no code came back"
                if answer.get("state") != state:
                    message = "the answer didn't match this sign-in"
                elif answer.get("code"):
                    try:
                        spotify.exchange(answer["code"], verifier)
                        ok = True
                    except Exception as error:
                        message = str(error)
                page = DONE_PAGE.format(
                    next=WEB_PLAYER if ok else "about:blank",
                    title="Blip is connected to Spotify" if ok else "That didn't work",
                    text="Opening the Spotify web player… Sign in there too if it asks."
                    if ok else f"Spotify said: {message}. Try again from Blip's Music menu.")
                body = page.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                events.put(("connected",) if ok else ("error", f"Spotify said: {message}"))
                threading.Thread(target=spotify.stop_listening, daemon=True).start()

            def log_message(self, *args):
                pass

        try:
            self.server = HTTPServer(("127.0.0.1", PORT), Callback)
        except OSError as error:
            events.put(("error", f"Port {PORT} is busy, so I can't hear back from Spotify "
                                 f"({error})."))
            return
        server = self.server
        threading.Thread(target=server.serve_forever, daemon=True).start()

        def give_up():
            time.sleep(SIGN_IN_WAIT)
            if self.server is server:
                self.stop_listening()

        threading.Thread(target=give_up, daemon=True).start()

    def stop_listening(self):
        server, self.server = self.server, None
        if server:
            server.shutdown()
            server.server_close()

    def exchange(self, code, verifier):
        reply = self.post_token({"grant_type": "authorization_code", "code": code,
                                 "redirect_uri": REDIRECT, "code_verifier": verifier})
        with self.lock:
            self.take(reply)

    def take(self, reply):
        self.data["access_token"] = reply["access_token"]
        self.data["expires"] = time.time() + int(reply.get("expires_in", 3600)) - 60
        if reply.get("refresh_token"):
            self.data["refresh_token"] = reply["refresh_token"]
        self.save()

    def post_token(self, fields):
        fields = dict(fields, client_id=self.client_id())
        request = urllib.request.Request(
            f"{ACCOUNTS}/api/token", data=urllib.parse.urlencode(fields).encode("ascii"),
            headers={"Content-Type": "application/x-www-form-urlencoded"})
        try:
            with urllib.request.urlopen(request, timeout=15) as reply:
                return json.load(reply)
        except urllib.error.HTTPError as error:
            raise SpotifyError(reason(error)) from None

    def token(self):
        with self.lock:
            if self.data.get("access_token") and time.time() < self.data.get("expires", 0):
                return self.data["access_token"]
            if not self.data.get("refresh_token"):
                raise SpotifyError("not signed in")
            try:
                self.take(self.post_token({"grant_type": "refresh_token",
                                           "refresh_token": self.data["refresh_token"]}))
            except SpotifyError as error:
                if "invalid_grant" in str(error):  # revoked: sign in again
                    self.data.pop("refresh_token", None)
                    self.save()
                raise
            return self.data["access_token"]

    # -- the Web API

    def api(self, method, path, params=None, body=None):
        url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
        data = json.dumps(body).encode("utf-8") if body is not None else None
        if method == "PUT" and data is None:
            data = b""
        request = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {self.token()}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=15) as reply:
                raw = reply.read()
        except urllib.error.HTTPError as error:
            raise SpotifyError(reason(error)) from None
        return json.loads(raw) if raw else None

    def web_player(self):
        """The id of Blip's web player among your Spotify devices, or None."""
        devices = (self.api("GET", "/me/player/devices") or {}).get("devices", [])
        for device in devices:
            if device.get("name", "").startswith("Web Player") and not device.get(
                    "is_restricted"):
                return device["id"]
        return None

    def wait_for_player(self, seconds=DEVICE_WAIT):
        end = time.time() + seconds
        while True:
            device = self.web_player()
            if device or time.time() > end:
                return device
            time.sleep(2)

    def find(self, query):
        """(spotify:track:..., "Title — Artist") for the best match, or None."""
        found = self.api("GET", "/search", {"q": query, "type": "track", "limit": 1})
        items = ((found or {}).get("tracks") or {}).get("items") or []
        if not items:
            return None
        track = items[0]
        artists = ", ".join(a["name"] for a in track.get("artists", []))
        return track["uri"], f"{track['name']} — {artists}"

    def liked(self):
        me = self.api("GET", "/me") or {}
        return f"spotify:user:{me['id']}:collection"

    def play(self, device, uris=None, context=None):
        body = {}
        if uris:
            body["uris"] = uris
        if context:
            body["context_uri"] = context
        self.api("PUT", "/me/player/play", {"device_id": device}, body or None)


def reason(error):
    """A short reason from a Spotify error reply."""
    try:
        detail = json.loads(error.read() or b"{}")
    except ValueError:
        detail = {}
    inner = detail.get("error")
    if isinstance(inner, dict):
        text = inner.get("message") or ""
        if inner.get("reason") == "PREMIUM_REQUIRED":
            text = "this needs Spotify Premium"
    else:
        text = " ".join(filter(None, [inner, detail.get("error_description")]))
    return f"{error.code} {text}".strip()
