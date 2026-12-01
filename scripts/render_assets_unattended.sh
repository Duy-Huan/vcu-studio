#!/usr/bin/env bash
# Runs INSIDE the dev container, unattended: waits for a running asset batch, then renders every missing camera angle
# and the full-body turnaround of every locked character. A failed pass is retried (restarting ComfyUI if it died); existing
# pictures are skipped, so it is safe to run again.
set -uo pipefail
cd "$(dirname "$0")/.."
LOG=output/review/assets_unattended.log
PASSES=12
say() { echo "[$(date '+%d/%m %H:%M') UTC] $*" >>"$LOG"; }
run() { vcu assets generate --backend comfyui "$@" 2>&1 | grep --line-buffered -vi -E "pynvml|FutureWarning|_gcd_import" >>"$LOG"; }
coverage() { vcu assets coverage 2>/dev/null | grep -E "^(characters|locations):" | tr '\n' ' '; }
comfy_up() {
  curl -sf -m 20 http://127.0.0.1:8188/system_stats >/dev/null && return 0
  say "ComfyUI is not answering: restarting it"
  pkill -f "[m]ain.py --listen" || true
  (cd /opt/third_party/ComfyUI && setsid nohup python main.py --listen 0.0.0.0 --port 8188 \
     --extra-model-paths-config /opt/third_party/ComfyUI/extra_model_paths.yaml \
     --extra-model-paths-config /workspace/vcu-studio/scripts/comfy_video_paths.yaml \
     >>/root/.cache/comfyui.log 2>&1 </dev/null &)
  sleep 90
}
say "waiting for the running asset batch"
while pgrep -f "[a]ssets generate --backend comfyui" >/dev/null; do sleep 60; done
for pass in $(seq 1 "$PASSES"); do
  comfy_up
  ok=1
  say "pass $pass: camera angles"; run --only angles --season winter || { say "angles FAILED"; ok=0; }
  comfy_up
  say "pass $pass: character outfits"
  python scripts/render_outfits.py 2>&1 | grep --line-buffered -vi -E "pynvml|FutureWarning|_gcd_import" >>"$LOG" || { say "outfits FAILED"; ok=0; }
  comfy_up
  say "pass $pass: character turnarounds"
  python scripts/render_character_angles.py 2>&1 | grep --line-buffered -vi -E "pynvml|FutureWarning|_gcd_import" >>"$LOG" || { say "turnarounds FAILED"; ok=0; }
  say "coverage: $(coverage)"
  [[ $ok == 1 ]] && break
  sleep 300
done
say "building review sheets"
python scripts/asset_review_sheets.py >>"$LOG" 2>&1 || say "review sheets FAILED"
if [[ $ok == 1 ]]; then say "DONE"; else say "STOPPED after $PASSES passes with errors"; fi
