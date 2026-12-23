#!/usr/bin/env bash
# live.sh -- drive probes/nbneo/live-loop.lua: one long-lived nbneo that runs probe chunks on command.
#   live.sh start            launch nbneo-gui offscreen with the loop (log: $LIVE_DIR/nbneo.log)
#   live.sh run CHUNK.lua    send a chunk, wait for it, print its output (exit 1 if it errored or timed out)
#   live.sh status | stop
# LIVE_DIR defaults to $CLAUDE_JOB_DIR/tmp/live (or /tmp/gouki-live); NBNEO_DIR to ~/dev/anita/nbneo-rr.
set -u
LIVE_DIR="${LIVE_DIR:-${CLAUDE_JOB_DIR:-/tmp}/tmp/live}"
NBNEO_DIR="${NBNEO_DIR:-$HOME/dev/anita/nbneo-rr}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TIMEOUT="${LIVE_TIMEOUT:-600}"
mkdir -p "$LIVE_DIR/out"
case "${1:-}" in
  start)
    rm -f "$LIVE_DIR/cmd" "$LIVE_DIR/status"
    (cd "$NBNEO_DIR" && LIVE_DIR="$LIVE_DIR" env -u DISPLAY SDL_VIDEODRIVER=offscreen \
       nohup ./build/nbneo-gui --set vsavj --rom-dir "$HOME/ROMs" --script "$HERE/live-loop.lua" \
       > "$LIVE_DIR/nbneo.log" 2>&1 & echo $! > "$LIVE_DIR/pid")
    for _ in $(seq 1 120); do [ -f "$LIVE_DIR/status" ] && break; sleep 0.5; done
    cat "$LIVE_DIR/status" 2>/dev/null || { echo "live loop did not start; see $LIVE_DIR/nbneo.log"; exit 1; } ;;
  run)
    chunk="$(realpath "${2:?chunk path}")"
    id="$(date +%s%N)"
    echo "run $id $chunk" > "$LIVE_DIR/cmd"
    for _ in $(seq 1 $((TIMEOUT * 10))); do
      if [ -f "$LIVE_DIR/out/$id.txt" ] && grep -q "^DONE $id" "$LIVE_DIR/out/$id.txt"; then
        cat "$LIVE_DIR/out/$id.txt"; grep -q "^DONE $id ok" "$LIVE_DIR/out/$id.txt"; exit $?
      fi
      kill -0 "$(cat "$LIVE_DIR/pid")" 2>/dev/null || { echo "live loop died; see $LIVE_DIR/nbneo.log"; exit 1; }
      sleep 0.1
    done
    echo "timed out after ${TIMEOUT}s (run $id)"; exit 1 ;;
  status) cat "$LIVE_DIR/status" 2>/dev/null; kill -0 "$(cat "$LIVE_DIR/pid" 2>/dev/null)" 2>/dev/null && echo alive || echo dead ;;
  stop) echo quit > "$LIVE_DIR/cmd"; sleep 1; kill "$(cat "$LIVE_DIR/pid")" 2>/dev/null; echo stopped ;;
  *) sed -n '2,6p' "$0"; exit 2 ;;
esac
