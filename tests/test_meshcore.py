"""The bridge must only use its own channel on the MeshCore radio."""
import asyncio
import os
import sys
import types
import unittest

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

    def test_empty_slot_or_error(self):
        self.assertFalse(self.link("").channel_ok)
        self.assertFalse(self.link(None).channel_ok)


if __name__ == "__main__":
    unittest.main()
