#!/usr/bin/env bash
# DVM Manager installer for Raspberry Pi OS, Debian and Ubuntu.
#
#   sudo ./install.sh --uart              Pi with a hotspot hat on the pins
#   sudo ./install.sh --local-only        server: web page only through an SSH tunnel
#
# Options:
#   --uart            free the Pi's serial port for the hat (needs a reboot)
#   --local-only      do not open the web page to the network
#   --port N          web page port (default 8443)
#   --binaries DIR    use dvmfne and dvmhost already built for this machine
# Safe to run again. It never touches your settings or keys.
set -euo pipefail

DVM_REPO=https://github.com/DVMProject/dvmhost
DVM_COMMIT=a5ccc51
UART=0 PORT=8443 LISTEN=0.0.0.0 BINARIES=
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
die() { echo "Stopped: $*" >&2; exit 1; }
say() { printf '\n==> %s\n' "$*"; }

while [ $# -gt 0 ]; do
  case $1 in
    --uart) UART=1 ;;
    --local-only) LISTEN=127.0.0.1 ;;
    --port) PORT=${2:-}; shift ;;
    --binaries) BINARIES=${2:-}; shift ;;
    -h|--help) sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) die "unknown option $1" ;;
  esac
  shift
done
[ "$(id -u)" = 0 ] || die "run it with sudo"
[[ $PORT =~ ^[0-9]+$ ]] && [ "$PORT" -ge 1024 ] && [ "$PORT" -le 65535 ] || die "the port must be 1024 to 65535"
command -v apt-get >/dev/null || die "this needs a Debian-based system"
command -v systemctl >/dev/null || die "this needs systemd"

say "Installing packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q python3 python3-cryptography sudo ca-certificates

say "Creating the dvm account and folders"
id dvm >/dev/null 2>&1 || useradd --system --home-dir /etc/dvm --shell /usr/sbin/nologin dvm
if getent group dialout >/dev/null; then usermod -aG dialout dvm; fi
install -d -o dvm -g dvm -m 700 /etc/dvm /var/log/dvm
install -d -m 755 /opt/dvm /opt/dvm/bin

if [ -n "$BINARIES" ]; then
  for b in dvmfne dvmhost; do
    [ -x "$BINARIES/$b" ] || die "$BINARIES/$b is missing"
    install -m 755 "$BINARIES/$b" "/opt/dvm/bin/$b"
  done
elif [ "$(cat /opt/dvm/bin/commit 2>/dev/null)" != "$DVM_COMMIT" ]; then
  say "Building DVM from source. This is the slow part on a Pi."
  apt-get install -y -q git cmake g++ make libssl-dev zlib1g-dev
  SRC=$(mktemp -d /var/tmp/dvm-build.XXXXXX)
  trap 'rm -rf "$SRC"' EXIT
  git clone -q "$DVM_REPO" "$SRC/dvmhost"
  git -C "$SRC/dvmhost" checkout -q "$DVM_COMMIT"
  cmake -S "$SRC/dvmhost" -B "$SRC/build" -DENABLE_TUI_SUPPORT=0 -DCMAKE_BUILD_TYPE=Release >/dev/null
  # about 1 GB of memory per compile job
  mem=$(awk '/MemAvailable/{print int($2/1000000)}' /proc/meminfo); jobs=$(nproc)
  [ "$mem" -lt "$jobs" ] && jobs=$((mem > 0 ? mem : 1))
  cmake --build "$SRC/build" --target dvmfne dvmhost -j "$jobs"
  for b in dvmfne dvmhost; do install -m 755 "$SRC/build/$b" "/opt/dvm/bin/$b"; done
  echo "$DVM_COMMIT" > /opt/dvm/bin/commit
fi

say "Installing DVM Manager"
rm -rf /opt/dvm/manager.new
install -d -m 755 /opt/dvm/manager.new
cp -r "$HERE/dvm_manager.py" "$HERE/dvmm" "$HERE/static" "$HERE/templates" /opt/dvm/manager.new/
chown -R root:root /opt/dvm/manager.new
chmod -R u=rwX,go=rX /opt/dvm/manager.new
rm -rf /opt/dvm/manager
mv /opt/dvm/manager.new /opt/dvm/manager

# The web page runs as dvm, and may only start and stop these two programs.
SUDO=$(mktemp)
{
  printf 'dvm ALL=(root) NOPASSWD:'
  sep=' '
  for a in start stop restart; do for u in dvmfne dvmhost; do printf '%s/usr/bin/systemctl %s %s' "$sep" "$a" "$u"; sep=', '; done; done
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

unit() { # name, description, config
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
ExecStart=/opt/dvm/bin/$1 -f -c $3
StandardOutput=null
Restart=on-failure
RestartSec=5
LimitCORE=0
PrivateTmp=yes
ProtectHome=yes
ProtectSystem=full
ReadWritePaths=/etc/dvm /var/log/dvm
NoNewPrivileges=yes
UNIT
}
unit dvmfne "DVM FNE (network core and KMF)" /run/dvm/fne-config.yml
unit dvmhost "DVM host (hotspot or repeater)" /etc/dvm/config.yml

cat > /etc/cron.daily/dvm-logs <<'CRON'
#!/bin/sh
find /var/log/dvm -type f -name '*.log' -mtime +14 -delete
CRON
chmod 755 /etc/cron.daily/dvm-logs

REBOOT=0
if [ "$UART" = 1 ]; then
  say "Freeing the serial port for the hat"
  BOOT=/boot/firmware; [ -f $BOOT/config.txt ] || BOOT=/boot
  [ -f $BOOT/config.txt ] && [ -f $BOOT/cmdline.txt ] || die "--uart only works on a Raspberry Pi"
  [ -f $BOOT/config.txt.before-dvm ] || cp $BOOT/config.txt $BOOT/config.txt.before-dvm
  [ -f $BOOT/cmdline.txt.before-dvm ] || cp $BOOT/cmdline.txt $BOOT/cmdline.txt.before-dvm
  for l in enable_uart=1 dtoverlay=disable-bt; do
    grep -qx "$l" $BOOT/config.txt || printf '\n[all]\n%s\n' "$l" >> $BOOT/config.txt
  done
  sed -i -E 's/console=(serial0|ttyAMA0),[0-9]+ ?//g' $BOOT/cmdline.txt
  systemctl disable --now hciuart.service bluetooth.service >/dev/null 2>&1 || true
  systemctl mask serial-getty@ttyAMA0.service >/dev/null 2>&1 || true
  REBOOT=1
fi

say "Starting"
systemctl daemon-reload
systemctl enable dvm-manager >/dev/null
systemctl restart dvm-manager
for _ in $(seq 20); do [ -f /etc/dvm/setup-code ] || [ -f /etc/dvm/manager.json ] && break; sleep 0.5; done

IP=$(hostname -I 2>/dev/null | awk '{print $1}')
echo
if [ "$LISTEN" = 127.0.0.1 ]; then
  echo "On your own computer run:  ssh -L $PORT:127.0.0.1:$PORT you@this-server"
  echo "Then open                  https://127.0.0.1:$PORT"
else
  echo "Open  https://${IP:-this-machine}:$PORT"
fi
echo "Your browser will warn about the certificate once. That is expected, because this machine made its own."
if ! grep -q '"admin"' /etc/dvm/manager.json 2>/dev/null && [ -f /etc/dvm/setup-code ]; then
  echo "Setup code:  $(cat /etc/dvm/setup-code)"
fi
if [ $REBOOT = 1 ]; then echo "Reboot first, so the hat gets its serial port:  sudo reboot"; fi
