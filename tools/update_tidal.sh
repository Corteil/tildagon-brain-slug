#!/bin/bash
# Update the TiDAL's Brain Slug app through a Tildagon (dev: over USB in J8).
#   tools/update_tidal.sh [badge serial port] [files...]
# Default port: dev (7c4fad, USB in J8); a stock badge uses the TiDAL's Wi-Fi. Default files: the whole app (badge2022/brain_slug/*).
# Copies the files to the badge's /slug_files/ one per mpremote call, runs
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
    os.mkdir('/slug_files')
except OSError:
    pass
for n in os.listdir('/slug_files'):
    os.remove('/slug_files/' + n)" >/dev/null
for f in "${FILES[@]}"; do mp fs cp -f "$f" ":/slug_files/$(basename "$f")" >/dev/null; echo "on badge: $(basename "$f")"; done
mp fs cp -f tildagon/slug_push.py :/slug_push.py >/dev/null
mp fs cp -f tildagon/badge_screen.py :/badge_screen.py >/dev/null
mp fs cp -f tildagon/slug_update.py :/slug_update.py >/dev/null
mp fs cp -f tildagon/brainslug_wifi.py :/brainslug_wifi.py >/dev/null   # stock badges: Wi-Fi link
mp fs cp -f tildagon/brainslug_espnow.py :/brainslug_espnow.py >/dev/null   # and ESP-NOW
mp fs cp -f tildagon/espnow_radio.py :/espnow_radio.py >/dev/null
echo "running on the badge..."
# Follow the run to its end: on a stock badge USB stays up, and reading the log while
# it runs would interrupt it. On dev USB drops at once (host mode), so this returns
# early and the loop below waits for the badge to come back.
timeout 600 mpremote connect "$PORT" resume run tildagon/slug_update.py >/dev/null 2>&1 || true
for i in $(seq 60); do
    sleep 2
    if [ -e "$PORT" ] && out=$(mp fs cat /slug_update.log 2>/dev/null) && grep -q " done" <<<"$out"; then
        echo "$out"; grep -q "back: True" <<<"$out" && exit 0 || exit 1
    fi
done
echo "no result after 2 minutes"; exit 1
