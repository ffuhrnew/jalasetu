# Plan

## 1. Installer

- [x] works on a fresh Debian / Raspberry Pi OS without manual work
- [x] own system user `jalasetu`, program in `/opt/jalasetu`, settings in `/etc/jalasetu`
- [x] reuses an existing `rnsd` instead of starting a second one
- [x] never changes its transport identity (other clients depend on it)
- [x] dependent services start only when the shared instance is open
- [x] repeatable, with a check step before
- [ ] rollback after a failed update
- [ ] take over identities of older `taranda` installations

## 2. Bridge

- [ ] LXMF, Meshtastic and MeshCore
- [ ] port the code step by step, free of personal values
- [ ] example settings instead of real ones

## 3. Web interface

- [ ] state of services, radios and links
- [ ] change settings without editing files by hand
- [ ] login before anything can be changed

## Open

- supported radio hardware
- relation to Docker and virtual machines

## What never goes into this repository

Identity files, keys, passwords, channel keys, real addresses, hashes and allow lists.
