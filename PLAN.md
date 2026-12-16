# Plan

## 1. Installer

- [x] works on a fresh Debian / Raspberry Pi OS without manual work
- [x] own system user `jalasetu`, program in `/opt/jalasetu`, settings in `/etc/jalasetu`
- [x] reuses an existing `rnsd` instead of starting a second one
- [x] never changes its transport identity (other clients depend on it)
- [x] dependent services start only when the shared instance is open
- [x] repeatable, with a check step before
- [ ] rollback after a failed update

## 2. Bridge

- [x] LXMF, Meshtastic and MeshCore
- [x] port the code step by step, free of personal values
- [x] example settings instead of real ones
- [x] test with real radios
- [x] e-mail by text command (`#SEND#MAIL#`, off by default, recipient list, rate limit)
- [ ] text commands for wiki and web lookup (`#GET#`) of the earlier bridges
- [ ] work with an rnsd that belongs to another user

## 3. Web interface

- [x] state of services, radios and links, with a password
- [x] send to the channels and direct messages to known nodes, contacts and subscribers
- [ ] change settings without editing files by hand
- [ ] login before anything can be changed

## Open

- supported radio hardware
- relation to Docker and virtual machines

## What never goes into this repository

Identity files, keys, passwords, channel keys, real addresses, hashes and allow lists.
