#!/usr/bin/env bash
# One-touch install of the VCU MCP client bundle into the `ai-agents` sandbox (no GPU libs).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
MODE=sse
URL="http://127.0.0.1:8766/sse"
SKIP_PIP=0
HOME_ARGS=()
while [ $# -gt 0 ]; do
  case "$1" in
    --mode) MODE="$2"; shift 2 ;;
    --url) URL="$2"; shift 2 ;;
    --home) HOME_ARGS=(--home "$2"); shift 2 ;;
    --skip-pip) SKIP_PIP=1; shift ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done
VCU_BIN="${VCU_BIN:-vcu}"
if [ "$SKIP_PIP" -eq 0 ]; then
  python3 -m pip install --user --upgrade "$HERE"/vcu_studio-*.whl \
    || python3 -m pip install --user --break-system-packages --upgrade "$HERE"/vcu_studio-*.whl
fi
"$VCU_BIN" install-sandbox --bundle "$HERE" --mode "$MODE" --url "$URL" "${HOME_ARGS[@]}"
if [ "$MODE" = "sse" ]; then
  "$VCU_BIN" mcp-doctor --url "$URL" || echo "WARN: vcu-studio MCP SSE not reachable yet - start it with scripts/vcu-container.sh mcp"
fi
echo "Done. In claude-cli run /mcp ; then use /vcu-episode."
