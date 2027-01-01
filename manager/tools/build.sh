#!/usr/bin/env bash
# build.sh COMMIT OUT: build DVM and the pretend radio for the tests.
set -euo pipefail
COMMIT=$1; mkdir -p "$2"; OUT=$(cd "$2" && pwd); HERE=$(cd "$(dirname "$0")/.." && pwd)
[[ $COMMIT =~ ^[0-9a-f]{40}$ ]] || { echo "bad commit"; exit 1; }
sudo apt-get update -q
sudo apt-get install -y -q git cmake g++ make libssl-dev zlib1g-dev python3-cryptography
W=$(mktemp -d)
git clone -q https://github.com/DVMProject/dvmhost "$W/dvmhost"
git -C "$W/dvmhost" checkout -q "$COMMIT"
# the same fix dvm-job makes
sed -i '/^UInt8Array Assembler::assemble(/,/^}/{/assert(pduUserData != nullptr);/d}' "$W/dvmhost/src/common/p25/data/Assembler.cpp"
cmake -S "$W/dvmhost" -B "$W/dvmhost/build" -DENABLE_TUI_SUPPORT=0 -DCMAKE_BUILD_TYPE=Release >/dev/null
cmake --build "$W/dvmhost/build" --target dvmfne dvmhost dvmbridge dvmpatch -j "$(nproc)" | grep -E '^\[100%\]|rror' || true
cd "$W/dvmhost/build"
g++ -O1 -std=c++14 -w -DASIO_STANDALONE -DDVMCOMMON_STATIC -DENABLE_SSL -I../src -I_deps/asio-src/asio/include "$HERE/tests/radio.cpp" -o "$OUT/radio" libdvmcommon.a -lssl -lcrypto -lutil -lpthread
cp dvmfne dvmhost dvmbridge dvmpatch "$OUT/"
