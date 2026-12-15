"""The web page of the bridge: read only, behind a password.

It shows what is going on; nothing can be changed or sent from it. The
password is checked with HTTP Basic authentication, so every browser asks for
it without any script. Note that Basic sends it unencrypted: use the page in
your own network, not across the internet.
"""
import base64
import hmac
import json
import logging
import threading
import time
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


def make_handler(snapshot, password):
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

    return Handler


class WebServer:
    def __init__(self, snapshot, host, port, password):
        class Server(ThreadingHTTPServer):
            daemon_threads = True
        self._server = Server((host, port), make_handler(snapshot, password))
        self._host, self._port = host, port

    def start(self):
        threading.Thread(target=self._server.serve_forever, daemon=True, name="web").start()
        log.info("web page on %s:%s", self._host, self._port)

    def stop(self):
        self._server.shutdown()
