# Jālasetu · जालसेतु

*A bridge between Reticulum/LXMF, Meshtastic and MeshCore, as an installable building kit.*

**Jālasetu** means "net bridge" (*jāla* = net, *setu* = bridge). It is meant to be installed on a fresh machine without manual work and, later, to be managed through a web interface.

> **Status:** early. The installer and the bridge work between Meshtastic, MeshCore and LXMF. A web page shows the state and can send messages to the channels; changing settings from the web is not possible yet.

## Design

```
                 rnsd  (owns the shared instance)
                  |
     +------------+-------------+
     |                          |
 jalasetu bridge           other programs
 LXMF <-> Meshtastic       (NomadNet, rnsh, samvada ...)
      <-> MeshCore
```

- **One `rnsd` per machine.** All other programs connect to it as clients. An existing one is reused.
- **Own identity.** The bridge has its own LXMF address.
- **Next to samvada, not inside it.** [samvada](https://github.com/ffuhrnew/samvada) can run on the same machine but is not required.

## Install

Debian or Raspberry Pi OS (Trixie, Python 3.11 or newer):

```bash
git clone https://github.com/ffuhrnew/jalasetu
cd jalasetu
sudo ./install/install.sh check      # look only
sudo ./install/install.sh install    # safe to run again
```

On a Raspberry Pi Zero 2 W with USB radios, read [docs/raspberry-pi-zero-2-w.md](docs/raspberry-pi-zero-2-w.md) first.

If an RNode is plugged in, `install` asks for it and for the radio values before it starts. Use the values of the other LoRa nodes you want to reach. Later changes go into `/etc/reticulum/config`, followed by `sudo systemctl restart rnsd`.

`sudo ./install/install.sh uninstall` removes program and service. Settings and identities are kept.

## Using the bridge

`install` asks for the Meshtastic node and the MeshCore companion and sets up an own channel on them. `sudo ./install/install.sh channels --show` prints channel name and keys for the apps.

In LXMF, write to the address of the bridge to subscribe (`/join` subscribes silently, `/leave` ends it). The address is in the log: `journalctl -u jalasetu`.

Settings are in `/etc/jalasetu/jalasetu.env`; after a change run `sudo systemctl restart jalasetu`. By default **anybody** who reaches the bridge over Reticulum can use it; set `LXMF_ALLOWED` to restrict that, or `LXMF_BLOCKED` to shut out single addresses. Everybody who writes to the bridge is subscribed; `MAX_SUBSCRIBERS` (default 50) caps that, and `SUBSCRIBER_DAYS` (default 30) drops those who have been silent for that long.

Only the bridge's own channel is passed on: the public channels and direct messages stay where they are. Long messages are split into at most 5 parts.

## Web page

The bridge serves a page with its state: radios, Reticulum interfaces, LXMF subscribers, the last messages, the Meshtastic nodes and MeshCore contacts it knows, and the machine (load, memory, temperature, disk). It works on a phone, too.

`install` sets a random password and prints the address at the end, for example `http://<ip>:8090`. Any user name works. Settings `WEB_PORT` (0 = off), `WEB_BIND` and `WEB_PASSWORD` are in `/etc/jalasetu/jalasetu.env`; without a password the page stays off. There is one form to send a message to the channels (Meshtastic, MeshCore, LXMF subscribers or all), limited to 10 messages per minute and marked `[WEB]` on the radios. Each known Meshtastic node, MeshCore client or room and LXMF subscriber has a DM button for a direct message (replies are not shown on the page). Nothing else can be changed from the page. The password travels unencrypted, so use the page inside your own network only.

## Mail by text command

A text to the bridge, from a radio or over LXMF, can send an e-mail:

```
#SEND#MAIL#someone@example.org#Subject#Text of the message
```

It is **off** until `SMTP_SERVER`, `SMTP_USER`, `SMTP_PASS` and `MAIL_ALLOWED` are set in `jalasetu.env`. Mail goes only to the addresses in `MAIL_ALLOWED` and at most `MAIL_PER_HOUR` (default 5) per hour, because the radio side is not authenticated: everybody who knows the channel key can write. The command is answered where it came from (`[MAIL] sent`, `recipient not allowed`, `limit reached`, `failed, see the log`) and is not passed on to the other networks. Set it up on **one** bridge only: two bridges on the same channel would both send the mail.

## Behind Caddy (HTTPS)

The web page uses a password that travels unencrypted. Put a reverse proxy with HTTPS in front, for example Caddy on another machine of your network, and let the bridge listen on the local network only. [install/Caddyfile.example](install/Caddyfile.example) shows the entries for the web page and for samvada, including a prepared (switched off) login for samvada.

## samvada next to it (optional)

[samvada](https://github.com/ffuhrnew/samvada) is a Reticulum/LXMF client with a web UI. On a machine installed with jalasetu:

```bash
sudo ./install/samvada.sh check      # look only
sudo ./install/samvada.sh install    # add --local to keep it on this machine only
```

It becomes a second client of the same `rnsd`: the script gives it the access key of the daemon and makes it start after the daemon. It prints the address and the access token at the end. To remove it: `sudo /usr/share/samvada/install-service.sh --uninstall`. Do this before uninstalling jalasetu, because samvada needs `rnsd`.

The plan is in [PLAN.md](PLAN.md).

## Thanks and licenses

Jālasetu builds on [Reticulum](https://github.com/markqvist/Reticulum) and [LXMF](https://github.com/markqvist/LXMF) by Mark Qvist, both under the Reticulum License with its own terms of use. The Python libraries of [Meshtastic](https://github.com/meshtastic/python) (GPL-3.0) and [MeshCore](https://github.com/meshcore-dev/meshcore_py) (MIT) are downloaded during installation and not shipped here.

Jālasetu itself is licensed under [GPL-3.0](LICENSE).
