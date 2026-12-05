#!/bin/bash
# Update the TiDAL's Brain Slug app through a Tildagon (dev: over USB in J8).
#   tools/update_tidal.sh [badge serial port] [files...]
# Default port: dev (7c4fad); default files: the whole app (badge2022/brain_slug/*).
# Copies the files to the badge's /slug_update/ one per mpremote call, runs
# slug_update.py there, waits, and shows its log.
set -e
cd "$(dirname "$0")/.."
PORT=${1:-/dev/serial/by-id/usb-Electromagnetic_Field_TiLDAGON_7c4fad337ac00000-if00}
shift || true
FILES=("$@")
[ ${#FILES[@]} -eq 0 ] && FILES=(badge2022/brain_slug/*.py badge2022/brain_slug/*.json badge2022/brain_slug/slug.bin)
mp() { timeout 60 mpremote connect "$PORT" resume "$@"; }
mp exec "import os
try:
    os.mkdir('/slug_update')
except OSError:
    pass
for n in os.listdir('/slug_update'):
    os.remove('/slug_update/' + n)" >/dev/null
for f in "${FILES[@]}"; do mp fs cp "$f" ":/slug_update/$(basename "$f")" >/dev/null; echo "on badge: $(basename "$f")"; done
mp fs cp tildagon/slug_push.py :/slug_push.py >/dev/null
mp fs cp tildagon/slug_update.py :/slug_update.py >/dev/null
mp run --no-follow tildagon/slug_update.py >/dev/null 2>&1 || true   # USB drops at once
echo "running on the badge..."
for i in $(seq 60); do
    sleep 2
    if [ -e "$PORT" ] && out=$(mp fs cat /slug_update.log 2>/dev/null) && grep -q " done" <<<"$out"; then
        echo "$out"; grep -q "back: True" <<<"$out" && exit 0 || exit 1
    fi
done
echo "no result after 2 minutes"; exit 1
