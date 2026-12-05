#!/usr/bin/env bash
# Copy finished and COMMITTED episodes to Google Drive (season_NN/episode_NNN.mp4). Runs on the host: the Drive mount is
# not visible inside the container, so the factory commits episodes and this script delivers them.
#   scripts/drive-sync.sh            copy what is missing or different once
#   scripts/drive-sync.sh --watch    keep doing it every 2 minutes (start it from login/cron like scripts/factory-up.sh)
# VCU_DRIVE_DIR overrides the target (default /mnt/gdrive/10_tiktok/anhemvuoncua).
set -euo pipefail
cd "$(dirname "$0")/.."
DRIVE="${VCU_DRIVE_DIR:-/mnt/gdrive/10_tiktok/anhemvuoncua}"
season_of() { local n=$1; if [ "$n" -le 30 ]; then echo $(( (n - 1) / 10 + 1 )); else echo $(( 4 + (n - 31) / 12 )); fi; }
sync_once() {
  local committed n f dest delivered=0 missing=""
  committed=$(python3 -c "import json;print(json.load(open('data/universe_state.json'))['episode_count'])")
  for n in $(seq 1 "$committed"); do
    f=$(printf 'output/ep_%03d/ep_%03d_final.mp4' "$n" "$n")
    [ -f "$f" ] || continue
    dest="$DRIVE/season_$(printf '%02d' "$(season_of "$n")")/$(printf 'episode_%03d.mp4' "$n")"
    if [ ! -f "$dest" ] || [ "$(stat -c %s "$f")" != "$(stat -c %s "$dest")" ]; then
      mkdir -p "$(dirname "$dest")"; cp "$f" "$dest"; echo "$(date +%H:%M) copied ep$n -> $dest"
    fi
    if [ "$(stat -c %s "$f")" = "$(stat -c %s "$dest" 2>/dev/null || echo 0)" ]; then delivered=$n; else missing="$missing $n"; fi
  done
  # the dashboard reads this (data/drive_sync.json): the last episode on Drive and the ones that failed to copy
  printf '{"updated": %s, "delivered_to": %s, "missing": [%s], "committed": %s}\n' "$(date +%s)" "$delivered" "$(echo $missing | tr ' ' ',')" "$committed" > data/drive_sync.json
}
if [ "${1:-}" = "--watch" ]; then while true; do sync_once || echo "sync failed, retrying"; sleep 120; done; else sync_once; fi
