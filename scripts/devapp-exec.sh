#!/usr/bin/env bash
set -euo pipefail
exec podman exec -w /workspace/vcu-studio devapp "$@"
