FROM docker.io/nvidia/cuda:12.4.1-cudnn-runtime-ubuntu22.04
ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 VCU_HOME=/workspace/vcu-studio
RUN apt-get update && apt-get install -y --no-install-recommends \
    software-properties-common git curl ca-certificates ffmpeg libgl1 libglib2.0-0 fonts-noto \
    && add-apt-repository -y ppa:deadsnakes/ppa && apt-get update \
    && apt-get install -y python3.11 python3.11-venv python3.11-dev && rm -rf /var/lib/apt/lists/*
RUN curl -LsSf https://astral.sh/uv/install.sh | sh && python3.11 -m venv /opt/vcu-venv
ENV PATH=/opt/vcu-venv/bin:/root/.local/bin:$PATH
RUN pip install --no-cache-dir "mcp[cli]>=1.9,<2" typer rich "pydantic>=2" pyyaml beautifulsoup4 feedparser \
    duckduckgo-search fastapi "uvicorn[standard]" jinja2 python-multipart websockets aiosqlite httpx \
    pytest pytest-cov pytest-asyncio ruff mypy pillow pynvml edge-tts faster-whisper tiktok-uploader playwright \
    && pip install --no-cache-dir torch torchaudio --index-url https://download.pytorch.org/whl/cu124 \
    && playwright install chromium --with-deps
# Third-party engines (ComfyUI for reference images, F5-TTS-Vietnamese, LivePortrait)
RUN mkdir -p /opt/third_party && cd /opt/third_party \
    && git clone --depth 1 https://github.com/comfyanonymous/ComfyUI.git \
    && git clone --depth 1 https://github.com/KwaiVGI/LivePortrait.git
WORKDIR /workspace/vcu-studio
EXPOSE 8765 8766 8188
CMD ["sleep", "infinity"]
