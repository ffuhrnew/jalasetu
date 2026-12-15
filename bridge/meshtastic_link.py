"""Meshtastic side of the bridge, over network (TCP) or USB.

Only broadcasts on the bridge's own channel are passed on. The public channel
and direct messages stay where they are.
"""
import threading

from pubsub import pub

from messages import clean_name
from radio import Radio

RETRY = 15  # seconds between connection attempts


def open_interface(device):
    """Open the node. Also used by channels.py, so there is one way to connect."""
    kind, address, port = device
    if kind == "tcp":
        from meshtastic.tcp_interface import TCPInterface
        return TCPInterface(hostname=address, portNumber=port, timeout=30)
    from meshtastic.serial_interface import SerialInterface
    return SerialInterface(devPath=address, timeout=30)


class MeshtasticLink(Radio):
    name = "meshtastic"
    limit = 200

    def __init__(self, device, channel, channel_name, on_message, loop_guard, key=None):
        super().__init__(channel, on_message, loop_guard)
        self.device = device
        self.channel_name = channel_name
        self.key = key   # bytes; the key the channel must have on the radio
        self.channel_ok = False
        self._iface = None
        self._lost = threading.Event()

    def start(self):
        pub.subscribe(self._on_receive, "meshtastic.receive.text")
        pub.subscribe(self._on_lost, "meshtastic.connection.lost")
        threading.Thread(target=self._keep_connected, daemon=True, name="meshtastic-connect").start()
        super().start()

    def _keep_connected(self):
        while not self._stopping.is_set():
            if self._iface is None or self._lost.is_set():
                self._close()
                self._lost.clear()
                try:
                    self._iface = open_interface(self.device)
                    self._check_channel(self._iface)
                except BaseException as error:  # the library may call sys.exit()
                    self.log.warning("not reachable: %s", error)
            self._stopping.wait(RETRY)

    def _check_channel(self, iface):
        """Find our channel on THIS radio by name and key. The slot is whatever the radio says:
        a different radio has its channels in other slots, and sending on the stored slot would
        put the messages on a foreign channel. If the channel is not there, stay silent."""
        from meshtastic.protobuf import channel_pb2
        self.channel_ok = False
        channel = iface.localNode.getChannelByName(self.channel_name)
        if channel is None or channel.role == channel_pb2.Channel.Role.DISABLED or channel.index == 0:
            self.log.error("the radio has no channel '%s': not forwarding. Run: install.sh channels --create",
                           self.channel_name)
        elif self.key and bytes(channel.settings.psk) != self.key:
            self.log.error("channel '%s' on the radio has another key than the bridge knows: not forwarding. "
                           "Run: install.sh channels", self.channel_name)
        else:
            if channel.index != self.channel:
                self.log.info("channel '%s' is in slot %s on this radio (stored: %s)",
                              self.channel_name, channel.index, self.channel)
            self.channel = channel.index
            self.channel_ok = True
            self.log.info("connected, channel '%s' in slot %s", self.channel_name, self.channel)

    def _on_lost(self, interface):
        if interface is self._iface:
            self.log.warning("connection lost")
            self._lost.set()

    def _on_receive(self, packet, interface):
        try:
            # "channel" is left out by the protocol when it is 0
            if not self.channel_ok or packet.get("channel", 0) != self.channel or packet.get("toId") != "^all":
                return
            text = packet.get("decoded", {}).get("text", "")
            if not text:
                return
            sender = packet.get("fromId") or "unknown"
            user = ((interface.nodes or {}).get(sender) or {}).get("user", {})
            label = user.get("longName") or user.get("shortName") or sender
            self._on_message("meshtastic", self.channel_name, clean_name(label), text)
        except Exception as error:
            self.log.error("could not handle a packet: %s", error)

    def transmit(self, text):
        iface = self._iface
        if iface is None or self._lost.is_set() or not self.channel_ok:
            return False
        try:
            iface.sendText(text=text, wantAck=False, channelIndex=self.channel)
        except Exception:
            self._lost.set()
            raise
        return True

    def send_dm(self, to, text):
        """A private message to a node this radio knows."""
        iface = self._iface
        if iface is None or self._lost.is_set():
            raise ValueError("not connected to the radio")
        if to not in {(n.get("user") or {}).get("id") for n in list((iface.nodes or {}).values())}:
            raise ValueError("unknown node")
        iface.sendText(text=text, destinationId=to, wantAck=True)

    def connected(self):
        return self._iface is not None and not self._lost.is_set()

    def info(self):
        data = super().info()
        data["channel_ok"] = self.channel_ok
        nodes = []
        try:
            own = (self._iface.getMyNodeInfo().get("user") or {}).get("id")
        except Exception:
            own = None
        try:
            for node in list((getattr(self._iface, "nodes", None) or {}).values()):
                user = node.get("user") or {}
                nodes.append({"id": user.get("id", ""), "this_radio": bool(own) and user.get("id") == own, "short": user.get("shortName", ""),
                              "long": user.get("longName", ""), "snr": node.get("snr"),
                              "heard": node.get("lastHeard"), "hops": node.get("hopsAway")})
        except Exception:  # the library changes this list while we read it
            pass
        data["nodes"] = nodes
        return data

    def _close(self):
        iface, self._iface = self._iface, None
        if iface is not None:
            try:
                iface.close()
            except Exception:
                pass

    def stop(self):
        super().stop()
        self._close()
