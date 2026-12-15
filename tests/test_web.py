"""The web page: password, content of the status, and no markup from the network."""
import base64
import json
import os
import sys
import unittest
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "bridge"))

from radio import Radio  # noqa: E402
from router import Router  # noqa: E402
from settings import Settings  # noqa: E402
from status import Status  # noqa: E402
from web import WebServer, password_ok  # noqa: E402
from web_page import PAGE  # noqa: E402


class FakeRadio(Radio):
    name = "meshtastic"

    dms = []

    def connected(self):
        return True

    def transmit(self, text):
        return True

    def send_dm(self, to, text):
        if to != "!known":
            raise ValueError("unknown node")
        self.dms.append((to, text))


class FakeLxmf:
    def send_dm(self, address, text):
        raise ValueError("not a subscriber of this bridge")

    def send(self, text):
        return 0   # the number of recipients

    def info(self):
        return {"address": "a" * 32, "name": "t", "subscribers": [], "operators": 0, "blocked": 0,
                "allowed": 0, "max_subscribers": 50, "announce_interval": 600, "last_announce": None}


class WebTest(unittest.TestCase):
    def setUp(self):
        self.router = Router()
        radio = FakeRadio(1, self.router.receive, self.router.guard)
        radio.channel_name = "jalasetu"
        self.router.sides = {"meshtastic": radio, "lxmf": FakeLxmf()}
        self.status = Status(Settings(env={}), self.router, [radio], FakeLxmf())
        self.server = WebServer(self.status.snapshot, "127.0.0.1", 0, "secret", self.router.send_web, self.router.send_dm)
        self.server.start()
        self.base = f"http://127.0.0.1:{self.server._server.server_address[1]}"

    def tearDown(self):
        self.server.stop()

    def get(self, path, password=None):
        request = urllib.request.Request(self.base + path)
        if password is not None:
            request.add_header("Authorization", "Basic " + base64.b64encode(f"x:{password}".encode()).decode())
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, response.read().decode()
        except urllib.error.HTTPError as error:
            return error.code, ""

    def post(self, data, password="secret", kind="application/json", origin=None, path="/api/send"):
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        request = urllib.request.Request(self.base + path, data=body, method="POST")
        request.add_header("Content-Type", kind)
        if password is not None:
            request.add_header("Authorization", "Basic " + base64.b64encode(f"x:{password}".encode()).decode())
        if origin:
            request.add_header("Origin", origin)
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            raw = error.read()
            return error.code, (json.loads(raw) if raw[:1] == b"{" else None)

    def test_send_needs_password(self):
        self.assertEqual(self.post({"target": "all", "text": "hi"}, password=None)[0], 401)
        self.assertEqual(self.post({"target": "all", "text": "hi"}, password="wrong")[0], 401)

    def test_send_to_all_sides(self):
        code, answer = self.post({"target": "all", "text": "  hello   there \n"})
        self.assertEqual(code, 200)
        self.assertEqual(answer["sent"], {"meshtastic": True, "lxmf": 0})
        newest = self.router.recent()[-1]
        self.assertEqual((newest["from"], newest["text"]), ("web", "hello there"))
        self.assertEqual(self.router.sides["meshtastic"]._queue.get_nowait(), "[WEB] hello there")

    def test_direct_message(self):
        FakeRadio.dms = []
        code, answer = self.post({"network": "meshtastic", "to": "!known", "text": "psst"}, path="/api/dm")
        self.assertEqual((code, answer["ok"]), (200, True))
        self.assertEqual(FakeRadio.dms, [("!known", "psst")])
        newest = self.router.recent()[-1]
        self.assertEqual((newest["from"], newest["text"]), ("web", "psst"))
        self.assertNotIn("[WEB]", newest["text"])   # a private message is not tagged

    def test_direct_message_refusals(self):
        dm = lambda **kw: self.post({"network": "meshtastic", "to": "!known", "text": "x", **kw}, path="/api/dm")
        self.assertEqual(self.post({"network": "meshtastic", "to": "!other", "text": "x"}, path="/api/dm")[0], 400)
        self.assertEqual(self.post({"network": "lxmf", "to": "ab" * 16, "text": "x"}, path="/api/dm")[0], 400)
        self.assertEqual(self.post({"network": "meshcore", "to": "!known", "text": "x"}, path="/api/dm")[0], 400)
        self.assertEqual(dm(network="nowhere")[0], 400)
        self.assertEqual(dm(to="x" * 81)[0], 400)
        self.assertEqual(dm(to=5)[0], 400)
        self.assertEqual(self.post({"network": "meshtastic", "to": "!known", "text": "x"}, path="/api/dm",
                                   password=None)[0], 401)
        self.assertEqual(self.post({"network": "meshtastic", "to": "!known", "text": "x"}, path="/api/dm",
                                   origin="http://evil.example")[0], 403)

    def test_send_refuses_bad_requests(self):
        self.assertEqual(self.post({"target": "meshcore", "text": "x"})[0], 400)   # not set up here
        self.assertEqual(self.post({"target": "nowhere", "text": "x"})[0], 400)
        self.assertEqual(self.post({"target": "all", "text": "x" * 201})[0], 400)
        self.assertEqual(self.post({"target": "all", "text": "   "})[0], 400)
        self.assertEqual(self.post(b"not json")[0], 400)

    def test_send_refuses_other_websites(self):
        data = {"target": "all", "text": "x"}
        self.assertEqual(self.post(data, kind="application/x-www-form-urlencoded")[0], 403)
        self.assertEqual(self.post(data, origin="http://evil.example")[0], 403)
        host = self.base.split("//")[1]
        self.assertEqual(self.post(data, origin=self.base)[0], 200)
        self.assertEqual(host, urllib.parse.urlsplit(self.base).netloc)

    def test_send_is_limited(self):
        codes = [self.post({"target": "all", "text": str(i)})[0] for i in range(12)]
        self.assertEqual(codes[:10], [200] * 10)
        self.assertEqual(codes[10:], [429, 429])

    def test_password_is_required(self):
        self.assertEqual(self.get("/")[0], 401)
        self.assertEqual(self.get("/api/status")[0], 401)
        self.assertEqual(self.get("/api/status", "wrong")[0], 401)

    def test_page_and_status_with_password(self):
        code, body = self.get("/", "secret")
        self.assertEqual(code, 200)
        self.assertIn("Jalasetu", body)
        code, body = self.get("/api/status", "secret")
        data = json.loads(body)
        self.assertEqual(code, 200)
        for key in ("bridge", "radios", "lxmf", "reticulum", "traffic", "system", "versions"):
            self.assertIn(key, data)
        self.assertTrue(data["radios"]["meshtastic"]["connected"])

    def test_unknown_path(self):
        self.assertEqual(self.get("/etc/passwd", "secret")[0], 404)

    def test_traffic_is_shown_newest_first(self):
        self.router.route("meshcore", "jalasetu", "<b>Eve</b>", "first")
        self.router.route("meshcore", "jalasetu", "Bob", "second")
        recent = json.loads(self.get("/api/status", "secret")[1])["traffic"]
        self.assertEqual([m["text"] for m in recent["recent"]], ["second", "first"])
        self.assertEqual(recent["counts"]["meshcore"], 2)

    def test_page_never_builds_markup_from_data(self):
        for forbidden in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
            self.assertNotIn(forbidden, PAGE)

    def test_password_check(self):
        good = "Basic " + base64.b64encode(b"u:pw").decode()
        self.assertTrue(password_ok(good, "pw"))
        self.assertFalse(password_ok(good, "other"))
        self.assertFalse(password_ok(None, "pw"))
        self.assertFalse(password_ok("Basic !!!", "pw"))
        self.assertFalse(password_ok("Bearer abc", "pw"))


if __name__ == "__main__":
    unittest.main()
