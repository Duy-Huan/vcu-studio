# VCU Studio execution environment. Image + container are both named `vcu-studio`.
# Build/run through scripts/vcu-container.sh — never install project deps on the host.
FROM docker.io/nvidia/cuda:12.4.1-cudnn-runtime-ubuntu22.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    VCU_HOME=/workspace/vcu-studio \
    VCU_CONTAINER=vcu-studio \
    PATH=/opt/vcu-venv/bin:$PATH

RUN apt-get update && apt-get install -y --no-install-recommends \
        software-properties-common git curl ca-certificates ffmpeg libgl1 libglib2.0-0 fonts-noto \
    && add-apt-repository -y ppa:deadsnakes/ppa && apt-get update \
    && apt-get install -y --no-install-recommends python3.11 python3.11-venv python3.11-dev \
    && rm -rf /var/lib/apt/lists/* \
    && python3.11 -m venv /opt/vcu-venv

# CUDA wheels first, then frozen into /opt/torch-constraints.txt so later installs (the [gpu] extra,
# ComfyUI requirements) can never swap in a different torch/CUDA build.
RUN pip install --no-cache-dir torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu128 \
    && pip freeze | grep -E '^(torch|torchvision|torchaudio)==' > /opt/torch-constraints.txt \
    && cat /opt/torch-constraints.txt

# Dependencies come from pyproject.toml (single source of truth). The package itself is installed
# editable from the mounted repo at container start (`vcu-container.sh up`), so code edits apply instantly.
COPY pyproject.toml /tmp/vcu-build/pyproject.toml
RUN mkdir -p /tmp/vcu-build/src/vcu_studio && touch /tmp/vcu-build/src/vcu_studio/__init__.py \
    && pip install --no-cache-dir -c /opt/torch-constraints.txt "/tmp/vcu-build[gpu,dev]" \
    && pip uninstall -y vcu-studio && rm -rf /tmp/vcu-build

# Playwright's bundled node needs libatomic1 before it can install Chromium's own deps.
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
    && playwright install chromium --with-deps && rm -rf /var/lib/apt/lists/*

# Third-party engines (ComfyUI + FLUX for 3D character art, LivePortrait for lip-sync).
# Model weights live in the `vcu-studio-cache` volume (/root/.cache/vcu-models), not in the image:
# download them with `scripts/vcu-container.sh models`.
RUN mkdir -p /opt/third_party && cd /opt/third_party \
    && git clone --depth 1 https://github.com/comfyanonymous/ComfyUI.git \
    && git clone --depth 1 https://github.com/KwaiVGI/LivePortrait.git \
    && pip install --no-cache-dir -c /opt/torch-constraints.txt -r ComfyUI/requirements.txt \
    && printf 'vcu:\n  base_path: /root/.cache/vcu-models\n  checkpoints: checkpoints\n  unet: unet\n  clip: clip\n  vae: vae\n  loras: loras\n' \
       > ComfyUI/extra_model_paths.yaml

WORKDIR /workspace/vcu-studio
EXPOSE 8765 8766 8188
CMD ["sleep", "infinity"]
