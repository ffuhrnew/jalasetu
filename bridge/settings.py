"""Settings of one machine, read from /etc/jalasetu.

Nothing about a particular installation lives in the code: addresses and names
come from jalasetu.env (edited by a person), channel numbers and keys from
channels.json (written by channels.py). Both stay out of the repository.
"""
import json
import os
import re

from mail import address_list

ETC = os.environ.get("JALASETU_ETC", "/etc/jalasetu")
DATA = os.environ.get("JALASETU_DATA", "/var/lib/jalasetu")
ENV_FILE = os.path.join(ETC, "jalasetu.env")
CHANNELS_FILE = os.path.join(ETC, "channels.json")


def read_env(path=ENV_FILE):
    """Read KEY="value" lines. The file is data and is never executed."""
    values = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                match = re.match(r"^\s*([A-Z_]+)=(.*?)\s*$", line)
                if match:
                    values[match.group(1)] = match.group(2).strip('"')
    return values


def parse_device(text, default_port):
    """Turn a device setting into ("tcp", host, port), ("serial", path, None) or None.

    One setting per radio is enough: a path is a USB device, everything else is
    a network address with an optional port.
    """
    text = (text or "").strip()
    if not text:
        return None
    if text.startswith("/"):
        return ("serial", text, None)
    host, _, port = text.partition(":")
    return ("tcp", host, int(port) if port else default_port)


def hash_list(text):
    """Parse a comma separated list of LXMF addresses, refusing typos loudly.

    A silently ignored entry in an allow list would look like "it is set up"
    while doing something else.
    """
    result = set()
    for item in filter(None, (part.strip().strip("<>").lower() for part in (text or "").split(","))):
        if not re.fullmatch(r"[0-9a-f]{32}", item):
            raise ValueError(f"not an LXMF address (32 hex characters): {item}")
        result.add(item)
    return result


def load_channels(path=CHANNELS_FILE):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


class Settings:
    def __init__(self, env=None):
        env = read_env() if env is None else env
        self.name = env.get("BRIDGE_NAME") or "jalasetu"
        self.channel_name = env.get("CHANNEL_NAME") or "jalasetu"
        self.meshtastic = parse_device(env.get("MESHTASTIC"), 4403)
        self.meshcore = parse_device(env.get("MESHCORE"), 5000)
        self.allowed = hash_list(env.get("LXMF_ALLOWED"))
        self.operators = hash_list(env.get("OPERATOR"))
        self.blocked = hash_list(env.get("LXMF_BLOCKED")) - self.operators
        nodes = hash_list(env.get("PROPAGATION_NODE"))
        self.propagation_node = next(iter(nodes), None)
        self.reticulum_dir = env.get("RETICULUM_DIR") or "/etc/reticulum"
        self.announce_interval = max(60, int(env.get("ANNOUNCE_INTERVAL") or 600))
        # Everybody who writes to the bridge is subscribed, so both are limited:
        # every message goes to every subscriber, over Reticulum.
        self.max_subscribers = max(1, int(env.get("MAX_SUBSCRIBERS") or 50))
        self.subscriber_days = max(1, int(env.get("SUBSCRIBER_DAYS") or 30))
        # The web page shows messages, so it needs a password; without one it stays off.
        # WEB_PORT=0 switches it off in any case.
        self.web_port = int(env.get("WEB_PORT") or 8090)
        self.web_bind = env.get("WEB_BIND") or "0.0.0.0"
        self.web_password = env.get("WEB_PASSWORD") or ""
        # Mail by text command: off unless server, login and at least one allowed recipient are set.
        self.smtp_server = env.get("SMTP_SERVER") or ""
        self.smtp_port = int(env.get("SMTP_PORT") or 587)
        self.smtp_user = env.get("SMTP_USER") or ""
        self.smtp_password = env.get("SMTP_PASS") or ""
        self.mail_from = env.get("MAIL_FROM") or ""
        self.mail_allowed = address_list(env.get("MAIL_ALLOWED"))
        self.mail_per_hour = max(1, int(env.get("MAIL_PER_HOUR") or 5))
