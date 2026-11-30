#!/bin/bash
# Single-job lock for a browser automation driver. One browser job at a time.
# The watchdog never restarts the browser while a valid lock is held.
#
#   browser-lock.sh acquire <label> [timeout_s]  wait up to timeout_s (default 0) for the lock.
#                                                Re-acquiring from the same owner refreshes the heartbeat.
#   browser-lock.sh release [label]              drop the lock if this owner (or this label) holds it.
#   browser-lock.sh status                       print the lock; exit 0 if valid, 1 otherwise.
#
# Owner is the caller's PID (PPID), or $BROWSER_LOCK_PID if set.
# A lock is stale when its pid is dead or its heartbeat is older than 20 minutes.
# Long jobs must re-run `acquire` (heartbeat) at least every 20 minutes, e.g. once per item.
AGENT_HOME="${AGENT_HOME:-$HOME/agent-ops}"
LOCK="${BROWSER_LOCK_FILE:-$AGENT_HOME/browser.lock}"
STALE=1200
OWNER=${BROWSER_LOCK_PID:-$PPID}

field() { sed -n "s/^$1=//p" "$LOCK" 2>/dev/null | head -1; }

valid() {
  [ -f "$LOCK" ] || return 1
  local pid hb now
  pid=$(field pid); hb=$(field heartbeat); now=$(date +%s)
  [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null || return 1
  [ -n "$hb" ] && [ $((now - hb)) -lt $STALE ] || return 1
  return 0
}

human() { date -r "$1" '+%Y-%m-%d %H:%M:%S' 2>/dev/null || date -d "@$1" '+%Y-%m-%d %H:%M:%S'; }  # BSD or GNU

write_lock() {  # $1 label, $2 start, $3 "refresh" to overwrite
  local tmp="$LOCK.$$"
  printf 'pid=%s\nlabel=%s\nstart=%s\nheartbeat=%s\nstart_human=%s\n' \
    "$OWNER" "$1" "$2" "$(date +%s)" "$(human "$2")" > "$tmp"
  if [ "$3" = refresh ]; then mv -f "$tmp" "$LOCK"; return 0; fi
  if ln "$tmp" "$LOCK" 2>/dev/null; then rm -f "$tmp"; return 0; fi   # hard link fails if LOCK exists: atomic create
  rm -f "$tmp"; return 1
}

mkdir -p "$(dirname "$LOCK")"
case "$1" in
  acquire)
    label=${2:?label required}; timeout=${3:-0}; deadline=$(( $(date +%s) + timeout ))
    while :; do
      if [ -f "$LOCK" ] && [ "$(field pid)" = "$OWNER" ]; then
        write_lock "$label" "$(field start)" refresh; exit 0
      fi
      if [ -f "$LOCK" ] && ! valid; then
        echo "browser-lock: removing stale lock ($(field label), pid $(field pid))" >&2
        rm -f "$LOCK"
      fi
      write_lock "$label" "$(date +%s)" && exit 0
      [ "$(date +%s)" -ge "$deadline" ] && { echo "browser-lock: busy: $(field label) pid $(field pid) since $(field start_human)" >&2; exit 1; }
      sleep 5
    done ;;
  release)
    [ -f "$LOCK" ] || exit 0
    if [ "$(field pid)" = "$OWNER" ] || { [ -n "$2" ] && [ "$(field label)" = "$2" ]; }; then rm -f "$LOCK"; exit 0; fi
    echo "browser-lock: not the holder ($(field label), pid $(field pid))" >&2; exit 1 ;;
  status)
    if valid; then cat "$LOCK"; exit 0; fi
    [ -f "$LOCK" ] && echo "stale lock: $(field label) pid $(field pid)" || echo "unlocked"
    exit 1 ;;
  *) echo "usage: $0 acquire <label> [timeout_s] | release [label] | status" >&2; exit 2 ;;
esac
