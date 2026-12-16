"""The heart of the bridge: a message from one side goes to the other sides.

Messages arrive on threads of the radio libraries. They are put into one queue
and handled here one after another, which keeps their order.
"""
import collections
import logging
import queue
import threading
import time

from messages import LoopGuard

log = logging.getLogger("bridge")

TAGS = {"meshtastic": "MT", "meshcore": "MC"}


class Router:
    def __init__(self, mailer=None):
        self.guard = LoopGuard()
        self.mailer = mailer
        self.sides = {}  # "meshtastic" / "meshcore" / "lxmf" -> object with send()
        self._queue = queue.Queue(maxsize=200)
        # what the web page shows: the last messages and some counters
        self._history = collections.deque(maxlen=100)
        self.counts = collections.Counter()
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="router")

    def start(self):
        self._thread.start()

    def receive(self, source, channel, sender, text):
        try:
            self._queue.put_nowait((source, channel, sender, text))
        except queue.Full:
            self.counts["dropped"] += 1
            log.warning("too many messages, dropped one from %s", source)

    def send_web(self, target, text):
        """A message typed on the web page. target: a side's name or "all".
        Returns {side: True (queued) or the number of LXMF recipients}."""
        names = list(self.sides) if target == "all" else [target]
        missing = [name for name in names if name not in self.sides]
        if missing or not names:
            raise ValueError(f"{', '.join(missing) or target} is not set up on this bridge")
        outgoing = f"[WEB] {text}"
        result = {}
        for name in names:
            sent = self.sides[name].send(outgoing)
            result[name] = True if sent is None else sent
        self.counts["web"] += 1
        with self._lock:
            self._history.append({"time": int(time.time()), "from": "web", "channel": "",
                                  "sender": "web page", "text": text[:300], "to": names})
        log.info("from web: %s", text[:80])
        return result

    def send_dm(self, network, to, text):
        """A private message from the web page to one device."""
        side = self.sides.get(network)
        if side is None:
            raise ValueError(f"{network} is not set up on this bridge")
        side.send_dm(to, text)
        self.counts["dm"] += 1
        with self._lock:
            self._history.append({"time": int(time.time()), "from": "web", "channel": "",
                                  "sender": "web page", "text": text[:300],
                                  "to": [f"DM {network} {to[:8]}"]})
        log.info("DM from web to %s %s", network, to[:8])

    def recent(self):
        with self._lock:
            return list(self._history)

    def _mail(self, source, sender, text):
        """A mail command is not passed on: it is answered where it came from.
        Sending can take seconds, so it runs on its own thread."""
        self.counts["mail"] += 1
        with self._lock:
            self._history.append({"time": int(time.time()), "from": source, "channel": "",
                                  "sender": sender[:8] if source == "lxmf" else sender,
                                  "text": "(mail command)", "to": []})
        threading.Thread(target=self._mail_worker, args=(source, sender, text),
                         daemon=True, name="mail").start()

    def _mail_worker(self, source, sender, text):
        try:
            answer = self.mailer.handle(text, source)
            side = self.sides.get(source)
            if side is None:
                return
            if source == "lxmf":
                side.send_dm(sender, answer)
            else:
                side.send(answer)
        except Exception:
            log.exception("could not answer a mail command")

    def route(self, source, channel, sender, text):
        if self.mailer is not None and self.mailer.is_command(text):
            return self._mail(source, sender, text)
        if source == "lxmf":
            outgoing = f"[RNS] {text}"
            # an LXMF text may already carry tags (another bridge forwarding)
            if self.guard.is_echo(text):
                self.counts["loops_stopped"] += 1
                return log.info("loop stopped (from %s): %s", source, text[:60])
        else:
            if self.guard.is_echo(text):
                self.counts["loops_stopped"] += 1
                return log.info("loop stopped (from %s): %s", source, text[:60])
            outgoing = f"[{TAGS[source]}/{channel}/{sender}] {text}"
        log.info("from %s: %s", source, text[:80])
        self.counts[source] += 1
        with self._lock:
            self._history.append({"time": int(time.time()), "from": source, "channel": channel,
                                  "sender": sender[:8] if source == "lxmf" else sender,
                                  "text": text[:300], "to": [n for n in self.sides if n != source]})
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
