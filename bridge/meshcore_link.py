"""MeshCore side of the bridge (companion radio), over network (TCP) or USB.

Only messages on the bridge's own channel are passed on. The public channel and
direct messages stay where they are.

The MeshCore library is asynchronous, so it gets its own event loop thread.
"""
import asyncio
import threading

from meshcore import EventType, MeshCore
from meshcore.serial_cx import SerialConnection

from messages import clean_name
from radio import Radio

POLL = 15   # seconds; also fetch messages regularly, the "message waiting" notice can get lost
RETRY = 15  # seconds between connection attempts
BOOT_WAIT = 5  # seconds a board may need after its USB port was opened


class _SerialAfterBoot(SerialConnection):
    """Opening the port resets ESP32-S3 boards with native USB. Without a pause the
    first command reaches a board that is still booting, and no answer ever comes."""

    async def connect(self, *args, **kwargs):
        result = await super().connect(*args, **kwargs)
        await asyncio.sleep(BOOT_WAIT)
        return result


async def open_companion(device, timeout=20):
    """Connect to the companion radio; returns None if it does not answer."""
    kind, address, port = device
    if kind == "tcp":
        return await MeshCore.create_tcp(address, port, default_timeout=timeout)
    mc = MeshCore(_SerialAfterBoot(address, 115200), default_timeout=timeout)
    if await mc.connect() is None:
        await mc.disconnect()
        return None
    return mc


class MeshCoreLink(Radio):
    name = "meshcore"
    limit = 130

    def __init__(self, device, channel, channel_name, on_message, loop_guard):
        super().__init__(channel, on_message, loop_guard)
        self.device = device
        self.channel_name = channel_name
        self._mc = None
        self.channel_ok = False   # the radio really has our channel in our slot
        self._loop = asyncio.new_event_loop()

    def start(self):
        threading.Thread(target=self._run, daemon=True, name="meshcore-loop").start()
        super().start()

    def _run(self):
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._keep_connected())

    async def _keep_connected(self):
        failures = 0
        while not self._stopping.is_set():
            try:
                if self._mc is None or not self._mc.is_connected or failures >= 3:
                    await self._close()
                    failures = 0
                    self._mc = await open_companion(self.device)
                    if self._mc is None:
                        self.log.warning("not reachable (is another program connected to it?)")
                    else:
                        self._mc.subscribe(EventType.CHANNEL_MSG_RECV, self._on_channel_message)
                        await self._mc.start_auto_message_fetching()
                        await self._check_channel()
                        await self._load_contacts()
                else:
                    failures = 0 if await self._fetch() else failures + 1
                    await self._load_contacts()
            except Exception as error:
                self.log.warning("connection problem: %s", error)
                failures += 1
            await asyncio.sleep(POLL if self._mc else RETRY)
        await self._close()

    async def _check_channel(self):
        """Slot and name must match. Otherwise the bridge would send on, and forward from,
        a channel that is not its own (maybe the public one), so it stays silent instead."""
        found = None
        try:
            result = await self._mc.commands.get_channel(self.channel)
            if result.type == EventType.CHANNEL_INFO:
                found = result.payload.get("channel_name") or ""
        except Exception as error:
            self.log.warning("could not read channel %s: %s", self.channel, error)
        self.channel_ok = found == self.channel_name
        if self.channel_ok:
            self.log.info("connected, channel %s", self.channel)
        else:
            self.log.error("channel %s on the radio is %r, not %r: not forwarding. "
                           "Run: install.sh channels --create", self.channel, found, self.channel_name)

    async def _load_contacts(self):
        """Names of the devices around. Only what changed is fetched, so this is cheap."""
        try:
            await self._mc.ensure_contacts(follow=True)
        except Exception as error:
            self.log.warning("could not read the contacts: %s", error)

    async def _fetch(self):
        """Drain waiting messages. False means the radio did not answer."""
        for _ in range(20):
            result = await self._mc.commands.get_msg(timeout=10)
            if result.type == EventType.ERROR:
                return False
            if result.type not in (EventType.CHANNEL_MSG_RECV, EventType.CONTACT_MSG_RECV):
                break
        return True

    async def _on_channel_message(self, event):
        try:
            if event.payload.get("channel_idx") != self.channel or not self.channel_ok:
                return
            text = event.payload.get("text", "")
            # channel messages arrive as "Name of sender: text"
            sender, separator, body = text.partition(": ")
            if not separator:
                sender, body = "unknown", text
            if body:
                self._on_message("meshcore", self.channel_name, clean_name(sender), body)
        except Exception as error:
            self.log.error("could not handle a message: %s", error)

    def connected(self):
        return self._mc is not None and self._mc.is_connected

    def info(self):
        data = super().info()
        try:
            data["channel_ok"] = self.channel_ok
            data["contacts"] = [{"id": c.get("public_key", ""), "name": c.get("adv_name", ""),
                                 "type": c.get("type"), "heard": c.get("last_advert"),
                                 "hops": c["out_path_len"] if c.get("out_path_len", -1) >= 0 else None}
                                for c in list((self._mc.contacts or {}).values())]
            data["radio_name"] = (self._mc.self_info or {}).get("name", "")
        except Exception:
            pass
        return data

    def send_dm(self, to, text):
        """A private message to a contact of this radio."""
        if self._mc is None or not self._mc.is_connected:
            raise ValueError("not connected to the radio")
        contact = (self._mc.contacts or {}).get(to)
        if contact is None:
            raise ValueError("unknown contact")
        result = asyncio.run_coroutine_threadsafe(
            self._mc.commands.send_msg(contact, text), self._loop).result(timeout=30)
        if result.type == EventType.ERROR:
            raise RuntimeError(f"radio refused the message: {result.payload}")

    def transmit(self, text):
        if self._mc is None or not self._mc.is_connected or not self.channel_ok:
            return False
        future = asyncio.run_coroutine_threadsafe(
            self._mc.commands.send_chan_msg(self.channel, text), self._loop)
        result = future.result(timeout=30)
        if result.type == EventType.ERROR:
            raise RuntimeError(f"radio refused the message: {result.payload}")
        return True

    async def _close(self):
        mc, self._mc = self._mc, None
        if mc is not None:
            try:
                await mc.disconnect()
            except Exception:
                pass
