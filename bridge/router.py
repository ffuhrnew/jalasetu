"""The heart of the bridge: a message from one side goes to the other sides.

Messages arrive on threads of the radio libraries. They are put into one queue
and handled here one after another, which keeps their order.
"""
import logging
import queue
import threading

from messages import LoopGuard

log = logging.getLogger("bridge")

TAGS = {"meshtastic": "MESH", "meshcore": "MESHCORE"}


class Router:
    def __init__(self):
        self.guard = LoopGuard()
        self.sides = {}  # "meshtastic" / "meshcore" / "lxmf" -> object with send()
        self._queue = queue.Queue(maxsize=200)
        self._thread = threading.Thread(target=self._loop, daemon=True, name="router")

    def start(self):
        self._thread.start()

    def receive(self, source, channel, sender, text):
        try:
            self._queue.put_nowait((source, channel, sender, text))
        except queue.Full:
            log.warning("too many messages, dropped one from %s", source)

    def route(self, source, channel, sender, text):
        if source == "lxmf":
            outgoing = f"[RNS] {text}"
            # an LXMF text may already carry tags (another bridge forwarding)
            if self.guard.is_echo(text):
                return log.info("loop stopped (from %s): %s", source, text[:60])
        else:
            if self.guard.is_echo(text):
                return log.info("loop stopped (from %s): %s", source, text[:60])
            outgoing = f"[{TAGS[source]}/{channel}/{sender}] {text}"
        log.info("from %s: %s", source, text[:80])
        for name, side in self.sides.items():
            if name != source:
                side.send(outgoing)

    def _loop(self):
        while True:
            item = self._queue.get()
            try:
                self.route(*item)
            except Exception:
                log.exception("could not route a message")
