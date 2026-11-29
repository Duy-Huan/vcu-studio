#!/usr/bin/env bash
# Studio container start: seed the project volume, wire the agent CLIs to the MCP server, start ComfyUI.
set -euo pipefail
APP=/opt/vcu-app
PROJECT="$VCU_HOME"
# Never overwrite: story state, new assets and the user's config live in the project volume.
for item in assets data docs skills .claude config.yaml proposal-vu-tru-xom-lang.html; do
  [[ -e "$APP/$item" ]] && cp -rn "$APP/$item" "$PROJECT/" || true
done
python3 -I "$APP/src/vcu_studio/installer.py" --bundle "$APP" --home "$HOME" --project "$PROJECT" >/dev/null
if nvidia-smi -L >/dev/null 2>&1; then
  C="$HOME/comfy"
  mkdir -p "$C/input" "$C/output" "$C/temp" "$C/user"
  (cd /opt/third_party/ComfyUI && exec /opt/vcu-venv/bin/python main.py --listen 127.0.0.1 --port 8188 \
    --extra-model-paths-config "$APP/scripts/studio/comfy_paths.yaml" --input-directory "$C/input" \
    --output-directory "$C/output" --temp-directory "$C/temp" --user-directory "$C/user" >"$C/comfyui.log" 2>&1) &
fi
exec "$@"
