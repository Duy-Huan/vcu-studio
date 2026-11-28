#!/usr/bin/env bash
# Build image + create rootless Podman container `devapp` (GPU via CDI), mount project, start MCP SSE + WebGUI.
set -euo pipefail
PROJECT_DIR="${PROJECT_DIR:-/mnt/projects/vcu-studio}"
podman build -t vcu-devapp -f "$PROJECT_DIR/Containerfile" "$PROJECT_DIR"
podman rm -f devapp >/dev/null 2>&1 || true
podman run -d --name devapp --device nvidia.com/gpu=all --security-opt=label=disable --shm-size=8g \
  -v "$PROJECT_DIR":/workspace/vcu-studio -p 8765:8765 -p 8766:8766 -p 8188:8188 vcu-devapp
podman exec devapp /opt/vcu-venv/bin/pip install -e "/workspace/vcu-studio[gpu,dev]"
podman exec devapp nvidia-smi -L
podman exec devapp ffmpeg -hide_banner -encoders 2>/dev/null | grep -q h264_nvenc && echo "h264_nvenc OK"
podman exec -d devapp /opt/vcu-venv/bin/vcu mcp --transport sse --host 0.0.0.0 --port 8766
podman exec -d devapp /opt/vcu-venv/bin/vcu web --host 0.0.0.0 --port 8765
