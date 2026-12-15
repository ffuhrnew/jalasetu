"""The bridge must find its channel on the radio by name and key, not by a stored slot."""
import os
import sys
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "bridge"))

try:
    from meshtastic.protobuf import channel_pb2
    import meshtastic_link
    from messages import LoopGuard
except ImportError:  # the libraries are only installed with the bridge
    meshtastic_link = None

KEY = b"k" * 32


def radio_with(channel):
    return types.SimpleNamespace(localNode=types.SimpleNamespace(getChannelByName=lambda name: channel))


def channel(index, key=KEY, role=None):
    role = channel_pb2.Channel.Role.SECONDARY if role is None else role
    return types.SimpleNamespace(index=index, role=role, settings=types.SimpleNamespace(psk=key))


@unittest.skipIf(meshtastic_link is None, "meshtastic is not installed")
class ChannelCheckTest(unittest.TestCase):
    def link(self, found, stored_slot=1):
        link = meshtastic_link.MeshtasticLink(("tcp", "x", 1), stored_slot, "jalasetu",
                                              lambda *a: None, LoopGuard(), key=KEY)
        link._check_channel(radio_with(found))
        return link

    def test_the_slot_comes_from_the_radio(self):
        link = self.link(channel(3), stored_slot=1)   # another radio: channel sits in slot 3
        self.assertTrue(link.channel_ok)
        self.assertEqual(link.channel, 3)

    def test_missing_channel(self):
        for found in (None, channel(2, role=channel_pb2.Channel.Role.DISABLED), channel(0)):
            link = self.link(found)
            self.assertFalse(link.channel_ok)
            self.assertFalse(link.transmit("hello"))

    def test_same_name_other_key(self):
        link = self.link(channel(1, key=b"x" * 32))
        self.assertFalse(link.channel_ok)

    def test_nothing_is_forwarded_without_the_channel(self):
        got = []
        link = meshtastic_link.MeshtasticLink(("tcp", "x", 1), 1, "jalasetu", lambda *a: got.append(a),
                                              LoopGuard(), key=KEY)
        link._on_receive({"channel": 1, "toId": "^all", "fromId": "!a", "decoded": {"text": "hi"}},
                         types.SimpleNamespace(nodes={}))
        self.assertEqual(got, [])
        link.channel_ok = True
        link._on_receive({"channel": 1, "toId": "^all", "fromId": "!a", "decoded": {"text": "hi"}},
                         types.SimpleNamespace(nodes={}))
        self.assertEqual(len(got), 1)


if __name__ == "__main__":
    unittest.main()
