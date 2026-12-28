#!/bin/bash
# Run a usbhost script on dev (its USB drops while the host runs) and show its log.
#   tools/run_on_dev.sh tildagon/usb_bench.py /usb_bench.log [helper files to copy first...]
SCRIPT=$1; LOG=$2; shift 2
PORT=/dev/serial/by-id/usb-Electromagnetic_Field_TiLDAGON_7c4fad337ac00000-if00
for f in "$@"; do timeout 30 mpremote connect $PORT resume fs cp -f "$f" ":/$(basename "$f")" >/dev/null; done
timeout 600 mpremote connect $PORT resume run "$SCRIPT" >/dev/null 2>&1
for i in $(seq 90); do
    sleep 2
    [ -e $PORT ] && out=$(timeout 30 mpremote connect $PORT resume fs cat "$LOG" 2>/dev/null) && grep -q "^done" <<<"$out" && { echo "$out"; exit 0; }
done
echo "no result"; exit 1
