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

    def __init__(self, device, channel, channel_name, on_message, loop_guard):
        super().__init__(channel, on_message, loop_guard)
        self.device = device
        self.channel_name = channel_name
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
                    self.log.info("connected, channel %s", self.channel)
                except BaseException as error:  # the library may call sys.exit()
                    self.log.warning("not reachable: %s", error)
            self._stopping.wait(RETRY)

    def _on_lost(self, interface):
        if interface is self._iface:
            self.log.warning("connection lost")
            self._lost.set()

    def _on_receive(self, packet, interface):
        try:
            # "channel" is left out by the protocol when it is 0
            if packet.get("channel", 0) != self.channel or packet.get("toId") != "^all":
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
        if iface is None or self._lost.is_set():
            return False
        try:
            iface.sendText(text=text, wantAck=False, channelIndex=self.channel)
        except Exception:
            self._lost.set()
            raise
        return True

    def connected(self):
        return self._iface is not None and not self._lost.is_set()

    def info(self):
        data = super().info()
        nodes = []
        try:
            for node in list((getattr(self._iface, "nodes", None) or {}).values()):
                user = node.get("user") or {}
                nodes.append({"id": user.get("id", ""), "short": user.get("shortName", ""),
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
