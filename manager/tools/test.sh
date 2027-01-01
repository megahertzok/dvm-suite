#!/usr/bin/env bash
# test.sh BIN: every test, against the DVM programs in BIN.
set -euo pipefail
BIN=$(cd "$1" && pwd); cd "$(dirname "$0")/.."
python3 -c 'import cryptography' 2>/dev/null || { sudo apt-get update -q; sudo apt-get install -y -q python3-cryptography; }
for f in install.sh dvm-job tools/*.sh; do bash -n "$f"; done
python3 tests/test_tracker.py
python3 tests/test_board.py
command -v stm32flash >/dev/null || sudo apt-get install -y -q stm32flash
python3 tests/test_flash.py
python3 tests/test_live.py "$BIN"
python3 tests/test_hat.py "$BIN" "$BIN/air"
sudo python3 tests/test_suite.py "$BIN" "$BIN/radio"
