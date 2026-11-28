#!/usr/bin/env bash
set -euo pipefail
HOME_ARGS=()
if [ "${1:-}" = "--home" ]; then HOME_ARGS=(--home "$2"); fi
"${VCU_BIN:-vcu}" uninstall-sandbox "${HOME_ARGS[@]}"
