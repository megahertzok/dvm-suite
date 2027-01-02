#!/usr/bin/env bash
# DVM Manager installer for Raspberry Pi OS, Debian and Ubuntu.
#
#   sudo ./install.sh
#
# This installs only the manager, which takes a minute. Open its page and it
# installs the rest: the FNE, dvmhost, the bridge and the patch.
#
# Options:
#   --join CODE       join a DVM Center, and run the rest of the setup from there
#   --local-only      do not open the web page to the network (use an SSH tunnel)
#   --port N          web page port (default 8443)
#   --binaries DIR    use DVM programs already built for this machine
# Safe to run again. It never touches your settings or keys.
set -euo pipefail

main() {
BINARIES= JOIN=
# run again, it keeps the port and --local-only from last time
was() { sed -n "s/^ExecStart=.*--$1 \([^ ]*\).*/\1/p" /etc/systemd/system/dvm-manager.service 2>/dev/null | head -1 || true; }
PORT=$(was port) LISTEN=$(was listen); PORT=${PORT:-8443} LISTEN=${LISTEN:-0.0.0.0}
HERE=${DVM_SRC:-$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)}
die() { echo "Stopped: $*" >&2; exit 1; }
say() { printf '\n==> %s\n' "$*"; }

while [ $# -gt 0 ]; do
  case $1 in
    --join) JOIN=${2:-}; shift ;;
    --local-only) LISTEN=127.0.0.1 ;;
    --port) PORT=${2:-}; shift ;;
    --binaries) BINARIES=${2:-}; shift ;;
    -h|--help) sed -n '2,16p' "$HERE/install.sh" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) die "unknown option $1" ;;
  esac
  shift
done
[ "$(id -u)" = 0 ] || die "run it with sudo"
[[ $PORT =~ ^[0-9]+$ ]] && [ "$PORT" -ge 1024 ] && [ "$PORT" -le 65535 ] || die "the port must be 1024 to 65535"
[[ $JOIN =~ ^[A-Za-z0-9._-]*$ ]] || die "that center code is not valid"
command -v apt-get >/dev/null || die "this needs a Debian-based system"
command -v systemctl >/dev/null || die "this needs systemd"

say "Installing packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q python3 python3-cryptography sudo ca-certificates

say "Creating the dvm account and folders"
id dvm >/dev/null 2>&1 || useradd --system --home-dir /etc/dvm --shell /usr/sbin/nologin dvm
for g in dialout audio; do if getent group $g >/dev/null; then usermod -aG $g dvm; fi; done
install -d -o dvm -g dvm -m 700 /etc/dvm /var/log/dvm
install -d -m 755 /opt/dvm /opt/dvm/bin /var/log/dvm-job
if [ -n "$BINARIES" ]; then
  for b in dvmfne dvmhost dvmbridge dvmpatch; do
    if [ -x "$BINARIES/$b" ]; then install -m 755 "$BINARIES/$b" "/opt/dvm/bin/$b"; fi
  done
fi

say "Installing DVM Manager"
rm -rf /opt/dvm/manager.new
install -d -m 755 /opt/dvm/manager.new
cp -r "$HERE/dvm_manager.py" "$HERE/dvmm" "$HERE/static" "$HERE/templates" "$HERE/guides" "$HERE/fixes" "$HERE/firmware" "$HERE/hat_flash.py" "$HERE/cli.py" "$HERE/dvm-job" "$HERE/changes.json" "$HERE/programs.json" "$HERE/install.sh" /opt/dvm/manager.new/
# where it came from, so the Updates page can get the next version
if command -v git >/dev/null && V=$(git -c safe.directory='*' -C "$HERE" rev-parse HEAD 2>/dev/null); then
  echo "$V" > /opt/dvm/manager.new/VERSION
  git -c safe.directory='*' -C "$HERE" log -1 --format=%cs > /opt/dvm/manager.new/VERSION_DATE
  echo "$HERE" > /opt/dvm/source
fi
chown -R root:root /opt/dvm/manager.new
chmod -R u=rwX,go=rX /opt/dvm/manager.new
chmod 755 /opt/dvm/manager.new/dvm-job
rm -rf /opt/dvm/manager
mv /opt/dvm/manager.new /opt/dvm/manager

# sudo dvm-manager reset-password
cat > /usr/local/sbin/dvm-manager <<'CLI'
#!/bin/sh
exec /usr/bin/python3 -I /opt/dvm/manager/cli.py "$@"
CLI
chmod 755 /usr/local/sbin/dvm-manager

# The web page runs as dvm. This is everything it may do as root: start and stop
# the DVM programs, and run the fixed jobs in dvm-job.
SUDO=$(mktemp)
{
  printf 'dvm ALL=(root) NOPASSWD:'
  sep=' '
  for a in start stop restart; do for u in dvmfne dvmhost dvmbridge dvmpatch; do printf '%s/usr/bin/systemctl %s %s' "$sep" "$a" "$u"; sep=', '; done; done
  for j in install uart reboot firmware check manager tunnel-on tunnel-off; do printf ', /usr/bin/systemctl start --no-block dvm-job@%s.service' "$j"; done
  echo
} > "$SUDO"
visudo -cqf "$SUDO" || die "could not make a valid sudo rule"
install -m 440 "$SUDO" /etc/sudoers.d/dvm-manager
rm -f "$SUDO"

# /run is memory, so the unlocked config is gone at power-off. Core dumps are
# off because they could write keys to disk.
cat > /etc/systemd/system/dvm-manager.service <<UNIT
[Unit]
Description=DVM Manager web interface
After=network-online.target
Wants=network-online.target

[Service]
User=dvm
Group=dvm
RuntimeDirectory=dvm
RuntimeDirectoryMode=0700
RuntimeDirectoryPreserve=yes
ExecStart=/usr/bin/python3 /opt/dvm/manager/dvm_manager.py --listen $LISTEN --port $PORT
Restart=on-failure
RestartSec=3
LimitCORE=0
PrivateTmp=yes
ProtectHome=yes

[Install]
WantedBy=multi-user.target
UNIT

cat > /etc/systemd/system/dvm-job@.service <<UNIT
[Unit]
Description=DVM Manager job: %i

[Service]
Type=oneshot
ExecStart=/opt/dvm/manager/dvm-job %i
UNIT

cat > /etc/systemd/system/dvm-tunnel.service <<'UNIT'
# Remote access. Off until it is set up on the Remote access page.
[Unit]
Description=DVM Manager Cloudflare tunnel
After=network-online.target dvm-manager.service
Wants=network-online.target
StartLimitIntervalSec=0

[Service]
Type=notify
DynamicUser=yes
LoadCredential=token:/etc/dvm-tunnel/token
ExecStart=/usr/bin/cloudflared --no-autoupdate tunnel run --token-file %d/token
TimeoutStartSec=60
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
UNIT

unit() { # name, description, config, extra lines
  cat > "/etc/systemd/system/$1.service" <<UNIT
# Started by DVM Manager, not at boot by itself.
[Unit]
Description=$2
After=network-online.target dvm-manager.service
ConditionPathExists=$3

[Service]
User=dvm
Group=dvm
WorkingDirectory=/etc/dvm
ExecStart=/opt/dvm/bin/$1 -f ${5:-}-c $3
StandardOutput=null
Restart=on-failure
RestartSec=5
LimitCORE=0
PrivateTmp=yes
ProtectHome=yes
ProtectSystem=full
ReadWritePaths=/etc/dvm /var/log/dvm
NoNewPrivileges=yes
${4:-}
UNIT
}
# The FNE needs one network right, to make its tunnel for rekeying over IP. It does not run as root.
unit dvmfne "DVM FNE (network core and KMF)" /run/dvm/fne-config.yml $'AmbientCapabilities=CAP_NET_ADMIN\nCapabilityBoundingSet=CAP_NET_ADMIN'
unit dvmhost "DVM host (hotspot, repeater or V.24 station)" /etc/dvm/config.yml
unit dvmbridge "DVM bridge (analog audio)" /etc/dvm/bridge-config.yml $'Environment=IN=0 OUT=0\nEnvironmentFile=-/etc/dvm/bridge.env' '-i ${IN} -o ${OUT} '
unit dvmpatch "DVM patch (talkgroup patch)" /etc/dvm/patch-config.yml
echo tun > /etc/modules-load.d/dvm.conf
modprobe tun 2>/dev/null || true

cat > /etc/cron.daily/dvm-logs <<'CRON'
#!/bin/sh
find /var/log/dvm -type f -name '*.log' -mtime +14 -delete
CRON
chmod 755 /etc/cron.daily/dvm-logs

if [ -n "$JOIN" ]; then
  (umask 077; echo "$JOIN" > /etc/dvm/suite-code)
  chown dvm:dvm /etc/dvm/suite-code
fi

say "Starting"
systemctl daemon-reload
systemctl enable dvm-manager >/dev/null
systemctl restart dvm-manager
for _ in $(seq 20); do [ -f /etc/dvm/setup-code ] || [ -f /etc/dvm/manager.json ] && break; sleep 0.5; done

IP=$(hostname -I 2>/dev/null | awk '{print $1}')
echo
if [ -n "$JOIN" ]; then echo "This machine is joining your DVM Center. Open All machines there to finish."; echo; fi
if [ "$LISTEN" = 127.0.0.1 ]; then
  echo "On your own computer run:  ssh -L $PORT:127.0.0.1:$PORT you@this-machine"
  echo "Then open                  https://127.0.0.1:$PORT"
else
  echo "Open  https://${IP:-this-machine}:$PORT"
fi
echo "Your browser will warn about the certificate once. That is expected, because this machine made its own."
if ! grep -q '"admin"' /etc/dvm/manager.json 2>/dev/null && [ -f /etc/dvm/setup-code ]; then
  echo "Setup code:  $(cat /etc/dvm/setup-code)"
fi
}
main "$@"
