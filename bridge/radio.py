"""What both LoRa radios have in common: a queue for outgoing messages.

Radios are slow. Sending from an own thread keeps one slow or unreachable radio
from stopping the reception of the others.
"""
import logging
import queue
import threading
import time

from messages import split_message

PAUSE = 3.0  # seconds between two packets, so that the radio can finish sending


class Radio:
    name = "radio"
    limit = 200  # bytes of text in one packet

    def __init__(self, channel, on_message, loop_guard):
        self.channel = channel
        self._on_message = on_message
        self._guard = loop_guard
        self._queue = queue.Queue(maxsize=40)
        self._stopping = threading.Event()
        self.log = logging.getLogger(self.name)

    def start(self):
        threading.Thread(target=self._send_loop, daemon=True, name=f"{self.name}-tx").start()

    def stop(self):
        self._stopping.set()

    def send(self, text):
        for part in split_message(text, self.limit):
            self._guard.remember(part)  # if it comes back, it is our own
            try:
                self._queue.put_nowait(part)
            except queue.Full:
                self.log.warning("send queue full, dropped: %s", part[:60])

    def _send_loop(self):
        while not self._stopping.is_set():
            try:
                text = self._queue.get(timeout=1)
            except queue.Empty:
                continue
            try:
                if self.transmit(text):
                    self.log.info("sent: %s", text[:80])
                else:
                    self.log.warning("not connected, dropped: %s", text[:60])
            except Exception as error:
                self.log.error("sending failed: %s", error)
            time.sleep(PAUSE)

    def transmit(self, text):
        raise NotImplementedError
