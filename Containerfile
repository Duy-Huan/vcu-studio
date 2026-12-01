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

# JoyVASA (MIT): audio -> facial motion -> LivePortrait, animal mode for the anthropomorphic cast (Tier-B lip-sync).
# It pins torch 2.2 / numpy 1.26 / transformers 4.39, so it gets its own Python 3.10 venv (/opt/joyvasa-venv).
# torch comes from the cu121 index first: its requirements' --find-links would pick the CPU-only 2.2.2+cpu wheel.
# nvcc builds X-Pose's MultiScaleDeformableAttention op (animal face crop); no GPU at build time -> FORCE_CUDA + arch 8.6.
# Weights: `scripts/vcu-container.sh models joyvasa` -> /root/.cache/vcu-models/joyvasa (symlinked as pretrained_weights).
RUN apt-get update && apt-get install -y --no-install-recommends python3.10-venv python3.10-dev \
       cuda-nvcc-12-4 cuda-cudart-dev-12-4 cuda-nvrtc-dev-12-4 libcublas-dev-12-4 libcusparse-dev-12-4 \
       libcusolver-dev-12-4 libcurand-dev-12-4 \
    && rm -rf /var/lib/apt/lists/* \
    && cd /opt/third_party && git clone --depth 1 https://github.com/jdh-algo/JoyVASA.git \
    && python3.10 -m venv /opt/joyvasa-venv \
    && /opt/joyvasa-venv/bin/pip install --no-cache-dir -U pip wheel "setuptools<71" \
    && /opt/joyvasa-venv/bin/pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cu121 \
       torch==2.2.2 torchvision==0.17.2 torchaudio==2.2.2 \
    && grep -vE '^(--find-links|isort|pylint|pre-commit|mlflow)' JoyVASA/requirements.txt > /tmp/joyvasa-req.txt \
    && /opt/joyvasa-venv/bin/pip install --no-cache-dir -r /tmp/joyvasa-req.txt "huggingface_hub[cli]<0.26" \
    && cd JoyVASA/src/utils/dependencies/XPose/models/UniPose/ops \
    && sed -i 's/torch.cuda.is_available() and CUDA_HOME is not None/CUDA_HOME is not None/' setup.py \
    && CUDA_HOME=/usr/local/cuda-12.4 FORCE_CUDA=1 TORCH_CUDA_ARCH_LIST=8.6 /opt/joyvasa-venv/bin/python setup.py build install \
    && rm -rf build \
    && ln -s /root/.cache/vcu-models/joyvasa /opt/third_party/JoyVASA/pretrained_weights

# google-colab-cli (render offload to Colab GPUs). It needs Python >= 3.12, so uv gives it a separate interpreter and
# environment; keyrings.alt provides a keyring backend (the image has no OS keyring). Run it as `vcu-colab`.
RUN python3.11 -m venv /opt/uv-venv && /opt/uv-venv/bin/pip install --no-cache-dir uv==0.5.31 \
    && UV_TOOL_DIR=/opt/colab-tool UV_TOOL_BIN_DIR=/usr/local/bin UV_PYTHON_INSTALL_DIR=/opt/colab-python \
       /opt/uv-venv/bin/uv tool install --no-cache --python 3.12 --with keyrings.alt==5.0.2 google-colab-cli==0.8.0
COPY scripts/vcu-colab /usr/local/bin/vcu-colab

WORKDIR /workspace/vcu-studio
EXPOSE 8765 8766 8188
CMD ["sleep", "infinity"]
