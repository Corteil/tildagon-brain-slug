#!/bin/bash
# Update the TiDAL's firmware through dev (usbhost, TiDAL in J8 running Brain Slug
# rev 11+), into its spare app slot. Dev can't hold a whole micropython.bin, so it
# goes over in parts of PART_KB: copy a part to dev, run tildagon/fw_update.py there
# (dev's USB drops while it sends), wait for its log, next part.
#   tools/fw_update_tidal.sh <micropython.bin> [DRY]
# DRY sends and checks everything but writes nothing to the TiDAL's flash. Without
# DRY the new slot is set to boot; the TiDAL starts it on its next reset (send RESET,
# e.g. tildagon/usb_ask.py with RESET in /usb_ask.txt). Rollback is on in its
# bootloader: a firmware that fails before boot.py marks it valid is swapped back.
set -e
cd "$(dirname "$0")/.."
BIN=$1; DRY=$2
[ -f "$BIN" ] || { echo "usage: $0 micropython.bin [DRY]"; exit 1; }
PORT=/dev/serial/by-id/usb-Electromagnetic_Field_TiLDAGON_7c4fad337ac00000-if00
PART_KB=448
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
SIZE=$(stat -c %s "$BIN"); SHA=$(sha256sum "$BIN" | cut -c1-64)
split -b ${PART_KB}k -d "$BIN" "$WORK/part"
PARTS=("$WORK"/part*)
echo "$BIN: $SIZE bytes, sha256 $SHA, ${#PARTS[@]} parts ${DRY:+(DRY)}"
mp() { timeout 120 mpremote connect "$PORT" resume "$@"; }
mp fs cp -f tildagon/slug_update.py :/slug_update.py >/dev/null
mp fs cp -f tildagon/slug_push.py :/slug_push.py >/dev/null
mp fs cp -f tildagon/badge_screen.py :/badge_screen.py >/dev/null
OFFSET=0; T0=$(date +%s)
for i in "${!PARTS[@]}"; do
    P=${PARTS[$i]}
    JOB=""
    [ "$i" -eq 0 ] && JOB="BEGIN $SIZE $SHA $DRY"$'\n'
    JOB+="PART $OFFSET"$'\n'
    [ "$i" -eq $((${#PARTS[@]} - 1)) ] && JOB+="END"$'\n'
    printf '%s' "$JOB" > "$WORK/job.txt"
    mp exec "import os
try:
    os.remove('/fw_part.bin')
except OSError:
    pass" >/dev/null
    mp fs cp -f "$P" :/fw_part.bin >/dev/null
    mp fs cp -f "$WORK/job.txt" :/fw_job.txt >/dev/null
    timeout 900 mpremote connect "$PORT" resume run tildagon/fw_update.py >/dev/null 2>&1 || true
    out=""
    for t in $(seq 120); do
        sleep 2
        if [ -e "$PORT" ] && out=$(mp fs cat /fw_update.log 2>/dev/null) && grep -q " done" <<<"$out"; then break; fi
        out=""
    done
    echo "--- part $((i + 1))/${#PARTS[@]}"; echo "$out" | grep -v "^$"
    grep -q "error\|ERR" <<<"$out" && { echo "stopped"; exit 1; }
    [ -z "$out" ] && { echo "no result from dev"; exit 1; }
    OFFSET=$((OFFSET + $(stat -c %s "$P")))
done
mp exec "import os
os.remove('/fw_part.bin')" >/dev/null 2>&1 || true
echo "all parts in $(( $(date +%s) - T0 )) s"
