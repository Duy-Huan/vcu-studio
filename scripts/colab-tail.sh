#!/usr/bin/env bash
# Follow the ComfyUI log of a Colab session (the CLI has no `tail -f`): polls the VM every few seconds, prints new lines.
#   scripts/vcu-container.sh exec scripts/colab-tail.sh [SESSION] [SECONDS]      (default session: vcu-a100, 10 s)
set -uo pipefail
S="${1:-vcu-a100}"; EVERY="${2:-10}"
export HOME="${VCU_COLAB_HOME:-/root/.cache/vcu-colab}" PYTHON_KEYRING_BACKEND=keyrings.alt.file.PlaintextKeyring
CELL="$(mktemp --suffix=.py)"; trap 'rm -f "$CELL"' EXIT
cat > "$CELL" <<'PY'
import os, glob
p = "/content/vcu/comfy.log"
txt = open(p, errors="replace").read()[-6000:] if os.path.exists(p) else "(no comfy.log yet)"
jobs = sorted(glob.glob("/content/vcu/jobs/*.status.json"), key=os.path.getmtime)[-1:]
print(txt.replace("\r", "\n")[-3000:])
print("JOBS", [(os.path.basename(j), open(j).read()[:80]) for j in jobs])
PY
last=""
while true; do
  out="$(colab exec -s "$S" -f "$CELL" --timeout 60 2>&1 | grep -v '^\[colab\]')" || true
  new="$(diff <(printf '%s\n' "$last") <(printf '%s\n' "$out") | grep '^>' | cut -c3-)"
  [ -n "$new" ] && printf '%s\n' "$new"
  last="$out"; sleep "$EVERY"
done
