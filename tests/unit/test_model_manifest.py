"""The container script is how a fresh machine gets its weights: it must cover every model the official flow loads."""

import re
from pathlib import Path

from vcu_studio.config import StudioConfig
from vcu_studio.engines.image_gen import CameraModels, KontextModels
from vcu_studio.engines.talk_video import CastModels, TalkModels
from vcu_studio.engines.video_editor import WhisperAligner

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = (ROOT / "scripts/vcu-container.sh").read_text(encoding="utf-8")
FLOW = re.search(r"^FLOW_MODELS=\(([^)]*)\)", SCRIPT, re.M)


def _variant(name: str) -> str:
    match = re.search(rf"^      (?:dev\|)?{name}(?:\|schnell)?\) (.*?);;", SCRIPT, re.M | re.S)
    assert match, name
    return match.group(1)


def _flow_files() -> str:
    assert FLOW
    assert FLOW.group(1).split() == ["dev", "kontext", "angles", "wan", "talk", "whisper"]
    return "".join(_variant(v) for v in FLOW.group(1).split() if v not in ("dev", "whisper"))


def test_every_model_of_the_official_flow_is_downloadable() -> None:
    wanted: set[str] = set()
    for models in (KontextModels(), CameraModels(), CastModels(), TalkModels()):
        wanted |= {v for v in models.model_dump().values() if str(v).endswith(".safetensors")}
    files = _flow_files()
    assert sorted(w for w in wanted if f"/{w}" not in files) == []
    assert StudioConfig().comfyui_checkpoint == "flux1-dev-fp8.safetensors" and "flux1-$variant-fp8" in SCRIPT


def test_nothing_unused_is_downloaded() -> None:
    wanted: set[str] = set()
    for models in (KontextModels(), CameraModels(), CastModels(), TalkModels()):
        wanted |= set(models.model_dump().values())
    listed = {url.rsplit("/", 1)[1] for url in re.findall(r"\$hf/\S+?\.safetensors", _flow_files())}
    assert listed - wanted == set()


def test_whisper_and_build_are_part_of_the_flow() -> None:
    assert f'download_model("{WhisperAligner().model_size}")' in SCRIPT
    build = re.search(r"^  build\)(.*?);;", SCRIPT, re.M | re.S)
    assert build and "models flow" in build.group(1) and "VCU_SKIP_MODELS" in build.group(1)


def test_container_engine_prefers_podman_mnt() -> None:
    assert 'auto) ENGINE="$(find_podman_mnt || echo podman)" ;;' in SCRIPT
    assert 'podman() { command "$ENGINE" "$@"; }' in SCRIPT


def test_the_storage_is_selectable() -> None:
    assert "--podman) export VCU_PODMAN=podman; shift ;;" in SCRIPT
    assert "--podman-mnt) export VCU_PODMAN=podman-mnt; shift ;;" in SCRIPT
    assert "podman-mnt is not set up on this machine" in SCRIPT


def test_no_host_side_agent_wiring_remains() -> None:
    assert "install-mcp" not in SCRIPT and "mcp-stdio" not in SCRIPT and "8766" not in SCRIPT
    assert not (ROOT / "packaging").exists() and not (ROOT / ".mcp.json").exists()
    assert 'NAME="${VCU_CONTAINER_NAME:-vcu-studio-dev}"' in SCRIPT  # the product owns the name vcu-studio


def test_studio_is_isolated_and_the_user_passes_the_video_folder() -> None:
    studio = SCRIPT[SCRIPT.index("studio_prepare_output() {") : SCRIPT.index("# Already inside the container")]
    assert "--output" in studio and "pass --output <dir>" in studio
    assert '-v "$out:$STUDIO_HOME/project/output"' in studio
    assert "keep-id" not in studio  # crun cannot start a keep-id container with the NVIDIA CDI device
    # the studio user owns the video folder, ACLs keep the host user in control; never take over a folder with data
    assert "podman unshare" in studio and "setfacl" in studio and "chown -R 1000:1000" in studio
    assert ".vcu-studio-output" in studio and "choose an empty folder" in studio
    assert "-v vcu-studio-cache:/srv/vcu-cache:ro" in studio
    assert "PROJECT_DIR" not in studio  # the product never sees the developer's repository
    for cli in ("claude", "agy", "codex"):
        assert cli in studio


def test_studio_image_ships_the_agents_and_runs_unprivileged() -> None:
    image = (ROOT / "Containerfile.studio").read_text()
    assert "@anthropic-ai/claude-code@${CLAUDE_VERSION}" in image and "@openai/codex@${CODEX_VERSION}" in image
    assert "https://antigravity.google/cli/install.sh" in image and "USER studio" in image
    ignore = (ROOT / ".containerignore").read_text().split()
    for secret in ("data/tiktok_cookies.txt", "**/.env", ".claude/settings.local.json", "output", ".git"):
        assert secret in ignore
    paths = (ROOT / "scripts/studio/comfy_paths.yaml").read_text()
    assert all(f"{d}: {d}" in paths for d in ("unet", "clip", "loras", "model_patches", "audio_encoders"))
