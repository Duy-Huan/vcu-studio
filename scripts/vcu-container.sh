#!/usr/bin/env bash
# Two containers, fully separate. DEV (`vcu-studio-dev`, repo mounted): where project code is tested and run.
# STUDIO (`vcu-studio`, code + claude/agy/codex baked in): where you make videos with an agent.
#
#   scripts/vcu-container.sh [--podman|--podman-mnt] <command>   pick the storage; default: podman-mnt if set up
#
#   scripts/vcu-container.sh studio build --output <dir>   build + create the studio; videos land in <dir>
#   scripts/vcu-container.sh studio claude|agy|codex       run an agent inside the studio
#   scripts/vcu-container.sh studio up|shell|status|logs|down|rm
#
# Development:
#   scripts/vcu-container.sh build            build image vcu-studio:latest + download the flow models
#   scripts/vcu-container.sh up               create/start container + editable install of the repo
#   scripts/vcu-container.sh exec <cmd...>    run a command in the repo inside the container
#   scripts/vcu-container.sh shell            interactive bash inside the container
#   scripts/vcu-container.sh test [args...]   pytest (pass --no-cov when selecting a subset)
#   scripts/vcu-container.sh ci               full gate: ruff, ruff format --check, mypy, pytest
#   scripts/vcu-container.sh models [flow|dev|schnell|kontext|angles|wan|talk|whisper|joyvasa]  download FLUX / Wan video / JoyVASA weights into the cache volume
#   scripts/vcu-container.sh web              start the WebGUI dashboard on 127.0.0.1:8765
#   scripts/vcu-container.sh comfyui          start ComfyUI on 127.0.0.1:8188 (needs GPU + models)
#   scripts/vcu-container.sh status|logs|down|rm
#
# Env: VCU_PODMAN=podman|podman-mnt, VCU_SKIP_MODELS=1, VCU_GPU=auto|1|0 (default auto: try GPU via CDI, fall back to CPU), VCU_IMAGE, VCU_CONTAINER_NAME.
set -euo pipefail

NAME="${VCU_CONTAINER_NAME:-vcu-studio-dev}"
IMAGE="${VCU_IMAGE:-vcu-studio:latest}"
WORKDIR=/workspace/vcu-studio
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
GPU="${VCU_GPU:-auto}"
# Container engine = where images and model volumes are stored. Choose with `--podman` or `--podman-mnt` (or
# VCU_PODMAN); without a choice, `podman-mnt` is preferred when this machine has it set up, else plain podman.
case "${1:-}" in
  --podman) export VCU_PODMAN=podman; shift ;;
  --podman-mnt) export VCU_PODMAN=podman-mnt; shift ;;
esac
# MCP clients may start this with a minimal PATH, so ~/.local/bin is searched too.
find_podman_mnt() {
  command -v podman-mnt && return 0
  [[ -x "${HOME:-}/.local/bin/podman-mnt" ]] && echo "$HOME/.local/bin/podman-mnt"
}
case "${VCU_PODMAN:-auto}" in
  auto) ENGINE="$(find_podman_mnt || echo podman)" ;;
  podman-mnt) ENGINE="$(find_podman_mnt)" || { echo "podman-mnt is not set up on this machine" >&2; exit 2; } ;;
  *) ENGINE="$VCU_PODMAN" ;;
esac
# An installed podman-mnt that fails (data disk not mounted) keeps failing: never fall back to the system disk.
ENGINE_NAME="${ENGINE##*/}"
podman() { command "$ENGINE" "$@"; }

CONTEXT="$PROJECT_DIR" # image build source only; never mounted into the studio
# ------------------------------------------------------------------ studio (production, isolated from dev and host)
STUDIO_NAME=vcu-studio
STUDIO_IMAGE=vcu-studio-app:latest
STUDIO_HOME=/home/studio

# The studio's unprivileged user maps to a host sub-uid. It takes ownership of the video folder and an ACL keeps full
# access for the host user (container uid 0 inside `podman unshare`). Hence: only an empty folder or one used before.
studio_prepare_output() {
  local out="$1"
  if [[ ! -e "$out/.vcu-studio-output" && -n "$(ls -A "$out")" ]]; then
    echo "choose an empty folder: the studio takes ownership of its video folder, and $out has files in it" >&2
    exit 2
  fi
  [[ -e "$out/.vcu-studio-output" ]] || touch "$out/.vcu-studio-output"
  podman unshare sh -c 'setfacl -R -m u:0:rwX,u:1000:rwX "$1" && setfacl -R -d -m u:0:rwX,u:1000:rwX "$1" &&
    chown -R 1000:1000 "$1"' _ "$out" || { echo "cannot set permissions on $out (needs setfacl and ACL support)" >&2; exit 1; }
}

studio_create() { # $1 = host folder for finished videos (the only host path the studio can see)
  local out="$1"
  mkdir -p "$out"
  out="$(cd "$out" && pwd)"
  studio_prepare_output "$out"
  podman volume exists vcu-studio-cache || { log "no model volume: run '$0 models flow' first"; exit 1; }
  local args=(-d --init --name "$STUDIO_NAME" --hostname "$STUDIO_NAME" --security-opt=label=disable --shm-size=8g
    -v vcu-studio-home:$STUDIO_HOME -v vcu-studio-project:$STUDIO_HOME/project
    -v "$out:$STUDIO_HOME/project/output" -v vcu-studio-cache:/srv/vcu-cache:ro
    -p 127.0.0.1:8775:8765)
  [[ "$GPU" == 0 ]] || args+=(--device nvidia.com/gpu=all)
  podman run "${args[@]}" "$STUDIO_IMAGE" >/dev/null
  log "$STUDIO_NAME created ($ENGINE_NAME); videos are written to $out"
}

studio_up() {
  podman container exists "$STUDIO_NAME" || { log "the studio is not installed: $0 studio build --output <dir>"; exit 1; }
  [[ "$(podman inspect -f '{{.State.Running}}' "$STUDIO_NAME")" == "true" ]] || podman start "$STUDIO_NAME" >/dev/null
}

studio_exec() {
  studio_up
  local tty=(-i); [[ -t 0 && -t 1 ]] && tty=(-it)
  podman exec "${tty[@]}" -w "$STUDIO_HOME/project" "$STUDIO_NAME" "$@"
}

studio() {
  local action="${1:-}" output=""
  shift || true
  case "$action" in
    build)
      while [[ $# -gt 0 ]]; do
        case "$1" in
          --output) output="${2:-}"; shift 2 ;;
          *) echo "unknown option: $1" >&2; exit 2 ;;
        esac
      done
      [[ -n "$output" ]] || { echo "pass --output <dir>: the host folder that receives the finished videos" >&2; exit 2; }
      podman image exists "$IMAGE" || build
      if [[ "${VCU_SKIP_MODELS:-0}" != 1 ]]; then "$0" models flow; fi
      log "building $STUDIO_IMAGE (agents + project code)"
      podman build -t "$STUDIO_IMAGE" -f "$CONTEXT/Containerfile.studio" "$CONTEXT"
      podman rm -f "$STUDIO_NAME" >/dev/null 2>&1 || true # volumes keep logins and story state
      studio_create "$output" ;;
    up) studio_up; log "$STUDIO_NAME is up" ;;
    claude|agy|codex) studio_exec "$action" "$@" ;;
    shell) studio_exec bash ;;
    exec) studio_exec "$@" ;;
    web) studio_up; podman exec -d -w "$STUDIO_HOME/project" "$STUDIO_NAME" vcu web --host 0.0.0.0 --port 8765
         log "WebGUI: http://127.0.0.1:8775" ;;
    status) podman ps -a --filter "name=^${STUDIO_NAME}\$" --format '{{.Names}}  {{.Status}}  {{.Ports}}' ;;
    logs) podman logs "$@" "$STUDIO_NAME" ;;
    down) podman stop "$STUDIO_NAME" >/dev/null && log "stopped" ;;
    rm) podman rm -f "$STUDIO_NAME" >/dev/null && log "removed (image, logins and story volumes kept)" ;;
    *) echo "usage: $0 studio build --output <dir> | up | claude | agy | codex | shell | web | status | logs | down | rm" >&2
       exit 2 ;;
  esac
}
# Already inside the container: run commands directly.
if [[ "${VCU_CONTAINER:-}" == "vcu-studio" ]]; then
  case "${1:-}" in
    exec) shift; cd "$WORKDIR"; exec "$@" ;;
    test) shift; cd "$WORKDIR"; exec pytest "$@" ;;
    ci) cd "$WORKDIR"; exec scripts/ci_local.sh ;;
    *) echo "already inside $NAME; only exec|test|ci are available here" >&2; exit 2 ;;
  esac
fi

log() { printf '[vcu-container] %s\n' "$*" >&2; }
exists() { podman container exists "$NAME"; }
running() { [[ "$(podman inspect -f '{{.State.Running}}' "$NAME" 2>/dev/null)" == "true" ]]; }

# Every weight the official end-to-end flow loads (docs/architecture.md). JoyVASA is not part of it.
#   dev: FLUX scene + character masters · kontext: character model packs · angles: camera angles per location
#   wan: the whole cast in one frame · talk: talking sitcom video · whisper: subtitle alignment
FLOW_MODELS=(dev kontext angles wan talk whisper)

build() {
  log "building $IMAGE from $PROJECT_DIR/Containerfile"
  podman build -t "$IMAGE" -f "$PROJECT_DIR/Containerfile" "$PROJECT_DIR"
}

create() {
  podman image exists "$IMAGE" || build
  local common=(-d --init --name "$NAME" --hostname "$NAME" --security-opt=label=disable --shm-size=8g
    -v "$PROJECT_DIR:$WORKDIR" -v vcu-studio-cache:/root/.cache
    -p 127.0.0.1:8765:8765 -p 127.0.0.1:8188:8188)
  local gpu_args=(--device nvidia.com/gpu=all) err
  [[ "$GPU" == 0 ]] && gpu_args=()
  if ! err="$(run_container "${common[@]}" "${gpu_args[@]}" "$IMAGE")"; then
    if [[ "$GPU" != auto || "$err" != *nvidia.com/gpu* ]]; then
      log "cannot start $NAME: $err"
      exit 1
    fi
    log "GPU unavailable (${err##*Error: }) — starting CPU-only."
    log "Fix on the host: sudo nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml"
    run_container "${common[@]}" "$IMAGE" >/dev/null || { log "cannot start $NAME"; exit 1; }
  fi
}

# podman run with retries: after `rm`, rootless networking (pasta) can hold the published ports for a few seconds.
run_container() {
  local err attempt
  for attempt in 1 2 3 4 5; do
    if err="$(podman run "$@" 2>&1 >/dev/null)"; then return 0; fi
    podman rm -f "$NAME" >/dev/null 2>&1 || true
    [[ "$err" == *"Address already in use"* ]] || break
    sleep 2
  done
  printf '%s' "$err"
  return 1
}

up() {
  if ! exists; then create; elif ! running; then podman start "$NAME" >/dev/null; fi
  log "installing repo (editable) into /opt/vcu-venv"
  podman exec -w "$WORKDIR" "$NAME" pip install --quiet --no-deps -e .
  podman exec "$NAME" sh -c 'nvidia-smi -L 2>/dev/null || echo "GPU: none (CPU mode)"' >&2
  log "$NAME is up ($ENGINE_NAME)"
}

ensure_up() { running || up; }

in_container() {
  ensure_up
  local tty=(-i); [[ -t 0 && -t 1 ]] && tty=(-it)
  podman exec "${tty[@]}" -w "$WORKDIR" "$NAME" "$@"
}

cmd="${1:-}"; shift || true
case "$cmd" in
  studio) studio "$@" ;;
  build) # image + every model of the official flow (VCU_SKIP_MODELS=1 builds the image only)
    build
    if [[ "${VCU_SKIP_MODELS:-0}" != 1 ]]; then "$0" models flow; fi ;;
  up) up ;;
  exec) [[ $# -gt 0 ]] || { echo "usage: $0 exec <cmd...>" >&2; exit 2; }; in_container "$@" ;;
  shell) in_container bash ;;
  test) in_container pytest "$@" ;;
  ci) in_container scripts/ci_local.sh ;;
  web)
    ensure_up
    podman exec -d -w "$WORKDIR" "$NAME" vcu web --host 0.0.0.0 --port 8765
    log "WebGUI: http://127.0.0.1:8765" ;;
  models)
    variant="${1:-dev}"
    hf=https://huggingface.co
    if [[ "$variant" == flow ]]; then
      for v in "${FLOW_MODELS[@]}"; do "$0" models "$v"; done
      log "all models of the official flow are ready"
      exit 0
    fi
    if [[ "$variant" == whisper ]]; then # cached under /root/.cache/huggingface, inside the model volume
      ensure_up
      podman exec "$NAME" python -c 'from faster_whisper import download_model; print(download_model("small"))'
      exit 0
    fi
    if [[ "$variant" == joyvasa ]]; then
      # LivePortrait (human + animals + insightface), JoyVASA motion generator, HuBERT audio encoders.
      ensure_up
      podman exec -e HF_TOKEN="${HF_TOKEN:-}" "$NAME" /opt/joyvasa-venv/bin/python -c '
from huggingface_hub import snapshot_download as get
d = "/root/.cache/vcu-models/joyvasa"
get("KwaiVGI/LivePortrait", local_dir=d, ignore_patterns=["*.git*", "README.md", "docs/*"])
get("jdh-algo/JoyVASA", local_dir=d + "/JoyVASA")
get("facebook/hubert-base-ls960", local_dir=d + "/hubert-base-ls960")
get("TencentGameMate/chinese-hubert-base", local_dir=d + "/chinese-hubert-base")
print("joyvasa weights ready in", d)'
      exit 0
    fi
    case "$variant" in
      dev|schnell) files=("checkpoints $hf/Comfy-Org/flux1-$variant/resolve/main/flux1-$variant-fp8.safetensors") ;;
      # FLUX.1 Kontext: image-conditioned edits that keep one locked character identity (model sheets).
      kontext) files=(
        "unet $hf/Comfy-Org/flux1-kontext-dev_ComfyUI/resolve/main/split_files/diffusion_models/flux1-dev-kontext_fp8_scaled.safetensors"
        "clip $hf/comfyanonymous/flux_text_encoders/resolve/main/t5xxl_fp8_e4m3fn.safetensors"
        "clip $hf/comfyanonymous/flux_text_encoders/resolve/main/clip_l.safetensors"
        "vae $hf/Comfy-Org/Lumina_Image_2.0_Repackaged/resolve/main/split_files/vae/ae.safetensors") ;;
      # Video: Phantom-Wan 14B (reference images -> video, the whole cast in one frame).
      wan) files=(
        "unet $hf/Kijai/WanVideo_comfy/resolve/main/Phantom-Wan-14B_fp8_e4m3fn.safetensors"
        "clip $hf/Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/main/split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors"
        "vae $hf/Comfy-Org/Wan_2.1_ComfyUI_repackaged/resolve/main/split_files/vae/wan_2.1_vae.safetensors") ;;
      # Talking video: Wan 2.1 I2V 14B + InfiniteTalk (audio -> lips, head and body gestures, per-speaker masks).
      talk) files=(
        "unet $hf/Comfy-Org/Wan-2.1/resolve/main/split_files/diffusion_models/wan2.1_i2v_480p_14B_fp8_scaled.safetensors"
        "model_patches $hf/Comfy-Org/Wan-2.1/resolve/main/split_files/model_patches/wan2.1_infiniteTalk_multi_fp16.safetensors"
        "clip_vision $hf/Comfy-Org/Wan-2.1/resolve/main/split_files/clip_vision/clip_vision_h.safetensors"
        "loras $hf/Kijai/WanVideo_comfy/resolve/main/Lightx2v/lightx2v_I2V_14B_480p_cfg_step_distill_rank64_bf16.safetensors"
        "audio_encoders $hf/Kijai/wav2vec2_safetensors/resolve/main/wav2vec2-chinese-base_fp16.safetensors") ;;
      # Camera angles around a location: Qwen-Image-Edit 2511 + multiple-angles LoRA (all Apache-2.0).
      angles) files=(
        # Comfy-Org build: the lightx2v fp8 file uses another scaling layout and renders pure noise in ComfyUI.
        "unet $hf/Comfy-Org/Qwen-Image-Edit_ComfyUI/resolve/main/split_files/diffusion_models/qwen_image_edit_2511_fp8mixed.safetensors"
        "clip $hf/Comfy-Org/Qwen-Image_ComfyUI/resolve/main/split_files/text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors"
        "vae $hf/Comfy-Org/Qwen-Image_ComfyUI/resolve/main/split_files/vae/qwen_image_vae.safetensors"
        "loras $hf/lightx2v/Qwen-Image-Edit-2511-Lightning/resolve/main/Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors"
        "loras $hf/fal/Qwen-Image-Edit-2511-Multiple-Angles-LoRA/resolve/main/qwen-image-edit-2511-multiple-angles-lora.safetensors") ;;
      *) echo "usage: $0 models [flow|dev|schnell|kontext|angles|wan|talk|whisper|joyvasa]" >&2; exit 2 ;;
    esac
    ensure_up
    for entry in "${files[@]}"; do
      sub="${entry%% *}" url="${entry#* }"
      log "downloading ${url##*/} into vcu-studio-cache/vcu-models/$sub"
      podman exec -e HF_TOKEN="${HF_TOKEN:-}" -e SUB="$sub" -e URL="$url" "$NAME" bash -c '
        set -e; d=/root/.cache/vcu-models/$SUB; f="$d/${URL##*/}"; mkdir -p "$d"
        [[ -f "$f" ]] && { echo "already present: $f"; exit 0; }
        auth=(); [[ -n "$HF_TOKEN" ]] && auth=(-H "Authorization: Bearer $HF_TOKEN")
        curl -fL -C - "${auth[@]}" -o "$f.part" "$URL"; mv "$f.part" "$f"'
    done
    log "done ($variant)" ;;
  comfyui)
    ensure_up
    podman exec -d -w /opt/third_party/ComfyUI "$NAME" sh -c "python main.py --listen 0.0.0.0 --port 8188 \\
      --extra-model-paths-config /opt/third_party/ComfyUI/extra_model_paths.yaml \\
      --extra-model-paths-config $WORKDIR/scripts/comfy_video_paths.yaml > /root/.cache/comfyui.log 2>&1"
    log "ComfyUI: http://127.0.0.1:8188 (first start takes ~30s)" ;;
  status) podman ps -a --filter "name=^${NAME}\$" --format '{{.Names}}  {{.Status}}  {{.Ports}}' ;;
  logs) podman logs "$@" "$NAME" ;;
  down) podman stop "$NAME" >/dev/null && log "stopped" ;;
  rm) podman rm -f "$NAME" >/dev/null && log "removed (image and cache volume kept)" ;;
  *) sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
