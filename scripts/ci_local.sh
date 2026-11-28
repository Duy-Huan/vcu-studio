#!/usr/bin/env bash
# Full CI gate. Runs in devapp when available, otherwise in the current venv.
set -euo pipefail
PY="${VCU_PY_BIN:-/opt/vcu-venv/bin}"
cd "$(dirname "$0")/.."
"$PY/ruff" check .
"$PY/ruff" format --check .
"$PY/mypy" src/vcu_studio
"$PY/pytest" tests/unit tests/integration tests/regression --cov-report=xml
