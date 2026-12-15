#!/usr/bin/env bash
# Add the samvada core next to jalasetu, as a second client of the same rnsd.
#
#   sudo ./install/samvada.sh check                look only, change nothing
#   sudo ./install/samvada.sh install              reachable from your network
#   sudo ./install/samvada.sh install --local      reachable from this machine only
#
# Two things samvada's own installer does not do, and both matter here:
#  1. rpc_key: samvada runs as another user, so it cannot read the key of rnsd.
#     Without it, status and path requests to the shared instance fail.
#  2. Start order: if samvada starts before rnsd, it becomes the shared instance
#     itself and rnsd loses the radios.
# Both are set up BEFORE samvada starts for the first time.
set -euo pipefail
umask 022

RELEASE=https://github.com/ffuhrnew
VERSION=0.1.0
SHA_arm64=25b43d2258a700b46b8e155d82826f69cb1e5c82150a9b2e455d2eb9d0b3c226
SHA_amd64=c5bfa97b7745779529f46ede04e09cfbbb346878054ab6ba6d9873bd6273fced
SHA_web=29043685a831a48c234ef7844e7115d6e20868c8573576e83e80e4fb556c98f7

RETI=/etc/reticulum
BASE=/opt/samvada
CONF=$BASE/reticulum/config
DROPIN=/etc/systemd/system/samvada.service.d/rnsd.conf
MARK="written by jalasetu"

say() { echo; echo "--- $* ---"; }
ok()  { echo "  ok    $*"; }
bad() { echo "  STOP  $*"; FAILED=1; }
die() { echo "ERROR: $*" >&2; exit 1; }

# Value of a key in rnsd's config (empty if not set).
rnsd_value() { sed -n "s/^[[:space:]]*$1[[:space:]]*=[[:space:]]*//p" "$RETI/config" | head -1; }

# The key clients need: the one from rnsd's config, else derived from its identity.
rpc_key() {
  local k; k=$(rnsd_value rpc_key)
  if [ -n "$k" ]; then echo "$k"
  else sha256sum "$RETI/storage/transport_identity" | cut -d' ' -f1; fi
}

# Is it really rnsd that holds the shared instance? (ss is read completely
# first: with pipefail, "ss | grep -q" can fail although there is a match.)
rnsd_owns() {
  local out name; out=$(ss -xlp); name=$(rnsd_value instance_name)
  grep -q "@rns/${name:-default}/rpc .*rnsd" <<<"$out"
}

do_check() {
  FAILED=""
  say "Checks"
  case "$(dpkg --print-architecture)" in
    arm64|amd64) ok "architecture $(dpkg --print-architecture)" ;;
    *) bad "samvada packages exist for arm64 and amd64 only" ;;
  esac
  if systemctl is-active --quiet rnsd; then ok "rnsd is running"; else bad "rnsd is not running"; fi
  if rnsd_owns; then ok "rnsd owns the shared instance"
  else bad "the shared instance is not owned by rnsd"; fi
  if [ -s "$RETI/storage/transport_identity" ]; then ok "identity of rnsd found"
  else bad "no $RETI/storage/transport_identity"; fi
  local v; v=$(/opt/jalasetu/venv/bin/python -c 'import RNS; print(RNS.__version__)' 2>/dev/null || true)
  if [ "$v" = 1.6.2 ]; then ok "Reticulum $v"
  else bad "rnsd runs Reticulum ${v:-unknown}, run 'sudo ./install/install.sh install' first"; fi
  if systemctl is-active --quiet samvada; then ok "samvada is already running (will be updated)"
  elif [ -n "$(ss -tlnH 'sport = :8000')" ]; then bad "port 8000 is used by another program"
  else ok "port 8000 is free"; fi
  if systemctl is-active --quiet jalasetu; then ok "bridge is running"
  else echo "  note  the bridge (jalasetu.service) is not running"; fi
  local free; free=$(df -Pm /opt | awk 'NR==2 {print $4}')
  if [ "$free" -ge 600 ]; then ok "${free} MB free"; else bad "only ${free} MB free on /opt"; fi
  echo "  info  $(free -m | awk '/^Mem:/ {print $7}') MB memory available"
  [ -z "$FAILED" ]
}

# Download to $TMP and compare with the checksum of the release.
fetch() {  # url, file, sha256
  curl -fsSL "$1" -o "$TMP/$2" || die "Download failed: $1"
  echo "$3  $TMP/$2" | sha256sum -c --quiet || die "$2 does not match the expected checksum."
}

do_install() {
  local listen=0.0.0.0
  [ "${1:-}" != --local ] || listen=127.0.0.1
  do_check || die "Fix the points marked STOP first."
  local arch sha; arch=$(dpkg --print-architecture); sha=SHA_$arch

  say "1. Connection to rnsd"
  id samvada >/dev/null 2>&1 || useradd --system --user-group --home-dir "$BASE" \
    --no-create-home --shell /usr/sbin/nologin samvada
  install -d -m 755 "$BASE" "$BASE/ui"
  install -d -m 750 -o samvada -g samvada "$BASE/reticulum"
  if [ -f "$CONF" ] && ! grep -q "$MARK" "$CONF"; then
    cp -p "$CONF" "$CONF.before-jalasetu"
    echo "  previous config saved as $CONF.before-jalasetu"
  fi
  ( umask 077
    {
      echo "# $MARK: samvada is a client of rnsd, interfaces belong to $RETI/config"
      echo "[reticulum]"
      echo "  share_instance = Yes"
      local k v
      for k in instance_name shared_instance_type shared_instance_port instance_control_port; do
        v=$(rnsd_value "$k"); [ -z "$v" ] || echo "  $k = $v"
      done
      echo "  rpc_key = $(rpc_key)"
      echo
      echo "[logging]"
      echo "  loglevel = 4"
      echo
      echo "[interfaces]"
    } > "$CONF" )
  chown samvada:samvada "$CONF"
  install -d -m 755 "$(dirname "$DROPIN")"
  printf '# %s\n[Unit]\nRequires=rnsd.service\nAfter=rnsd.service\n' "$MARK" > "$DROPIN"
  systemctl daemon-reload
  echo "  $CONF and start order written"

  say "2. samvada $VERSION and web UI"
  TMP=$(mktemp -d); chmod 755 "$TMP"; trap 'rm -rf "$TMP"' EXIT
  fetch "$RELEASE/samvada/releases/download/v$VERSION/samvada_${VERSION}_$arch.deb" samvada.deb "${!sha}"
  fetch "$RELEASE/samvada-web/releases/download/v$VERSION/samvada-web-dist.tar.gz" web.tgz "$SHA_web"
  apt-get update -q
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q "$TMP/samvada.deb"
  find "$BASE/ui" -mindepth 1 -delete
  tar -xzf "$TMP/web.tgz" -C "$BASE/ui" --no-same-owner

  say "3. Service"
  /usr/share/samvada/install-service.sh --listen "$listen"

  say "4. Result"
  local token status="" i
  token=$(sed -n 's/^SAMVADA_TOKEN=//p' "$BASE/samvada.env")
  for i in $(seq 1 60); do
    # the header goes through stdin so that the token is not in the process list
    status=$(echo "header = \"Authorization: Bearer $token\"" \
      | curl -fs -K - http://127.0.0.1:8000/api/v1/status) && break
    sleep 2
  done
  [ -n "$status" ] || die "samvada does not answer. See: journalctl -u samvada -n 40"
  echo "$status"
  echo
  if rnsd_owns; then ok "rnsd still owns the shared instance"
  else die "rnsd lost the shared instance."; fi
  echo
  echo "Open http://$([ "$listen" = 0.0.0.0 ] && hostname -I | awk '{print $1}' || echo 127.0.0.1):8000"
  echo "Token: $token"
}

case "${1:-}" in
  check|install) ;;
  *) sed -n '2,7p' "$0"; exit 2 ;;
esac
[ "$(id -u)" = 0 ] || die "Please run with sudo."
command=$1; shift
"do_$command" "$@"
