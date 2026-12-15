"""Text handling: tags, loop protection and splitting. No radio code here, so
that these rules can be tested on any computer.

A bridged message carries a tag that says where it came from, for example
"[MT/channel/sender] hello" (MC for MeshCore). The tag format is the same as in the earlier
bridges this code comes from, so that several bridges on the same channel
recognise each other's messages and do not pass them around for ever.
"""
import hashlib
import re
import threading
import time

# MT and MC are the short forms; MESH, MESHTASTIC and MESHCORE are older spellings that other
# bridges still send, so they stay recognised
_TAG = r"\[(?:MESHTASTIC|MESHCORE|MESH|MT|MC)/[^/\]]+/[^\]]+\]\s*|\[RNS\]\s*|\[WEB\]\s*"
_LEADING_TAG = re.compile(rf"^(?:{_TAG})")
# MeshCore puts the sender's node name in front of channel messages ("Name: text"),
# so a relayed message arrives as "OtherBridge: [MT/...] text".
_NAME_BEFORE_TAG = re.compile(r"^[^\[\]\n]{1,40}?: (?=\[(?:MESHTASTIC/|MESHCORE/|MESH/|MT/|MC/|RNS\]|WEB\]))")
_PART_NUMBER = re.compile(r"^\(\d+/\d+\)\s*")


def clean_name(name):
    """Sender names are chosen by strangers and go inside a tag: no brackets."""
    return re.sub(r"[\[\]\r\n]+", " ", str(name)).strip() or "unknown"


def split_tags(text):
    """Return (had_tag, core): the text without any tags and part numbers."""
    text = _NAME_BEFORE_TAG.sub("", text.strip())
    had_tag = False
    while True:
        match = _LEADING_TAG.match(text)
        if not match:
            break
        had_tag = True
        text = text[match.end():]
    if had_tag:
        text = _PART_NUMBER.sub("", text)
    return had_tag, text.strip()


class LoopGuard:
    """Remember what went through recently and catch it when it comes back.

    Only TAGGED messages can be stopped: a tag means a bridge relayed them
    before. A person typing "ok" twice has no tag and is passed on both times.
    """

    def __init__(self, ttl=60, clock=time.monotonic):
        self._ttl, self._clock = ttl, clock
        self._seen = {}
        self._lock = threading.Lock()

    def _key(self, core):
        return hashlib.sha256(core.encode("utf-8")).digest()

    def remember(self, text):
        with self._lock:
            self._seen[self._key(split_tags(text)[1])] = self._clock()

    def is_echo(self, text):
        """Check an incoming message and remember it at the same time."""
        had_tag, core = split_tags(text)
        key, now = self._key(core), self._clock()
        with self._lock:
            self._seen = {k: t for k, t in self._seen.items() if now - t <= self._ttl}
            echo = had_tag and key in self._seen
            self._seen[key] = now
        return echo


def _cut(text, limit):
    """Cut off at most `limit` UTF-8 bytes, preferably at a space."""
    if len(text.encode("utf-8")) <= limit:
        return text, ""
    head = text.encode("utf-8")[:limit].decode("utf-8", errors="ignore")
    space = head.rfind(" ")
    if space > len(head) // 2:
        head = head[:space]
    return head, text[len(head):].lstrip()


def split_message(text, limit, max_parts=5):
    """Split a long message into radio sized parts.

    Every part repeats the tag, so that other bridges see each part as relayed.
    The number of parts is capped: airtime on LoRa is shared and legally limited.
    """
    if len(text.encode("utf-8")) <= limit:
        return [text]
    match = _LEADING_TAG.match(text)
    tag = match.group(0) if match else ""
    body = text[len(tag):]
    # keep the tag from eating the whole packet (very long sender names)
    if len(tag.encode("utf-8")) > limit // 2:
        tag = _cut(tag, limit // 2 - 2)[0].rstrip() + "] "
    room = limit - len(tag.encode("utf-8")) - len("(9/9) ")
    pieces = []
    while body and len(pieces) < max_parts:
        piece, body = _cut(body, room)
        pieces.append(piece)
    if body:
        last = _cut(pieces[-1], room - 4)[0]
        pieces[-1] = last + " ..."
    return [f"{tag}({i}/{len(pieces)}) {piece}" for i, piece in enumerate(pieces, 1)]
