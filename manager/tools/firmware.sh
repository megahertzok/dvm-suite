#!/usr/bin/env bash
# firmware.sh OUT: build the hat firmware from DVMProject's source, unmodified.
# Same commit, same compiler, same bytes as firmware/ (made with gcc-arm-none-eabi 13.2).
set -euo pipefail
HERE=$(cd "$(dirname "$0")/.." && pwd); mkdir -p "$1"; OUT=$(cd "$1" && pwd)
get() { python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])' "$HERE/firmware/firmware.json" "$1"; }
sudo apt-get update -q
sudo apt-get install -y -q git make gcc-arm-none-eabi libnewlib-arm-none-eabi libstdc++-arm-none-eabi-newlib
W=$(mktemp -d); git clone -q "$(get source)" "$W/fw"; cd "$W/fw"; git checkout -q "$(get commit)"
git submodule update -q --init STM32F10X_Platform
SOURCE_DATE_EPOCH=$(git log -1 --format=%ct); export SOURCE_DATE_EPOCH
for b in MMDVM_HS_Hat:mmdvm-hs-hat MMDVM_HS_Dual_Hat:mmdvm-hs-hat-dual; do
  make -s -f Makefile.STM32FX clean > /dev/null
  make -f Makefile.STM32FX "${b#*:}" > "$OUT/build.log" 2>&1 || { tail "$OUT/build.log"; exit 1; }
  cp dvm-firmware-hs_f1.bin "$OUT/${b%%:*}.bin"
done
sha256sum "$OUT"/*.bin
