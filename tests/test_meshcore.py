"""The bridge must only use its own channel on the MeshCore radio."""
import asyncio
import os
import sys
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "bridge"))

try:
    from meshcore import EventType
    import meshcore_link
    from messages import LoopGuard
except ImportError:  # the library is only installed with the bridge
    meshcore_link = None


class FakeCommands:
    def __init__(self, name):
        self.name = name

    async def get_channel(self, index):
        if self.name is None:
            return types.SimpleNamespace(type=EventType.ERROR, payload={})
        return types.SimpleNamespace(type=EventType.CHANNEL_INFO, payload={"channel_name": self.name})


@unittest.skipIf(meshcore_link is None, "meshcore is not installed")
class ChannelCheckTest(unittest.TestCase):
    def link(self, name_on_radio):
        link = meshcore_link.MeshCoreLink(("tcp", "x", 1), 2, "jalasetu", lambda *a: None, LoopGuard())
        link._mc = types.SimpleNamespace(commands=FakeCommands(name_on_radio), is_connected=True)
        asyncio.run(link._check_channel())
        return link

    def test_own_channel(self):
        self.assertTrue(self.link("jalasetu").channel_ok)

    def test_other_channel_in_the_slot(self):
        link = self.link("Public")
        self.assertFalse(link.channel_ok)
        self.assertFalse(link.transmit("hello"))   # nothing is sent on a foreign channel

    def test_contacts_are_listed_with_names(self):
        link = self.link("jalasetu")
        link._mc.self_info = {"name": "JSMC"}
        link._mc.contacts = {"k1": {"public_key": "k1", "adv_name": "Anna", "type": 1, "last_advert": 5, "out_path_len": 2},
                             "k2": {"public_key": "k2", "adv_name": "Rep", "type": 2, "last_advert": 6, "out_path_len": -1}}
        contacts = link.info()["contacts"]
        self.assertEqual([(c["name"], c["hops"]) for c in contacts], [("Anna", 2), ("Rep", None)])

    def test_direct_message_to_an_unknown_contact(self):
        link = self.link("jalasetu")
        link._mc.contacts = {}
        with self.assertRaises(ValueError):
            link.send_dm("nobody", "hi")

    def test_empty_slot_or_error(self):
        self.assertFalse(self.link("").channel_ok)
        self.assertFalse(self.link(None).channel_ok)


@unittest.skipIf(meshcore_link is None, "meshcore is not installed")
class BootWaitTest(unittest.TestCase):
    def test_first_command_waits_for_the_board(self):
        opened, sent = [], []

        async def open_port(cx, timeout=10.0):
            opened.append(time.monotonic())
            return cx.port

        async def send(cx, data):
            sent.append(time.monotonic())   # nobody answers

        serial = meshcore_link.SerialConnection
        with mock.patch.object(meshcore_link, "BOOT_WAIT", 0.5), \
                mock.patch.object(serial, "connect", open_port), mock.patch.object(serial, "send", send):
            result = asyncio.run(meshcore_link.open_companion(("serial", "/dev/null", None), timeout=0.2))
        self.assertIsNone(result)
        self.assertGreaterEqual(sent[0] - opened[0], 0.49)


if __name__ == "__main__":
    unittest.main()
