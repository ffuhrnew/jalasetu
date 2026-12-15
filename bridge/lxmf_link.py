"""Reticulum/LXMF side of the bridge.

The bridge is a CLIENT of the machine's rnsd: it opens no radio interface of its
own and has its own LXMF identity (its own address).

Who receives the bridged messages: everybody who has written to the bridge
once ("/join" subscribes without saying anything, "/leave" ends it), plus the
operator addresses from the settings. LXMF_ALLOWED restricts who may use it.
"""
import json
import logging
import os
import threading
import time

import LXMF
import RNS

log = logging.getLogger("lxmf")


class LxmfLink:
    def __init__(self, settings, data_dir, on_message):
        self.settings = settings
        self._on_message = on_message
        self._lock = threading.RLock()
        self._peers_file = os.path.join(data_dir, "peers.json")
        os.makedirs(data_dir, mode=0o750, exist_ok=True)

        # require_shared_instance: if rnsd is down, fail and get restarted by
        # systemd instead of silently becoming a second Reticulum instance.
        RNS.Reticulum(configdir=settings.reticulum_dir, require_shared_instance=True)

        identity_file = os.path.join(data_dir, "identity")
        if os.path.exists(identity_file):
            self.identity = RNS.Identity.from_file(identity_file)
        else:
            self.identity = RNS.Identity()
            old = os.umask(0o077)  # this file IS the bridge's address
            try:
                self.identity.to_file(identity_file)
            finally:
                os.umask(old)
        if self.identity is None:
            raise RuntimeError(f"cannot read the identity in {identity_file}")

        self.router = LXMF.LXMRouter(identity=self.identity, storagepath=os.path.join(data_dir, "lxmf"))
        self.destination = self.router.register_delivery_identity(self.identity, display_name=settings.name)
        self.router.register_delivery_callback(self._received)
        if settings.propagation_node:
            self.router.set_outbound_propagation_node(bytes.fromhex(settings.propagation_node))
        self.peers = self._load_peers()
        self.last_announce = None

    @property
    def address(self):
        return self.destination.hash.hex()

    def start(self):
        threading.Thread(target=self._announce_loop, daemon=True, name="lxmf-announce").start()

    def _announce_loop(self):
        while True:
            try:
                self._forget_old_subscribers()
                self.router.announce(self.destination.hash)
                self.last_announce = int(time.time())
                # operators are reachable only once their identity is known
                for address in self.settings.operators:
                    if not RNS.Identity.recall(bytes.fromhex(address)):
                        RNS.Transport.request_path(bytes.fromhex(address))
            except Exception as error:
                log.error("announce failed: %s", error)
            time.sleep(self.settings.announce_interval)

    def info(self):
        """State for the web page. Subscribers are shown by the start of their address."""
        with self._lock:
            subscribers = [{"id": a, "address": a[:8], "last_seen": p.get("last_seen")} for a, p in self.peers.items()]
        return {"address": self.address, "name": self.settings.name, "subscribers": subscribers,
                "operators": len(self.settings.operators), "blocked": len(self.settings.blocked),
                "allowed": len(self.settings.allowed), "max_subscribers": self.settings.max_subscribers,
                "announce_interval": self.settings.announce_interval, "last_announce": self.last_announce}

    # --- subscribers ---------------------------------------------------
    def _load_peers(self):
        if not os.path.exists(self._peers_file):
            return {}
        try:
            with open(self._peers_file, encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, ValueError) as error:
            log.error("cannot read %s: %s", self._peers_file, error)
            return {}

    def _save_peers(self):
        temporary = self._peers_file + ".new"
        with open(temporary, "w", encoding="utf-8") as handle:
            json.dump(self.peers, handle, indent=2)
        os.replace(temporary, self._peers_file)  # never a half written list

    def _forget_old_subscribers(self):
        """Drop subscribers that have not written for SUBSCRIBER_DAYS."""
        limit = time.time() - self.settings.subscriber_days * 86400
        with self._lock:
            old = [a for a, p in self.peers.items() if p.get("last_seen", time.time()) < limit]
            for address in old:
                del self.peers[address]
                log.info("%s unsubscribed (silent for %d days)", address, self.settings.subscriber_days)
            if old:
                self._save_peers()

    def _identity_of(self, address):
        """Identity of a peer, from Reticulum or from our own saved copy."""
        destination = bytes.fromhex(address)
        identity = RNS.Identity.recall(destination)
        if identity is None:
            key = (self.peers.get(address) or {}).get("public_key")
            if key:
                RNS.Identity.remember(None, destination, bytes.fromhex(key))
                identity = RNS.Identity.recall(destination)
        return identity

    def _received(self, message):
        try:
            sender = message.source_hash.hex()
            allowed = self.settings.allowed | self.settings.operators
            # LXMF hands over messages whose signature could not be checked, too.
            # Without proof of the sender, anyone could write in the name of
            # another address: subscribe or unsubscribe it, or speak for it on
            # the radios. So the signature is always required, with or without
            # an allow list. An unknown sender gets a path request; its next
            # message will then be verified.
            if not message.signature_validated:
                log.warning("ignored message from %s (signature not verified)", sender)
                RNS.Transport.request_path(message.source_hash)
                return
            if sender in self.settings.blocked:
                log.info("ignored message from %s (blocked)", sender)
                with self._lock:
                    if self.peers.pop(sender, None) is not None:
                        self._save_peers()
                return
            if self.settings.allowed and sender not in allowed:
                log.warning("ignored message from %s (not allowed)", sender)
                return
            text = message.content.decode("utf-8", errors="replace").strip()
            command = text.lower()
            with self._lock:
                if command == "/leave":
                    self.peers.pop(sender, None)
                    self._save_peers()
                    log.info("%s unsubscribed", sender)
                    return
                identity = RNS.Identity.recall(message.source_hash)
                if (sender not in self.peers and sender not in self.settings.operators
                        and len(self.peers) >= self.settings.max_subscribers):
                    log.warning("ignored message from %s: %d subscribers already (MAX_SUBSCRIBERS)",
                                sender, len(self.peers))
                    return
                if identity is not None:
                    self.peers[sender] = {"public_key": identity.get_public_key().hex(),
                                          "last_seen": int(time.time())}
                    self._save_peers()
            if text and command != "/join":
                self._on_message("lxmf", "", sender, text)
        except Exception:
            log.exception("could not handle an LXMF message")

    # --- sending -------------------------------------------------------
    def send(self, text):
        with self._lock:
            targets = (set(self.peers) | self.settings.operators) - self.settings.blocked
        for address in targets:
            self._deliver(address, text)
        return len(targets)

    def send_dm(self, address, text):
        """A private message to one subscriber (or operator)."""
        with self._lock:
            known = address in self.peers or address in self.settings.operators
        if not known or address in self.settings.blocked:
            raise ValueError("not a subscriber of this bridge")
        if not self._deliver(address, text):
            raise ValueError("address not known yet, asked the network for a path: try again in a minute")

    def _deliver(self, address, text):
        try:
            identity = self._identity_of(address)
            if identity is None:
                log.info("%s not known yet, asking for a path", address)
                RNS.Transport.request_path(bytes.fromhex(address))
                return False
            destination = RNS.Destination(identity, RNS.Destination.OUT, RNS.Destination.SINGLE,
                                          "lxmf", "delivery")
            message = LXMF.LXMessage(destination, self.destination, text, title="Mesh",
                                     desired_method=LXMF.LXMessage.DIRECT)
            if self.settings.propagation_node:
                message.register_failed_callback(self._use_propagation)
            self.router.handle_outbound(message)
            return True
        except Exception as error:
            log.error("sending to %s failed: %s", address, error)
            return False

    def _use_propagation(self, message):
        """Recipient offline: leave the message at the propagation node."""
        if message.desired_method == LXMF.LXMessage.PROPAGATED:
            log.warning("could not deliver to %s", message.destination_hash.hex())
            return
        message.delivery_attempts = 0
        message.packed = None
        message.desired_method = LXMF.LXMessage.PROPAGATED
        self.router.handle_outbound(message)
