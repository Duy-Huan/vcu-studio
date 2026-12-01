#!/usr/bin/env bash
# Runs INSIDE the dev container, unattended: waits for a running angle batch, fills in any missing camera angle, then
# renders the actor pack of every locked character. Safe to run again: existing pictures are skipped.
set -uo pipefail
cd "$(dirname "$0")/.."
LOG=output/review/assets_unattended.log
say() { echo "[$(date '+%d/%m %H:%M')] $*" >>"$LOG"; }
run() { vcu assets generate --backend comfyui "$@" 2>&1 | grep --line-buffered -vi -E "pynvml|FutureWarning|_gcd_import" >>"$LOG"; }
say "waiting for the running angle batch"
while pgrep -f "[a]ssets generate --backend comfyui" >/dev/null; do sleep 60; done
say "camera angles (missing only)"; run --only angles --season winter || say "angles FAILED"
say "character actor packs (locked characters only)"; run --only model || say "model FAILED"
say "coverage"; vcu assets coverage 2>&1 | grep -E "^(characters|locations):" >>"$LOG"
say "DONE"
