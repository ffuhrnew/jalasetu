"""A snapshot of the bridge and of the machine, for the web page.

Everything here only READS. Each part is guarded on its own: a part that cannot
be read (no temperature sensor, rnsd busy) shows as missing, it never takes the
whole page down.
"""
import os
import platform
import shutil
import socket
import time
from importlib import metadata

from version import __version__

PACKAGES = ("rns", "lxmf", "meshtastic", "meshcore")


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def versions():
    result = {"jalasetu": __version__, "python": platform.python_version()}
    for name in PACKAGES:
        try:
            result[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            result[name] = None
    return result


def system():
    """Uptime, load, memory, temperature, disk and clock of this machine."""
    data = {"host": socket.gethostname(), "time": int(time.time()), "zone": time.strftime("%Z"),
            "machine": platform.machine()}
    for key, reader in (
            ("uptime", lambda: int(float(_read("/proc/uptime").split()[0]))),
            ("load", lambda: [round(x, 2) for x in os.getloadavg()]),
            ("temperature", lambda: round(int(_read("/sys/class/thermal/thermal_zone0/temp")) / 1000, 1)),
            ("disk", lambda: dict(zip(("total", "used", "free"), shutil.disk_usage("/")))),
            ("memory", _memory)):
        try:
            data[key] = reader()
        except Exception:
            data[key] = None
    return data


def _memory():
    values = {}
    for line in _read("/proc/meminfo").splitlines():
        name, _, rest = line.partition(":")
        if name in ("MemTotal", "MemAvailable"):
            values[name] = int(rest.split()[0]) * 1024
    return {"total": values["MemTotal"], "available": values["MemAvailable"]}


def reticulum():
    """Interfaces of the shared instance, as 'rnstatus' shows them."""
    import RNS
    instance = RNS.Reticulum.get_instance()
    stats = instance.get_interface_stats()
    interfaces = []
    for entry in stats.get("interfaces", []):
        interfaces.append({"name": entry.get("short_name") or entry.get("name"),
                           "up": bool(entry.get("status")), "mode": entry.get("mode"),
                           "rx": entry.get("rxb"), "tx": entry.get("txb"),
                           "clients": entry.get("clients"), "bitrate": entry.get("bitrate")})
    return {"interfaces": interfaces, "transport": bool(stats.get("transport_id")),
            "transport_id": stats["transport_id"].hex() if stats.get("transport_id") else None}


class Status:
    def __init__(self, settings, router, radios, lxmf):
        self.settings, self.router, self.radios, self.lxmf = settings, router, radios, lxmf
        self.started = int(time.time())

    def snapshot(self):
        try:
            net = reticulum()
        except Exception:
            net = None
        return {
            "bridge": {"name": self.settings.name, "started": self.started, "now": int(time.time()),
                       "channel": self.settings.channel_name},
            "radios": {radio.name: radio.info() for radio in self.radios},
            "lxmf": self.lxmf.info(),
            "reticulum": net,
            "traffic": {"counts": dict(self.router.counts), "queued": self.router._queue.qsize(),
                        "recent": self.router.recent()[::-1]},
            "system": system(),
            "versions": versions(),
        }
