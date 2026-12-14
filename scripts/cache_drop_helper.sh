#!/usr/bin/env bash
# cache_drop_helper.sh — the ROOT ACTION of the cache-watermark monitor
# (2026-12): drops the WSL VM's clean page cache back to Windows via the
# cgroup memory.reclaim knob.
#
# WHO CALLS IT: the maintainer area server (server_cluster.maintainer,
# POST /cache-drop — the fleet's action executor), as user yuqi, through
# `sudo -n` — the ONE sudoers NOPASSWD entry
# (/etc/sudoers.d/oxpicious-cache-drop) grants exactly THIS file, which
# must stay a root-owned verbatim copy at
# /usr/local/bin/oxpicious-cache-drop.sh (the boot-hook deployment
# pattern: a yuqi-writable script under sudo would be a root shell).
# The CONDITION side lives in database/computer_monitor.py — the
# monitor-area resident that samples memory and fires the request when
# use crosses the high watermark. This script holds NO policy: it just
# executes a bounded drop and prints one JSON result line.
#
# WHAT IT DOES (the action WSL's own autoMemoryReclaim would take —
# gated on memory instead of CPU idleness, which the always-on fleet
# never satisfies):
#   reclaim clean page cache via "<bytes> swappiness=0" >
#   /sys/fs/cgroup/memory.reclaim in STEP_BYTES steps until
#   non_free_pct = (MemTotal-MemFree)/MemTotal rests at <= UNTIL_PCT, or
#   only FLOOR_BYTES of reclaimable cache is left (WSL's definition:
#   Active(file)+Inactive(file)+SReclaimable), or the kernel REFUSES a
#   step after progress (meminfo's estimate overstates the drop-able
#   cache — mapped file pages never leave — so an over-ask errors out;
#   that refusal IS the real floor), or MAX_BYTES dropped; then
#   vm.compact_memory so free-page reporting hands large blocks
#   back. swappiness=0: anonymous and shared memory (PG buffers) are
#   NEVER touched; the request cannot OOM-kill.
#
# Output: ONE JSON line on stdout
#   {"ok": true, "start_pct": 78, "final_pct": 64, "bytes_reclaimed": N,
#    "steps": 3, "error": null}
# Run (manual): sudo /usr/local/bin/oxpicious-cache-drop.sh --until-pct 65

set -u

UNTIL_PCT=65
FLOOR_BYTES=268435456    # 256 MiB
STEP_BYTES=1073741824    # 1 GiB
MAX_BYTES=0              # 0 = no cap

while [ $# -gt 0 ]; do
  case "$1" in
    --until-pct)  UNTIL_PCT="$2";  shift 2 ;;
    --floor-bytes) FLOOR_BYTES="$2"; shift 2 ;;
    --step-bytes) STEP_BYTES="$2"; shift 2 ;;
    --max-bytes)  MAX_BYTES="$2";  shift 2 ;;
    *) echo "{\"ok\": false, \"error\": \"unknown arg $1\"}"; exit 2 ;;
  esac
done

fail() {
  echo "{\"ok\": false, \"error\": \"$1\"}"
  exit 0   # the JSON result IS the contract — never a crash exit
}

[ "$(id -u)" -eq 0 ] || fail "must run as root (memory.reclaim is root-only)"
case "$UNTIL_PCT$FLOOR_BYTES$STEP_BYTES$MAX_BYTES" in
  ''|*[!0-9]*) fail "non-numeric argument" ;;
esac

RECLAIM_KNOB="/sys/fs/cgroup/memory.reclaim"
COMPACT_KNOB="/proc/sys/vm/compact_memory"

meminfo_kb() {
  awk -v k="$1" '$1 == k ":" { print $2; exit }' /proc/meminfo 2>/dev/null
}

# WSL's own reclaimable definition: Active(file) + Inactive(file) +
# SReclaimable, kB -> bytes.
reclaimable_cache_bytes() {
  _af=$(meminfo_kb "Active(file)")
  _if=$(meminfo_kb "Inactive(file)")
  _sr=$(meminfo_kb "SReclaimable")
  case "$_af$_if$_sr" in ''|*[!0-9]*) echo 0; return ;; esac
  echo $(( (_af + _if + _sr) * 1024 ))
}

_total=$(meminfo_kb "MemTotal")
_free=$(meminfo_kb "MemFree")
case "$_total$_free" in ''|*[!0-9]*) fail "meminfo unreadable" ;;
esac
[ "$_total" -gt 0 ] || fail "MemTotal is zero"
pct() { echo $(( (_total - _free) * 100 / _total )); }

_start_pct=$(pct)
_reclaimed=0
_steps=0
_error=""

while [ "$_free" -gt 0 ]; do
  _p=$(pct)
  [ "$_p" -le "$UNTIL_PCT" ] && break
  _cache=$(reclaimable_cache_bytes)
  [ "$_cache" -le "$FLOOR_BYTES" ] && break
  [ "$_steps" -ge 32 ] && { _error="step cap (32) reached"; break; }
  _bytes=$(( _cache - FLOOR_BYTES ))
  [ "$_bytes" -gt "$STEP_BYTES" ] && _bytes=$STEP_BYTES
  if [ "$MAX_BYTES" -gt 0 ]; then
    _room=$(( MAX_BYTES - _reclaimed ))
    # The caller's own cap is a PLANNED stop, not a failure — break
    # silently (only the step cap / a knob error is a degraded run).
    [ "$_room" -le 0 ] && break
    [ "$_bytes" -gt "$_room" ] && _bytes=$_room
  fi
  if ! echo "$_bytes swappiness=0" > "$RECLAIM_KNOB" 2>/dev/null; then
    # A refused write AFTER progress = the kernel reclaimed everything it
    # will give: meminfo's file-cache estimate overstates what the knob
    # can drop (mapped / in-use file pages never leave), so an over-ask
    # makes no reclaim progress and the write returns an error (observed
    # 2026-12-02: 2 x 1GiB steps ok, step 3 refused, mislabeled degraded).
    # That is the loop's REAL-floor stop — ok, like the FLOOR_BYTES break.
    # A step-0 refusal is the knob itself (permissions / no cgroup v2)
    # and stays a failure.
    if [ "$_steps" -eq 0 ]; then
      _error="memory.reclaim write failed"
    fi
    break
  fi
  _reclaimed=$((_reclaimed + _bytes))
  _steps=$((_steps + 1))
  _free=$(meminfo_kb "MemFree")
  case "$_free" in ''|*[!0-9]*) break ;; esac
done

# Coalesce freed pages so page reporting hands large blocks back
# (WSL's own loop compacts after every reclaim; best-effort).
[ -w "$COMPACT_KNOB" ] && echo 1 > "$COMPACT_KNOB" 2>/dev/null

_final_pct=$(pct)
_err_json=null
[ -n "$_error" ] && _err_json="\"$_error\""
echo "{\"ok\": $([ -z "$_error" ] && echo true || echo false), \"start_pct\": $_start_pct, \"final_pct\": $_final_pct, \"bytes_reclaimed\": $_reclaimed, \"steps\": $_steps, \"error\": $_err_json}"
