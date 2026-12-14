# Jālasetu · जालसेतु

*A bridge between Reticulum/LXMF, Meshtastic and MeshCore, as an installable building kit.*

**Jālasetu** means "net bridge" (*jāla* = net, *setu* = bridge). It is meant to be installed on a fresh machine without manual work and, later, to be managed through a web interface.

> **Status:** early. The installer sets up the foundation (user, Python environment, Reticulum daemon). The bridge itself is not in this repository yet.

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

If an RNode is plugged in, `install` asks for it and for the radio values before it starts. Use the values of the other LoRa nodes you want to reach. Later changes go into `/etc/reticulum/config`, followed by `sudo systemctl restart rnsd`.

`sudo ./install/install.sh uninstall` removes program and service. Settings and identities are kept.

The plan is in [PLAN.md](PLAN.md).

## Thanks and licenses

Jālasetu builds on [Reticulum](https://github.com/markqvist/Reticulum) and [LXMF](https://github.com/markqvist/LXMF) by Mark Qvist, both under the Reticulum License with its own terms of use. The Python libraries of [Meshtastic](https://github.com/meshtastic/python) (GPL-3.0) and [MeshCore](https://github.com/meshcore-dev/meshcore_py) (MIT) are downloaded during installation and not shipped here.

Jālasetu itself is licensed under [GPL-3.0](LICENSE).
