#!/usr/bin/env bash
# Usage: scripts/release.sh X.Y.Z  -> verifies CI gate, bumps version, builds bundle (tagging is manual on main).
set -euo pipefail
V="${1:?version X.Y.Z}"
cd "$(dirname "$0")/.."
scripts/ci_local.sh
sed -i "s/^version = .*/version = \"$V\"/" pyproject.toml
sed -i "s/__version__ = .*/__version__ = \"$V\"/" src/vcu_studio/__init__.py
packaging/build_mcp_bundle.sh "$V"
echo "Now: git checkout main && git merge dev && git tag v$V && git push --tags"
