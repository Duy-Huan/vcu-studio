"""Studio configuration (config.yaml)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

from vcu_studio.core.atomic import atomic_write_text
from vcu_studio.core.duration_policy import DurationPolicy
from vcu_studio.core.voice_profiles import F5Settings
from vcu_studio.factory.config import FactoryConfig


class ConfigError(Exception):
    pass


class StudioConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel_name: str = "Anh em Vườn Cừa"
    village_name: str = "Vườn Cừa"
    universe_name: str = "Vũ Trụ Điện Ảnh Vườn Cừa (VCU)"
    duration: DurationPolicy = DurationPolicy()
    tts_engine: Literal["edge_tts", "f5_tts"] = "edge_tts"
    f5: F5Settings = F5Settings()
    lipsync_engine: Literal["static_zoom", "joyvasa", "liveportrait", "echomimic"] = "static_zoom"
    # Real renders: "infinitetalk" = talking sitcom video on ComfyUI; "kenburns" = moving stills (draft only).
    video_engine: Literal["infinitetalk", "kenburns"] = "infinitetalk"
    image_backend: Literal["placeholder", "illustrated", "comfyui"] = "illustrated"
    comfyui_url: str = "http://127.0.0.1:8188"
    comfyui_model: Literal["flux", "sdxl"] = "flux"
    season: Literal["auto", "spring_bloom", "summer", "winter"] = "auto"  # Hương Trà sưa trees: look + grade
    comfyui_checkpoint: str = "flux1-dev-fp8.safetensors"
    # FLUX.1 Kontext: derives locked characters' angles/expressions/keyframes from their approved master.
    comfyui_kontext_unet: str = "flux1-dev-kontext_fp8_scaled.safetensors"
    comfyui_clip_l: str = "clip_l.safetensors"
    comfyui_t5: str = "t5xxl_fp8_e4m3fn.safetensors"
    comfyui_vae: str = "ae.safetensors"
    tiktok_visibility: Literal["private", "public"] = "private"
    tiktok_backend: Literal["cookies", "api"] = (
        "cookies"  # api = the official Content Posting API (data/tiktok_api.json holds the access token)
    )
    web_port: int = 8765
    # Phase finales (every 12th episode) must cast every character of the bible. The bible grew to 40 characters and the stories
    # scripts of episodes 12 and 24 use four, so the production line turns this check off (config.yaml); authoring keeps it.
    finale_full_cast: bool = True
    factory: FactoryConfig = FactoryConfig()


def project_root() -> Path:
    home = os.environ.get("VCU_HOME")
    return Path(home) if home else Path.cwd().resolve()


def _paths(root: Path) -> tuple[Path, Path]:
    return root / "config.yaml", root / "data" / "backups"


def load_config(root: Path) -> StudioConfig:
    path, _ = _paths(root)
    if not path.exists():
        return StudioConfig()
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ConfigError(f"{path} must contain a mapping")
    try:
        return StudioConfig.model_validate(raw)
    except ValidationError as exc:
        raise ConfigError(str(exc)) from exc


def save_config(root: Path, cfg: StudioConfig) -> None:
    path, backups = _paths(root)
    text = yaml.safe_dump(cfg.model_dump(), allow_unicode=True, sort_keys=False)
    atomic_write_text(path, text, backup_dir=backups)


def reset_config(root: Path) -> StudioConfig:
    cfg = StudioConfig()
    save_config(root, cfg)
    return cfg


def set_config_value(cfg: StudioConfig, key: str, value: str) -> StudioConfig:
    data: dict[str, Any] = cfg.model_dump()
    *parents, leaf = key.split(".")
    node: dict[str, Any] = data
    for part in parents:
        child = node.get(part)
        if not isinstance(child, dict):
            raise ConfigError(f"unknown config key: {key}")
        node = child
    if leaf not in node:
        raise ConfigError(f"unknown config key: {key}")
    node[leaf] = yaml.safe_load(value)
    try:
        return StudioConfig.model_validate(data)
    except ValidationError as exc:
        raise ConfigError(str(exc)) from exc
