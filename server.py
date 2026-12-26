"""Web server. On your own computer: python3 server.py, then open http://localhost:4173

Online it is set up with environment variables (see README.md):
  HOST      address to listen on (default 127.0.0.1, this computer only)
  PORT      default 4173
  PASSWORD  asked from every visitor; required when HOST is not this computer
  PROXY     set to 1 only when every request comes through your own web proxy (Caddy here)
  SOURCES   kilid,divar or only kilid
"""
import base64
import hmac
import json
import os
import sys
import threading
import time
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from khaneh.search import MAX_RATE, MIN_RATE, SOURCES, run_search

HOST, PORT = os.environ.get("HOST", "127.0.0.1"), int(os.environ.get("PORT", 4173))
PASSWORD = os.environ.get("PASSWORD", "")
ONLINE, PROXY = HOST not in ("127.0.0.1", "localhost", "::1"), os.environ.get("PROXY") == "1"
AVAILABLE = [s for s in SOURCES if s in os.environ.get("SOURCES", ",".join(SOURCES)).split(",")]
PUBLIC = Path(__file__).with_name("public")
FILES = {"/": ("index.html", "text/html; charset=utf-8"), "/logo.svg": ("logo.svg", "image/svg+xml"),
         "/Vazirmatn.woff2": ("Vazirmatn.woff2", "font/woff2")}
PER_VISITOR, EVERYONE, WRONG_PASSWORDS = 12, 40, 10  # per minute


class Limiter:
    """Counts events in the last minute for each key."""

    def __init__(self):
        self.times, self.lock = defaultdict(deque), threading.Lock()

    def recent(self, key):
        times, now = self.times[key], time.monotonic()
        while times and now - times[0] > 60:
            times.popleft()
        return times

    def full(self, key, limit):
        with self.lock:
            full = len(self.recent(key)) >= limit
            if not self.times[key]:
                del self.times[key]
            return full

    def add(self, key):
        with self.lock:
            self.recent(key).append(time.monotonic())


searches, failures, busy = Limiter(), Limiter(), threading.BoundedSemaphore(6)


class Handler(BaseHTTPRequestHandler):
    timeout = 20  # a silent connection cannot hold a thread forever
    server_version, sys_version = "khaneh", ""

    def reply(self, code, kind, body, **headers):
        body = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        for name, value in {"Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow",
                            "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer", **headers}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def json(self, code, data):
        self.reply(code, "application/json; charset=utf-8", json.dumps(data, ensure_ascii=False))

    def visitor(self):
        # Our proxy adds the real address at the end; without a proxy this header could be faked, so it is ignored.
        forwarded = self.headers.get("X-Forwarded-For") if PROXY else None
        return forwarded.split(",")[-1].strip() if forwarded else self.client_address[0]

    def allowed(self):
        if not PASSWORD:
            return True
        try:
            scheme, _, code = self.headers.get("Authorization", "").partition(" ")
            given = base64.b64decode(code).partition(b":")[2] if scheme.lower() == "basic" else None
        except ValueError:
            given = None
        who = self.visitor()
        if failures.full(who, WRONG_PASSWORDS):
            self.reply(429, "text/plain; charset=utf-8", "Too many attempts. Try again in a minute.")
            return False
        if given is not None and hmac.compare_digest(given, PASSWORD.encode()):
            return True
        if given is not None:
            failures.add(who)
        self.reply(401, "text/plain; charset=utf-8", "Password required", **{"WWW-Authenticate": 'Basic realm="Torob Khaneh", charset="UTF-8"'})
        return False

    def do_GET(self):
        if not self.allowed():
            return
        url = urlsplit(self.path)
        if url.path in FILES:
            name, kind = FILES[url.path]
            return self.reply(200, kind, (PUBLIC / name).read_bytes())
        if url.path != "/api/search":
            return self.reply(404, "text/plain", "Not found")
        given = {name: values[0] for name, values in parse_qs(url.query).items()}
        text = given.get("q", "")[:200].strip()
        sources = [s for s in AVAILABLE if s in given.get("sources", ",".join(AVAILABLE)).split(",")]
        if not text or not sources:
            return self.json(400, {"error": "sources" if text else "empty"})
        if ONLINE:
            who = self.visitor()
            if searches.full(who, PER_VISITOR) or searches.full("everyone", EVERYONE):
                return self.json(429, {"error": "busy"})
            searches.add(who)
            searches.add("everyone")
        try:
            rate = min(MAX_RATE, max(MIN_RATE, float(given.get("rate", 0.03))))
        except ValueError:
            rate = 0.03
        if not busy.acquire(timeout=10):
            return self.json(429, {"error": "busy"})
        try:
            data = run_search(text, rate, "buy" if given.get("deal") == "buy" else "rent", given.get("force") == "1", sources)
        except Exception as error:
            print(repr(error), file=sys.stderr, flush=True)
            return self.json(502, {"error": "source"})
        finally:
            busy.release()
        self.json(200, {**data, "available": AVAILABLE})

    def log_message(self, *args):
        pass  # searches and visitors are not recorded


if __name__ == "__main__":
    if ONLINE and len(PASSWORD) < 10:
        sys.exit("Online mode needs a PASSWORD of at least 10 characters.")
    if not AVAILABLE:
        sys.exit("SOURCES must contain kilid, divar, or both.")
    print(f"http://localhost:{PORT} sources: {', '.join(AVAILABLE)}", flush=True)
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True
    server.serve_forever()
