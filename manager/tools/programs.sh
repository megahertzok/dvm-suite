#!/usr/bin/env bash
# programs.sh OUT: build the DVM programs that machines download, as OUT/dvm-ARCH.tar.gz.
# Meant for an empty Debian 12 container, so they run on Debian 12 and later,
# Raspberry Pi OS 12 and later, and Ubuntu 24.04 and later.
set -euo pipefail
mkdir -p "$1"; OUT=$(cd "$1" && pwd); HERE=$(cd "$(dirname "$0")/.." && pwd)
COMMIT=$(sed -n 's/^DVM_COMMIT=\([0-9a-f]*\).*/\1/p' "$HERE/dvm-job")
FIXES=$(sed -n 's/^FIXES=\([0-9]*\).*/\1/p' "$HERE/dvm-job")
[[ $COMMIT =~ ^[0-9a-f]{40}$ && $FIXES =~ ^[0-9]+$ ]] || { echo "cannot read dvm-job"; exit 1; }
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q git ca-certificates cmake g++ make libssl-dev zlib1g-dev
W=/build; rm -rf "$W"; git clone -q https://github.com/DVMProject/dvmhost "$W/dvmhost"
git -C "$W/dvmhost" checkout -q "$COMMIT"
for f in $(ls "$HERE"/fixes/*.patch | sort -V); do git -C "$W/dvmhost" apply "$f"; echo "Applied $(basename "$f")"; done
# The same source gives the same bytes, so machines can tell which programs really changed.
SOURCE_DATE_EPOCH=$(git -C "$W/dvmhost" log -1 --format=%ct); export SOURCE_DATE_EPOCH
cmake -S "$W/dvmhost" -B "$W/build" -DENABLE_TUI_SUPPORT=0 -DCMAKE_BUILD_TYPE=Release >/dev/null
cmake --build "$W/build" --target dvmfne dvmhost dvmbridge dvmpatch -j "$(nproc)" 2>&1 | grep -E '^\[ *[0-9]*0%\]|[Ee]rror|\*\*\*'
P=$(mktemp -d)
for b in dvmfne dvmhost dvmbridge dvmpatch; do
  strip -o "$P/$b" "$W/build/$b"
  if ldd "$P/$b" | grep 'not found'; then exit 1; fi
done
# dvmhost is GPL-2.0, so its license and the exact source go with it
cp "$W/dvmhost/LICENSE" "$P/LICENSE"
mkdir "$P/fixes"; cp "$HERE"/fixes/*.patch "$P/fixes/"
cat > "$P/SOURCE.txt" <<TXT
DVM programs by DVMProject, GPL-2.0. https://github.com/DVMProject/dvmhost
Source: commit $COMMIT with the patches in fixes/ applied in order.
Built by manager/tools/programs.sh in https://github.com/megahertzok/dvm-suite
TXT
tar --sort=name --owner=0 --group=0 --numeric-owner --mtime="@$SOURCE_DATE_EPOCH" -C "$P" -c dvmfne dvmhost dvmbridge dvmpatch LICENSE SOURCE.txt fixes | gzip -9n > "$OUT/dvm-$(dpkg --print-architecture).tar.gz"
ls -l "$OUT"
