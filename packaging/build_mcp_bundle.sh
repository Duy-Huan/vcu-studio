#!/usr/bin/env bash
# Build dist/vcu-mcp-bundle-vX.Y.Z.tar.gz (light core wheel, installer, skills, slash command, docs).
set -euo pipefail
VERSION="${1:?usage: build_mcp_bundle.sh X.Y.Z}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${VCU_DIST_DIR:-$ROOT/dist}"
PY="${VCU_PYTHON:-python3}"
NAME="vcu-mcp-bundle-v$VERSION"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
B="$STAGE/$NAME"
mkdir -p "$B/docs" "$B/commands" "$B/skills" "$OUT"
"$PY" -m pip wheel "$ROOT" --no-deps --no-build-isolation -w "$B" -q
cp -r "$ROOT/skills/director" "$B/skills/"
cp "$ROOT/.claude/commands/vcu-episode.md" "$B/commands/"
cp "$ROOT/packaging/install-mcp-sandbox.sh" "$ROOT/packaging/uninstall-mcp-sandbox.sh" "$ROOT/packaging/README-SANDBOX.md" "$B/"
for f in architecture.md architecture.html user-guide.md user-guide.html; do
  [ -f "$ROOT/docs/$f" ] && cp "$ROOT/docs/$f" "$B/docs/"
done
chmod +x "$B"/*.sh
tar -czf "$OUT/$NAME.tar.gz" -C "$STAGE" "$NAME"
echo "$OUT/$NAME.tar.gz"
