#!/usr/bin/env bash
# Run the Huitzil tour on the user's display with the tour's own window layout and speed. The tour itself lives in
# nbneo (lua/training/tours/huitzil.lua, merged 2026-09-21 as 83cb814); this keeps the layout/config and the launch.
#   [HUD=1] probes/nbneo/tour/run.sh [nbneo checkout] [display]      (HUD=1 keeps the in-fight HUD; hidden by default)
# The shell writes its settings back on exit, so the tour config is copied to a temp dir first and the repo
# copy stays clean. Never strips DISPLAY: this one is meant to be watched.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
NB=${1:-$HOME/dev/anita/nbneo-rr}; DISP=${2:-:1}
TMP=$(mktemp -d /tmp/huitzil-tour.XXXX); cp "$HERE"/huitzil-tour.conf "$HERE"/layout.ini "$TMP"/
cd "$NB" && unset I3SOCK SWAYSOCK && DISPLAY=$DISP exec ./build/nbneo-gui --set vsavjx --rom-dir "$HOME/ROMs" \
  --config "$TMP/huitzil-tour.conf" --script lua/training/tours/huitzil.lua
