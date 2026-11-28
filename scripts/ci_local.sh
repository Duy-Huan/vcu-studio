#!/usr/bin/env bash
# Full CI gate. Always runs inside the `vcu-studio` container; on the host it re-executes itself there.
# Escape hatch for environments without Podman (cloud sessions): VCU_ALLOW_HOST=1 + VCU_PY_BIN.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ "${VCU_CONTAINER:-}" != "vcu-studio" && "${VCU_ALLOW_HOST:-0}" != "1" ]]; then
  exec scripts/vcu-container.sh ci
fi
PY="${VCU_PY_BIN:-/opt/vcu-venv/bin}"
"$PY/ruff" check .
"$PY/ruff" format --check .
"$PY/mypy" src/vcu_studio
"$PY/pytest" tests/unit tests/integration tests/regression --cov-report=xml
