#!/usr/bin/env bash
# Watchdog: keeps the film factory (and the dashboard) alive. Every minute, when `vcu factory run` is not running in the container
# or data/factory_state.json has not been touched for 3 minutes (the factory is hung), it is started again with scripts/factory-up.sh
# (which takes over the jobs still running, so no work is lost). Run it from login/boot: the systemd unit scripts/vcu-factory.service does.
#   scripts/factory-watch.sh [factory-up.sh options]
set -uo pipefail
cd "$(dirname "$0")/.."
STALE=${VCU_FACTORY_STALE_SEC:-180}
while true; do
  pid=$(scripts/vcu-container.sh exec pgrep -f "^/opt/vcu-venv/bin/python3.11 /opt/vcu-venv/bin/vcu factory run" 2>/dev/null | head -1)
  age=$(( $(date +%s) - $(stat -c %Y data/factory_state.json 2>/dev/null || echo 0) ))
  if [ -z "$pid" ] || [ "$age" -gt "$STALE" ]; then
    [ -n "$pid" ] && scripts/vcu-container.sh exec kill "$pid" 2>/dev/null
    echo "$(date '+%m-%d %H:%M') factory ${pid:+hung (state ${age}s old)}${pid:-not running}: starting it"
    scripts/factory-up.sh --web "$@" || echo "factory-up failed"
    sleep 90
  fi
  sleep 60
done
