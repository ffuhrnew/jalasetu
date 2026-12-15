"""The web page of the bridge, behind a password.

It shows what is going on and has one form to send a message to the channels of
the bridge. Nothing else can be changed from it. The password is checked with HTTP Basic authentication, so every browser asks for
it without any script. Note that Basic sends it unencrypted: use the page in
your own network, not across the internet.
"""
import base64
import collections
import hmac
import json
import logging
import threading
import time
from urllib.parse import urlsplit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from web_page import PAGE

log = logging.getLogger("web")

# the page runs one script of its own and loads nothing from anywhere else
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                               "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


def password_ok(header, password):
    """Check an 'Authorization: Basic ...' header. The user name does not matter."""
    try:
        kind, _, encoded = (header or "").partition(" ")
        if kind.lower() != "basic":
            return False
        given = base64.b64decode(encoded, validate=True).decode("utf-8").partition(":")[2]
    except ValueError:
        return False
    return hmac.compare_digest(given.encode("utf-8"), password.encode("utf-8"))


MAX_TEXT = 200      # characters of one message from the page
MAX_BODY = 2048     # bytes of a request
SEND_LIMIT = (10, 60)   # at most 10 messages per 60 seconds: airtime is shared and limited
TARGETS = ("meshtastic", "meshcore", "lxmf", "all")
NETWORKS = ("meshtastic", "meshcore", "lxmf")


class Limiter:
    """Allow at most `count` events per `seconds`."""

    def __init__(self, count, seconds, clock=time.monotonic):
        self._count, self._seconds, self._clock = count, seconds, clock
        self._events = collections.deque()
        self._lock = threading.Lock()

    def allow(self):
        now = self._clock()
        with self._lock:
            while self._events and now - self._events[0] > self._seconds:
                self._events.popleft()
            if len(self._events) >= self._count:
                return False
            self._events.append(now)
            return True


def same_origin(headers):
    """A browser adds 'Origin' to requests sent by scripts. If it is there it must be this page;
    otherwise another website could send in the name of a logged-in browser."""
    origin = headers.get("Origin")
    return origin is None or urlsplit(origin).netloc == headers.get("Host")


def make_handler(snapshot, password, send=None, send_dm=None):
    limiter = Limiter(*SEND_LIMIT)

    class Handler(BaseHTTPRequestHandler):
        server_version = "jalasetu"
        timeout = 10  # a client that stalls must not hold a thread for ever

        def log_message(self, fmt, *args):
            log.debug(fmt, *args)

        def _send(self, code, body, kind="text/plain; charset=utf-8", extra=()):
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            for key, value in (*HEADERS.items(), *extra):
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if not password_ok(self.headers.get("Authorization"), password):
                time.sleep(1)  # slows down guessing
                return self._send(401, "Password needed", extra=[("WWW-Authenticate", 'Basic realm="jalasetu"')])
            path = self.path.split("?", 1)[0]
            if path == "/":
                return self._send(200, PAGE, "text/html; charset=utf-8")
            if path == "/api/status":
                try:
                    return self._send(200, json.dumps(snapshot()), "application/json")
                except Exception:
                    log.exception("could not collect the status")
                    return self._send(500, "error")
            self._send(404, "Not found")

        def do_POST(self):
            if not password_ok(self.headers.get("Authorization"), password):
                time.sleep(1)
                return self._send(401, "Password needed", extra=[("WWW-Authenticate", 'Basic realm="jalasetu"')])
            path = self.path.split("?", 1)[0]
            if not ((path == "/api/send" and send) or (path == "/api/dm" and send_dm)):
                return self._send(404, "Not found")
            # JSON from a script only: a plain form from another website cannot send this
            if not same_origin(self.headers) or \
                    (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
                return self._send(403, "not allowed")
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if not 0 < length <= MAX_BODY:
                    raise ValueError("size")
                body = json.loads(self.rfile.read(length))
                text = " ".join(str(body["text"]).split())
                if not 0 < len(text) <= MAX_TEXT:
                    raise ValueError("text")
                if path == "/api/send":
                    target = body["target"]
                    if target not in TARGETS:
                        raise ValueError("target")
                else:
                    network, to = body["network"], body["to"]
                    if network not in NETWORKS or not isinstance(to, str) or not 0 < len(to) <= 80:
                        raise ValueError("destination")
            except (ValueError, KeyError, TypeError):
                return self._reply(400, {"ok": False, "error": f"text 1-{MAX_TEXT} characters; target one of "
                                                              f"{', '.join(TARGETS)}, or network and to for a DM"})
            if not limiter.allow():
                return self._reply(429, {"ok": False, "error": "too many messages, wait a minute"})
            try:
                if path == "/api/dm":
                    send_dm(network, to, text)
                    return self._reply(200, {"ok": True})
                self._reply(200, {"ok": True, "sent": send(target, text)})
            except ValueError as error:
                self._reply(400, {"ok": False, "error": str(error)})
            except Exception:
                log.exception("could not send")
                self._reply(500, {"ok": False, "error": "error"})

        def _reply(self, code, data):
            self._send(code, json.dumps(data), "application/json")

    return Handler


class WebServer:
    def __init__(self, snapshot, host, port, password, send=None, send_dm=None):
        class Server(ThreadingHTTPServer):
            daemon_threads = True
        self._server = Server((host, port), make_handler(snapshot, password, send, send_dm))
        self._host, self._port = host, port

    def start(self):
        threading.Thread(target=self._server.serve_forever, daemon=True, name="web").start()
        log.info("web page on %s:%s", self._host, self._port)

    def stop(self):
        self._server.shutdown()
        self._server.server_close()
