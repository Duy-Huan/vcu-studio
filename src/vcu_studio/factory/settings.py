"""Settings a person (dashboard button, CLI, AI over MCP) can change while the factory runs.

They are written to data/factory_settings.json and override the `factory:` block of config.yaml on the next tick. Only
the keys below can be set, and every value is checked by FactoryConfig, so an AI cannot turn the factory into something else."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from vcu_studio.core.atomic import atomic_write_text
from vcu_studio.factory.config import FactoryConfig

SETTINGS_FILE = "factory_settings.json"
EDITABLE = (
    "last_episode",
    "local",
    "colab",
    "colab_gpu",
    "review_boards",
    "board_ahead",
    "colab_min_balance",
    "tiktok_auto",
    "tiktok_public",
    "tiktok_from",
    "tiktok_daily_max",
)
GPUS = ("T4", "L4", "G4", "A100", "H100")


class SettingsError(Exception):
    code = "BAD_SETTING"


def overrides(root: Path) -> dict[str, Any]:
    file = root / "data" / SETTINGS_FILE
    return dict(json.loads(file.read_text(encoding="utf-8"))) if file.exists() else {}


def effective(root: Path, base: FactoryConfig) -> FactoryConfig:
    """The config to use now: config.yaml plus the overrides (an override that no longer validates is ignored)."""
    try:
        return FactoryConfig.model_validate({**base.model_dump(), **overrides(root)})
    except ValidationError:
        return base


def set_value(root: Path, base: FactoryConfig, key: str, value: Any) -> FactoryConfig:
    """Change one editable setting; returns the new effective config. Raises SettingsError for an unknown key or bad value."""
    if key not in EDITABLE:
        raise SettingsError(f"{key} cannot be changed here (allowed: {', '.join(EDITABLE)})")
    if key == "colab_gpu" and str(value).upper() not in GPUS:
        raise SettingsError(f"colab_gpu must be one of {', '.join(GPUS)}")
    current = overrides(root)
    candidate = {**current, key: str(value).upper() if key == "colab_gpu" else value}
    try:
        config = FactoryConfig.model_validate({**base.model_dump(), **candidate})
    except ValidationError as exc:
        raise SettingsError(f"{key}={value!r} is not valid: {exc.errors()[0]['msg']}") from exc
    atomic_write_text(root / "data" / SETTINGS_FILE, json.dumps(candidate, indent=1))
    return config


def parse_value(value: str) -> Any:
    """Form values arrive as text: true/false and numbers become real values."""
    lowered = value.strip().lower()
    if lowered in ("true", "false"):
        return lowered == "true"
    for kind in (int, float):
        try:
            return kind(value)
        except ValueError:
            continue
    return value.strip()
