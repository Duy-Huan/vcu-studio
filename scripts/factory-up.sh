#!/usr/bin/env bash
# Start the film factory (and optionally the web dashboard) inside the dev container. Safe to run any time:
# it does nothing when the factory is already running. Use it by hand, from cron @reboot, or from the systemd unit
# scripts/vcu-factory.service.
#   scripts/factory-up.sh [--web] [vcu factory run options, e.g. --last 36 --colab-gpu A100]
set -euo pipefail
cd "$(dirname "$0")/.."
WEB=0; ARGS=()
for a in "$@"; do if [ "$a" = "--web" ]; then WEB=1; else ARGS+=("$a"); fi; done
scripts/vcu-container.sh up >/dev/null
mkdir -p output
running() { scripts/vcu-container.sh exec pgrep -f "$1" >/dev/null 2>&1; }
if running "vcu factory run"; then
  echo "factory already running"
else
  nohup scripts/vcu-container.sh exec vcu factory run ${ARGS[@]+"${ARGS[@]}"} >> output/factory.log 2>&1 &
  echo "factory started (log: output/factory.log)"
fi
if [ "$WEB" = 1 ]; then
  if running "vcu web"; then echo "dashboard already running"; else
    scripts/vcu-container.sh web
    echo "dashboard: http://127.0.0.1:8765/factory"
  fi
fi
