"""Rules of the bridge, without any radio:  python3 -m unittest discover tests"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "bridge"))

from messages import LoopGuard, split_message, split_tags  # noqa: E402
from router import Router  # noqa: E402
from settings import hash_list, parse_device  # noqa: E402


class Side:
    def __init__(self):
        self.sent = []

    def send(self, text):
        self.sent.append(text)


class Routing(unittest.TestCase):
    def setUp(self):
        self.router = Router()
        self.router.sides = {name: Side() for name in ("meshtastic", "meshcore", "lxmf")}

    def sent(self, name):
        return self.router.sides[name].sent

    def test_goes_to_the_other_sides_only(self):
        self.router.route("meshtastic", "ch", "Anna", "hello")
        self.assertEqual(self.sent("meshtastic"), [])
        self.assertEqual(self.sent("meshcore"), ["[MT/ch/Anna] hello"])
        self.assertEqual(self.sent("lxmf"), ["[MT/ch/Anna] hello"])

    def test_echo_is_stopped_also_behind_a_meshcore_name(self):
        self.router.route("meshtastic", "ch", "Anna", "hello")
        self.router.route("meshcore", "ch", "OtherBridge", "[MT/ch/Anna] hello")
        self.router.route("lxmf", "", "x", "[MT/ch/Anna] hello")
        self.assertEqual(self.sent("meshtastic"), [])
        self.assertEqual(split_tags("Node: [MESH/a/b] hi"), (True, "hi"))   # older spellings are still recognised
        for tag in ("MESHTASTIC", "MESHCORE", "MT", "MC"):
            self.assertEqual(split_tags(f"Node: [{tag}/a/b] hi"), (True, "hi"))

    def test_a_person_may_repeat_himself(self):
        self.router.route("meshtastic", "ch", "Anna", "ok")
        self.router.route("meshtastic", "ch", "Anna", "ok")
        self.assertEqual(len(self.sent("lxmf")), 2)


class Splitting(unittest.TestCase):
    def test_web_tag_is_recognised_as_relayed(self):
        had_tag, core = split_tags("Name: [WEB] hello")
        self.assertTrue(had_tag)
        self.assertEqual(core, "hello")

    def test_short_stays(self):
        self.assertEqual(split_message("hi", 130), ["hi"])

    def test_parts_fit_and_keep_the_tag(self):
        parts = split_message("[RNS] " + "äöü word " * 60, 130)
        self.assertTrue(1 < len(parts) <= 5)
        for part in parts:
            self.assertLessEqual(len(part.encode()), 130)
            self.assertTrue(part.startswith("[RNS] ("))
        self.assertTrue(parts[-1].endswith("..."))

    def test_long_sender_name(self):
        for part in split_message("[MESH/ch/" + "N" * 200 + "] " + "text " * 50, 130):
            self.assertLessEqual(len(part.encode()), 130)

    def test_old_entries_expire(self):
        now = [0]
        guard = LoopGuard(ttl=60, clock=lambda: now[0])
        guard.remember("hello")
        now[0] = 61
        self.assertFalse(guard.is_echo("[RNS] hello"))


class Settings(unittest.TestCase):
    def test_devices(self):
        self.assertEqual(parse_device("host", 4403), ("tcp", "host", 4403))
        self.assertEqual(parse_device("host:7", 4403), ("tcp", "host", 7))
        self.assertEqual(parse_device("/dev/x", 4403), ("serial", "/dev/x", None))
        self.assertIsNone(parse_device("", 4403))

    def test_typos_in_addresses_are_errors(self):
        with self.assertRaises(ValueError):
            hash_list("abc")


if __name__ == "__main__":
    unittest.main()
