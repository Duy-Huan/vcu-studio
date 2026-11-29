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
        wanted |= {v for v in models.model_dump().values() if v.endswith(".safetensors")}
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
