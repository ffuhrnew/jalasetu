# Jālasetu on a Raspberry Pi Zero 2 W

From an empty SD card to a running bridge with USB radios.

## What you need

- Raspberry Pi Zero 2 W, a good 5 V / 2.5 A power supply, SD card
- A USB hub if you connect more than one device (a powered hub is the safer choice)
- As needed: a Meshtastic node, a MeshCore radio with **companion USB** firmware
  (repeater or BLE companion firmware will not answer), an RNode for Reticulum
- A network connection that stays up while you work

## 1. Operating system

Write **Raspberry Pi OS Lite (64-bit, Trixie)** with Raspberry Pi Imager. Set host name,
user, Wi-Fi and SSH in the Imager, boot, then:

```bash
sudo apt update && sudo apt full-upgrade -y
sudo apt install -y git
```

## 2. USB driver: use dwc2

With the default driver `dwc_otg`, a Zero 2 W with a hub, three radio boards and an LTE
stick rebooted when the bridge was restarted. With `dwc2` it did not.

If your only network connection goes over USB (LTE stick), keep a way back: the SD card in
a second computer, where you can remove these lines from `config.txt` again.

```bash
printf '\n[pi02]\ndtoverlay=dwc2,dr_mode=host\n[all]\n' | sudo tee -a /boot/firmware/config.txt
sudo reboot
```

Check: `lsusb -t` shows `Driver=dwc2` for the root hub.

## 3. Keep the log across reboots (recommended)

Raspberry Pi OS keeps the journal in RAM, so the reason for a crash is gone after it.

```bash
sudo mkdir -p /etc/systemd/journald.conf.d
printf '[Journal]\nStorage=persistent\nSystemMaxUse=100M\n' | sudo tee /etc/systemd/journald.conf.d/50-persistent.conf
sudo systemctl restart systemd-journald
sudo journalctl --flush
```

## 4. Find the radios

Plug in one device after the other and note which name appears:

```bash
ls -l /dev/serial/by-id/
```

Always use these names. `ttyACM0` and `ttyACM1` can swap.

## 5. Install

```bash
git clone https://github.com/ffuhrnew/jalasetu
cd jalasetu
sudo ./install/install.sh check
sudo ./install/install.sh install
```

The installer takes a few minutes on this board. It asks for:

| Question | Answer |
|---|---|
| Which device is an RNode | its number, or 0 |
| Radio values of the RNode | the same as your other LoRa nodes, and legal where you are |
| Meshtastic node | the `/dev/serial/by-id/...` path, or empty |
| MeshCore companion | the `/dev/serial/by-id/...` path, or empty |
| Name of the bridge | free choice |
| Create the channel | `Y` on the first bridge |

For another channel name than `jalasetu`, set `CHANNEL_NAME` in `/etc/jalasetu/jalasetu.env`
and run `sudo ./install/install.sh channels --create`.

## 6. Check

```bash
systemctl is-active rnsd jalasetu
sudo journalctl -u jalasetu -n 30 --no-pager
sudo ./install/install.sh channels --show
```

Expected in the log: `meshcore: connected, channel N` and `meshtastic: connected`.
Enter the channel keys in your apps (keep them private), write to the LXMF address from the
log to subscribe, and send one test message from each side.

## If something is wrong

| Symptom | Look at |
|---|---|
| Board reboots or SSH drops | step 2, power supply, `sudo journalctl -b -1 -n 60` |
| `No response from meshcore node` | companion USB firmware, press reset, right path in `jalasetu.env` |
| `not reachable` | another program has the port: `sudo fuser -v /dev/ttyACM*` |

## Update

```bash
cd jalasetu && git pull && sudo ./install/install.sh install
```

The installer replaces `/opt/jalasetu/bridge`, so changes made there by hand are lost.
Settings and identities are kept.
