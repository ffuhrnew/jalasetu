#!/usr/bin/env bash
# jalasetu installer, stage 1: the foundation the bridge will run on.
#
#   sudo ./install/install.sh check       look only, change nothing
#   sudo ./install/install.sh install     install or update; safe to run again
#   sudo ./install/install.sh uninstall   remove program and service, keep identities
#
# What it creates:
#   user jalasetu         runs the services, has no login shell
#   /opt/jalasetu/venv    Python programs
#   /etc/jalasetu/        settings of this machine
#   /var/lib/jalasetu/    home and data of the service user
#   /etc/reticulum/       Reticulum config and identity (only if rnsd is ours)
#
# Why so careful about rnsd: a machine must have exactly ONE Reticulum daemon.
# Other programs authenticate to it with a key derived from its "transport
# identity". So an existing daemon is reused, and that identity file is never
# written, moved or deleted by this script.
set -euo pipefail
# The service user must be able to read what root installs here, whatever the
# umask of the calling shell is. Private directories get explicit modes below.
umask 022

SRC="$(cd "$(dirname "$0")" && pwd)"
# The prefixes can be overridden; that is only meant for testing this script.
OPT=${JALASETU_OPT:-/opt/jalasetu}
ETC=${JALASETU_ETC:-/etc/jalasetu}
DATA=${JALASETU_DATA:-/var/lib/jalasetu}
RETI=${JALASETU_RETICULUM:-/etc/reticulum}
UNITDIR=${JALASETU_UNITDIR:-/etc/systemd/system}
ENVF=$ETC/jalasetu.env
UNIT=$UNITDIR/rnsd.service
SERIAL=${JALASETU_SERIAL:-/dev/serial/by-id}
MARK="installed by jalasetu"   # tells our own unit apart from somebody else's

say()  { echo; echo "--- $* ---"; }
die()  { echo "ERROR: $*" >&2; exit 1; }

# Which rnsd do we find?  ours | foreign-service | foreign-process | none
rnsd_state() {
  if [ -f "$UNIT" ] && grep -q "$MARK" "$UNIT"; then echo ours
  elif systemctl cat rnsd.service >/dev/null 2>&1; then echo foreign-service
  # A shared instance without a service: somebody runs Reticulum by hand or
  # another program owns the radios. A second daemon would collide with it.
  elif grep -q '@rns/default' /proc/net/unix 2>/dev/null; then echo foreign-process
  else echo none; fi
}

do_check() {
  say "System"
  . /etc/os-release; echo "$PRETTY_NAME, $(uname -m)"
  python3 -c 'import sys; print("Python %d.%d" % sys.version_info[:2]); sys.exit(sys.version_info < (3, 11))' \
    || die "Python 3.11 or newer is needed."
  local missing=""
  for p in python3-venv python3-dev build-essential libusb-1.0-0 libudev-dev; do
    dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q 'ok installed' || missing="$missing $p"
  done
  echo "missing packages:${missing:- none}"
  say "Reticulum"
  case "$(rnsd_state)" in
    ours)            echo "rnsd was installed by jalasetu." ;;
    foreign-service) echo "There is already an rnsd service. It will be used and left unchanged." ;;
    foreign-process) echo "A shared instance runs without an rnsd service. 'install' will stop here." ;;
    none)            echo "No rnsd yet. 'install' will set it up." ;;
  esac
  [ -f "$RETI/config" ] && echo "Existing $RETI/config stays unchanged." || echo "$RETI/config will be created."
  say "USB serial devices (candidates for RNODE_PORT)"
  ls "$SERIAL" 2>/dev/null || echo "none"
}

# Ask for one number until it is inside the allowed range; result in $REPLY.
ask_number() {  # text, lowest, highest
  while true; do
    read -r -p "$1 ($2-$3): " REPLY || die "No input."
    [[ $REPLY =~ ^[0-9]{1,10}$ ]] && ((10#$REPLY >= $2 && 10#$REPLY <= $3)) && return
    echo "Please enter a number in this range."
  done
}

# The radio values have to be known BEFORE rnsd starts for the first time,
# because the Reticulum config is created then and never rewritten afterwards.
# So ask for them at the very beginning of 'install' (also so that nobody has
# to wait through the long package step before the first question).
# Nothing is asked without a terminal, when a config already exists, or when
# the settings file already names a radio.
ANSWERS=()
ask_radio() {
  [ -t 0 ] && [ ! -f "$RETI/config" ] || return 0
  if [ -f "$ENVF" ] && grep -Eq '^RNODE_PORT="?[^"]' "$ENVF"; then return 0; fi
  local devs=() d i n
  for d in "$SERIAL"/*; do [ -e "$d" ] && devs+=("$d"); done
  [ ${#devs[@]} -gt 0 ] || return 0

  say "LoRa radio"
  echo "Which of these devices is an RNode for Reticulum?"
  echo "  0) none of them"
  for i in "${!devs[@]}"; do echo "  $((i + 1))) ${devs[i]##*/}"; done
  ask_number "Number" 0 ${#devs[@]}
  n=$((10#$REPLY)); [ "$n" != 0 ] || return 0
  ANSWERS+=("RNODE_PORT=${devs[n - 1]}")

  echo
  echo "Use the same values as the other LoRa nodes you want to reach, and only"
  echo "values that are legal where you are."
  ask_number "Frequency in Hz" 137000000 3000000000; ANSWERS+=("RNODE_FREQUENCY=$REPLY")
  ask_number "Bandwidth in Hz" 7800 1625000;         ANSWERS+=("RNODE_BANDWIDTH=$REPLY")
  ask_number "Spreading factor" 5 12;                ANSWERS+=("RNODE_SPREADINGFACTOR=$REPLY")
  ask_number "Coding rate" 5 8;                      ANSWERS+=("RNODE_CODINGRATE=$REPLY")
  ask_number "TX power in dBm" 0 37;                 ANSWERS+=("RNODE_TXPOWER=$REPLY")
}

# Put the answers into the settings file, so that there is one place that shows
# what this machine was set up with.
save_answers() {
  local a k v
  for a in "${ANSWERS[@]}"; do
    k=${a%%=*}; v=${a#*=}
    sed -i "s|^$k=.*|$k=\"$v\"|" "$ENVF"
    grep -q "^$k=" "$ENVF" || echo "$k=\"$v\"" >> "$ENVF"
  done
}

# Build a new Reticulum config from the settings file.
write_reticulum_config() {
  # The settings file is read as data, key by key, and NOT executed: it is
  # parsed by root, and a typo or a stray command in it must not run.
  local k v
  local RNODE_PORT="" RNODE_FREQUENCY="" RNODE_BANDWIDTH="" RNODE_SPREADINGFACTOR=""
  local RNODE_CODINGRATE="" RNODE_TXPOWER="" RNODE_MODE="gateway" RNS_TCP_PEER=""
  for k in RNODE_PORT RNODE_FREQUENCY RNODE_BANDWIDTH RNODE_SPREADINGFACTOR \
           RNODE_CODINGRATE RNODE_TXPOWER RNODE_MODE RNS_TCP_PEER; do
    v=$(sed -n "s/^$k=//p" "$ENVF" | tail -1); v=${v#\"}; v=${v%\"}
    [ -n "$v" ] || continue
    [[ $v =~ ^[A-Za-z0-9_./:+-]+$ ]] || die "$k in $ENVF contains characters that are not allowed."
    printf -v "$k" '%s' "$v"
  done

  # Check everything first, so that no half-written config is left behind.
  if [ -n "$RNODE_PORT" ]; then
    for k in RNODE_FREQUENCY RNODE_BANDWIDTH RNODE_SPREADINGFACTOR RNODE_CODINGRATE RNODE_TXPOWER; do
      [[ ${!k} =~ ^[0-9]+$ ]] || die "RNODE_PORT is set, so $k in $ENVF must be a number."
    done
  fi
  if [ -n "$RNS_TCP_PEER" ]; then
    [[ $RNS_TCP_PEER =~ ^[^:]+:[0-9]+$ ]] || die "RNS_TCP_PEER must look like host:port."
  fi

  {
    echo "# Created by the jalasetu installer. It is yours now: edit it freely,"
    echo "# the installer will not overwrite it."
    echo "[reticulum]"
    echo "  enable_transport = True"
    echo "  share_instance = Yes"
    echo "  instance_name = default"
    echo "  respond_to_probes = Yes"
    echo
    echo "[logging]"
    echo "  loglevel = 4"
    echo
    echo "[interfaces]"
    if [ -n "$RNODE_PORT" ]; then
      echo "  [[RNode]]"
      echo "    type = RNodeInterface"
      echo "    interface_enabled = True"
      echo "    port = $RNODE_PORT"
      echo "    frequency = $RNODE_FREQUENCY"
      echo "    bandwidth = $RNODE_BANDWIDTH"
      echo "    spreadingfactor = $RNODE_SPREADINGFACTOR"
      echo "    codingrate = $RNODE_CODINGRATE"
      echo "    txpower = $RNODE_TXPOWER"
      echo "    mode = $RNODE_MODE"
    fi
    if [ -n "$RNS_TCP_PEER" ]; then
      echo "  [[TCP peer]]"
      echo "    type = TCPClientInterface"
      echo "    interface_enabled = True"
      echo "    target_host = ${RNS_TCP_PEER%:*}"
      echo "    target_port = ${RNS_TCP_PEER##*:}"
    fi
  } > "$RETI/config.new"
  mv "$RETI/config.new" "$RETI/config"
}

do_install() {
  local state; state=$(rnsd_state)
  [ "$state" != foreign-process ] || die "A Reticulum shared instance is already running without a service. Stop that program first."
  [ "$state" = foreign-service ] || ask_radio

  say "1. Packages"
  apt-get update -q
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q python3 python3-venv python3-dev \
    build-essential libusb-1.0-0 libudev-dev

  say "2. User and directories"
  id jalasetu >/dev/null 2>&1 || useradd --system --user-group --home-dir "$DATA" \
    --no-create-home --shell /usr/sbin/nologin jalasetu
  usermod -aG dialout jalasetu
  install -d -m 755 "$OPT"
  install -d -m 750 -o root -g jalasetu "$ETC"
  install -d -m 750 -o jalasetu -g jalasetu "$DATA"

  say "3. Python environment (this takes a few minutes on a Raspberry Pi)"
  [ -x "$OPT/venv/bin/python" ] || python3 -m venv "$OPT/venv"
  "$OPT/venv/bin/pip" install -q --upgrade pip
  "$OPT/venv/bin/pip" install -q -r "$SRC/requirements.txt"

  say "4. Settings"
  if [ -f "$ENVF" ]; then echo "kept: $ENVF"
  else install -m 640 -o root -g jalasetu "$SRC/jalasetu.example.env" "$ENVF"; echo "created: $ENVF"; fi
  save_answers

  if [ "$state" = foreign-service ]; then
    say "5. Reticulum"
    echo "Using the existing rnsd service. Its configuration and identity are not touched."
    return
  fi

  say "5. Reticulum daemon"
  # Only create the directory if it is missing: "install -d" would also change
  # the owner of an existing one.
  [ -d "$RETI" ] || install -d -m 750 -o jalasetu -g jalasetu "$RETI"
  if [ -f "$RETI/config" ]; then
    echo "kept: $RETI/config"
    # An existing directory may belong to root or another user. Changing owners
    # silently could break whatever uses it, so the person has to decide.
    runuser -u jalasetu -- test -r "$RETI/config" -a -w "$RETI" \
      || die "User jalasetu cannot use $RETI. It exists already; check its owner."
  else
    write_reticulum_config
    echo "created: $RETI/config"
  fi
  chown -R jalasetu:jalasetu "$RETI"
  install -m 644 "$SRC/systemd/rnsd.service" "$UNIT"
  systemctl daemon-reload
  systemctl enable rnsd.service
  systemctl restart rnsd.service

  say "6. Result"
  runuser -u jalasetu -- "$OPT/venv/bin/rnstatus" --config "$RETI"
  echo
  echo "Done. Settings: $ENVF   Reticulum: $RETI/config"
}

do_uninstall() {
  if [ "$(rnsd_state)" = ours ]; then
    say "Removing the rnsd service"
    systemctl disable --now rnsd.service || true
    rm -f "$UNIT"
    systemctl daemon-reload
  fi
  say "Removing the programs"
  rm -rf "$OPT"
  echo "Kept on purpose: $ETC, $RETI, $DATA and the user jalasetu (settings and identities)."
}

case "${1:-}" in
  check|install|uninstall) ;;
  *) sed -n '2,6p' "$0"; exit 2 ;;
esac
[ "$(id -u)" = 0 ] || die "Please run with sudo."
"do_$1"
