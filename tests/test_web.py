"""The web page: password, content of the status, and no markup from the network."""
import base64
import json
import os
import sys
import unittest
import urllib.error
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

    def connected(self):
        return True

    def transmit(self, text):
        return True


class FakeLxmf:
    def send(self, text):
        pass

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
        self.server = WebServer(self.status.snapshot, "127.0.0.1", 0, "secret")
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
