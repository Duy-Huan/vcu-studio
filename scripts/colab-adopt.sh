#!/usr/bin/env bash
# Adopt a Colab runtime opened in the web UI into the CLI state (see colab_adopt.py). Run inside the container:
#   scripts/vcu-container.sh exec scripts/colab-adopt.sh [--name NAME --gpu A100]
set -euo pipefail
export HOME="${VCU_COLAB_HOME:-/root/.cache/vcu-colab}"
export PYTHON_KEYRING_BACKEND=keyrings.alt.file.PlaintextKeyring
exec /opt/colab-tool/google-colab-cli/bin/python3 "$(dirname "$0")/colab_adopt.py" "$@"
