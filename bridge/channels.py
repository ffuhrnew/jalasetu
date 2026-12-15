"""Set up the bridge's own channel on the Meshtastic and MeshCore radios.

  channels.py            take over a channel of that name already on the radio
  channels.py --create   additionally create it, with a new random key
  channels.py --show     show names and keys, to enter them in the apps

Existing channels are never changed, and the public channel is never used.
Run by the installer (as root), because it writes /etc/jalasetu/channels.json.
The radios accept only one connection, so the bridge must be stopped meanwhile.
"""
import argparse
import asyncio
import base64
import json
import os
import re
import shutil
import sys
import time

from settings import CHANNELS_FILE, Settings, load_channels


class ChannelMissing(RuntimeError):
    pass


def save(channels):
    """Keys are secrets: readable for root and the service group only."""
    temporary = CHANNELS_FILE + ".new"
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(channels, handle, indent=2)
        handle.write("\n")
    try:
        shutil.chown(temporary, group="jalasetu")
    except (LookupError, PermissionError):
        pass
    os.replace(temporary, CHANNELS_FILE)


def close_meshtastic(iface):
    time.sleep(1)  # let the library's first heartbeat go out, else "broken pipe"
    iface.close()


def setup_meshtastic(device, name, create):
    from meshtastic.protobuf import channel_pb2
    from meshtastic_link import open_interface

    iface = open_interface(device)
    try:
        node = iface.localNode
        channel = node.getChannelByName(name)
        if channel and channel.role != channel_pb2.Channel.Role.DISABLED:
            index, key = channel.index, bytes(channel.settings.psk)
            if index == 0:
                raise RuntimeError(f"'{name}' is the primary channel, choose another CHANNEL_NAME")
            if len(key) < 16:
                raise RuntimeError(f"channel '{name}' exists without a strong key")
            print(f"Meshtastic: using existing channel '{name}' in slot {index}")
            return {"name": name, "index": index, "key": base64.b64encode(key).decode()}
        if not create:
            raise ChannelMissing(f"channel '{name}' is not on the radio")
        channel = node.getDisabledChannel()
        if channel is None:
            raise RuntimeError("no free channel slot")
        index, key = channel.index, os.urandom(32)
        channel.settings.CopyFrom(channel_pb2.ChannelSettings(name=name, psk=key))
        channel.role = channel_pb2.Channel.Role.SECONDARY
        node.writeChannel(index)
        time.sleep(5)
    finally:
        close_meshtastic(iface)

    # connect again: only what the radio really stored counts
    time.sleep(2)
    iface = open_interface(device)
    try:
        check = iface.localNode.getChannelByName(name)
        if not check or check.index != index or bytes(check.settings.psk) != key:
            raise RuntimeError("the radio did not store the channel")
    finally:
        close_meshtastic(iface)
    print(f"Meshtastic: created channel '{name}' in slot {index}")
    return {"name": name, "index": index, "key": base64.b64encode(key).decode()}


async def setup_meshcore(device, name, create):
    from meshcore import EventType
    from meshcore_link import open_companion

    mc = await open_companion(device)
    if mc is None:
        raise RuntimeError("no connection (is another program connected to it?)")
    try:
        info = await mc.commands.send_device_query()
        slots = 8 if info.type == EventType.ERROR else info.payload.get("max_channels", 8)
        free = None
        for index in range(1, slots):  # slot 0 is the public channel
            reply = await mc.commands.get_channel(index)
            if reply.type == EventType.ERROR:
                continue
            if reply.payload["channel_name"] == name:
                key = bytes(reply.payload["channel_secret"])
                print(f"MeshCore: using existing channel '{name}' in slot {index}")
                return {"name": name, "index": index, "key": key.hex()}
            if free is None and not reply.payload["channel_name"]:
                free = index
        if not create:
            raise ChannelMissing(f"channel '{name}' is not on the radio")
        if free is None:
            raise RuntimeError("no free channel slot")
        key = os.urandom(16)
        result = await mc.commands.set_channel(free, name, key)
        if result.type == EventType.ERROR:
            raise RuntimeError(f"the radio refused: {result.payload}")
        check = await mc.commands.get_channel(free)
        if (check.type == EventType.ERROR or check.payload["channel_name"] != name
                or bytes(check.payload["channel_secret"]) != key):
            raise RuntimeError("the radio did not store the channel")
        print(f"MeshCore: created channel '{name}' in slot {free}")
        return {"name": name, "index": free, "key": key.hex()}
    finally:
        await mc.disconnect()


def show(channels):
    if not channels:
        print("No channels set up yet.")
        return
    for network, label in (("meshtastic", "Meshtastic (key in base64)"), ("meshcore", "MeshCore (key in hex)")):
        if network in channels:
            print(f"{label:28} name: {channels[network]['name']}   key: {channels[network]['key']}")
    print("Enter these in the apps of the participants. Treat the keys as confidential.")


def main():
    parser = argparse.ArgumentParser(description="Set up the bridge channels")
    parser.add_argument("--create", action="store_true", help="create a missing channel with a new key")
    parser.add_argument("--show", action="store_true", help="only show names and keys")
    args = parser.parse_args()
    channels = load_channels()
    if args.show:
        show(channels)
        return 0

    settings = Settings()
    name = settings.channel_name
    # 10 characters is what Meshtastic allows for a channel name
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,10}", name):
        parser.error("CHANNEL_NAME: 1 to 10 characters out of A-Z a-z 0-9 _ -")

    failed = []
    for network, device, setup in (
            ("meshtastic", settings.meshtastic, lambda d: setup_meshtastic(d, name, args.create)),
            ("meshcore", settings.meshcore, lambda d: asyncio.run(setup_meshcore(d, name, args.create)))):
        if not device:
            continue
        try:
            channels[network] = setup(device)
            save(channels)
        except (Exception, SystemExit) as error:  # the libraries may call sys.exit()
            hint = " (create it: install.sh channels --create)" if isinstance(error, ChannelMissing) else ""
            failed.append(f"{network}: {error}{hint}")

    show(channels)
    for line in failed:
        print(f"ERROR {line}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
