"""Procedural free/royalty-free ambient and foley SFX synthesizer (stdlib only, 0 VRAM)."""

from __future__ import annotations

import math
import random
import re
import struct
import wave
from pathlib import Path

from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.engines.tts_engine import TimelineEntry

SAMPLE_RATE = 24000

# A sound belongs to something that visibly happens, so only actions and beats are searched (never the dialogue), and
# the phrases name the event itself: "snaps her ledger shut" must not sound like a breaking chair.
CONTEXT_FOLEY_RULES: tuple[tuple[str, str], ...] = (
    ("foley_ting_ting", r"money arrives|payment (notification|arrives)|ting[ -]ting"),
    ("foley_chair_crack", r"(chair|stool) (breaks|snaps|cracks|collapses)|gãy ghế|ghế gãy"),
    ("foley_table_slap", r"(slams|slaps|thumps|bangs)( on)? the table|đập bàn"),
    ("foley_motorbike_far", r"motorbike|scooter|xe máy"),
    ("foley_welding_spark", r"welding|welds"),
    ("foley_phone_buzz", r"phone (buzzes|vibrates|rings)|điện thoại rung"),
    ("foley_tea_pour", r"pours (the |some |iced )*tea|rót trà"),
)
MAX_FOLEY_EVENTS = 3


def _save_wav(path: Path, samples: list[float]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    peak = max((abs(s) for s in samples), default=1.0) or 1.0
    scale = 28000.0 / peak if peak > 1.0 else 28000.0
    data = struct.pack(f"<{len(samples)}h", *(max(-32767, min(32767, int(s * scale))) for s in samples))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(data)


def _wind(sec: float = 6.0, seed: int = 1) -> list[float]:
    rng = random.Random(seed)
    n = int(sec * SAMPLE_RATE)
    out: list[float] = []
    acc = 0.0
    for i in range(n):
        acc = 0.985 * acc + 0.015 * rng.uniform(-1.0, 1.0)
        sway = 0.55 + 0.45 * math.sin(2 * math.pi * 0.25 * i / SAMPLE_RATE)
        out.append(acc * sway * 3.5)
    return out


def _birds(sec: float = 6.0, seed: int = 2) -> list[float]:
    rng = random.Random(seed)
    n = int(sec * SAMPLE_RATE)
    out = [0.0] * n
    for start_s in (0.4, 1.9, 3.3, 4.8):
        start = int(start_s * SAMPLE_RATE)
        dur = int(0.18 * SAMPLE_RATE)
        base = rng.uniform(2400.0, 3400.0)
        for j in range(min(dur, n - start)):
            t = j / SAMPLE_RATE
            env = math.sin(math.pi * j / dur)
            freq = base + 600.0 * math.sin(2 * math.pi * 14.0 * t)
            out[start + j] += 0.35 * env * math.sin(2 * math.pi * freq * t)
    return out


def _river(sec: float = 6.0, seed: int = 3) -> list[float]:
    rng = random.Random(seed)
    n = int(sec * SAMPLE_RATE)
    out: list[float] = []
    a = b = 0.0
    for i in range(n):
        w = rng.uniform(-1.0, 1.0)
        a = 0.92 * a + 0.08 * w
        b = 0.98 * b + 0.02 * a
        ripple = 0.7 + 0.3 * math.sin(2 * math.pi * 0.6 * i / SAMPLE_RATE)
        out.append((a - 0.5 * b) * ripple * 2.2)
    return out


def _rain(sec: float = 6.0, seed: int = 4) -> list[float]:
    rng = random.Random(seed)
    n = int(sec * SAMPLE_RATE)
    out: list[float] = []
    acc = 0.0
    for _ in range(n):
        acc = 0.7 * acc + 0.3 * rng.uniform(-1.0, 1.0)
        out.append(acc * 0.5)
    return out


def _ting_ting() -> list[float]:
    n = int(0.9 * SAMPLE_RATE)
    out = [0.0] * n
    for offset, freq in ((0.0, 1318.5), (0.18, 1760.0)):
        start = int(offset * SAMPLE_RATE)
        for j in range(n - start):
            t = j / SAMPLE_RATE
            env = math.exp(-5.5 * t)
            out[start + j] += 0.45 * env * (math.sin(2 * math.pi * freq * t) + 0.3 * math.sin(4 * math.pi * freq * t))
    return out


def _motorbike() -> list[float]:
    n = int(2.6 * SAMPLE_RATE)
    rng = random.Random(5)
    out: list[float] = []
    phase = 0.0
    for i in range(n):
        u = i / n
        env = math.sin(math.pi * u) ** 1.4
        rpm = 65.0 + 40.0 * math.sin(math.pi * u)
        phase += 2 * math.pi * rpm / SAMPLE_RATE
        buzz = math.sin(phase) + 0.5 * math.sin(2 * phase) + 0.25 * math.sin(3 * phase) + 0.15 * rng.uniform(-1, 1)
        out.append(0.35 * env * buzz)
    return out


def _tea_pour() -> list[float]:
    n = int(1.6 * SAMPLE_RATE)
    rng = random.Random(6)
    out: list[float] = []
    acc = 0.0
    for i in range(n):
        u = i / n
        env = math.sin(math.pi * u)
        acc = 0.85 * acc + 0.15 * rng.uniform(-1.0, 1.0)
        bubble = math.sin(2 * math.pi * (420.0 + 380.0 * u) * i / SAMPLE_RATE)
        out.append(env * (0.4 * acc + 0.18 * bubble))
    return out


def _seed_crack() -> list[float]:
    n = int(0.45 * SAMPLE_RATE)
    rng = random.Random(7)
    out = [0.0] * n
    for offset in (0.04, 0.22):
        start = int(offset * SAMPLE_RATE)
        for j in range(int(0.03 * SAMPLE_RATE)):
            env = math.exp(-120.0 * j / SAMPLE_RATE)
            out[start + j] += 0.7 * env * rng.uniform(-1.0, 1.0)
    return out


def _chair_crack() -> list[float]:
    n = int(0.65 * SAMPLE_RATE)
    rng = random.Random(8)
    out = [0.0] * n
    for offset, decay in ((0.02, 45.0), (0.14, 28.0)):
        start = int(offset * SAMPLE_RATE)
        for j in range(int(0.18 * SAMPLE_RATE)):
            t = j / SAMPLE_RATE
            env = math.exp(-decay * t)
            snap = rng.uniform(-1.0, 1.0) + 0.6 * math.sin(2 * math.pi * 160.0 * t)
            out[start + j] += 0.65 * env * snap
    return out


def _table_slap() -> list[float]:
    n = int(0.35 * SAMPLE_RATE)
    rng = random.Random(9)
    out: list[float] = []
    for i in range(n):
        t = i / SAMPLE_RATE
        env = math.exp(-26.0 * t)
        thump = math.sin(2 * math.pi * 110.0 * t) + 0.5 * rng.uniform(-1.0, 1.0) * math.exp(-70.0 * t)
        out.append(0.8 * env * thump)
    return out


def _welding_spark() -> list[float]:
    n = int(1.2 * SAMPLE_RATE)
    rng = random.Random(10)
    out: list[float] = []
    for i in range(n):
        t = i / SAMPLE_RATE
        env = math.sin(math.pi * i / n)
        crackle = rng.uniform(-1.0, 1.0) if rng.random() > 0.35 else 0.0
        hum = 0.2 * math.sin(2 * math.pi * 100.0 * t)
        out.append(env * (0.55 * crackle + hum))
    return out


def _phone_buzz() -> list[float]:
    n = int(0.9 * SAMPLE_RATE)
    out: list[float] = []
    for i in range(n):
        t = i / SAMPLE_RATE
        burst = 1.0 if (0.05 <= t <= 0.32 or 0.48 <= t <= 0.75) else 0.0
        out.append(0.45 * burst * (math.sin(2 * math.pi * 185.0 * t) + 0.4 * math.sin(2 * math.pi * 370.0 * t)))
    return out


GENERATORS = {
    "ambient_bamboo_wind": _wind,
    "ambient_garden_birds": _birds,
    "ambient_river_water": _river,
    "ambient_rain_village": _rain,
    "foley_ting_ting": _ting_ting,
    "foley_motorbike_far": _motorbike,
    "foley_tea_pour": _tea_pour,
    "foley_seed_crack": _seed_crack,
    "foley_chair_crack": _chair_crack,
    "foley_table_slap": _table_slap,
    "foley_welding_spark": _welding_spark,
    "foley_phone_buzz": _phone_buzz,
}


def ensure_sfx_pack(sfx_dir: Path) -> list[Path]:
    """Generate any missing royalty-free ambient/foley WAV files into assets/sfx/."""
    created: list[Path] = []
    for name, fn in GENERATORS.items():
        path = sfx_dir / f"{name}.wav"
        if not path.exists():
            _save_wav(path, fn())
            created.append(path)
    return created


def detect_context_foley(
    script: EpisodeScript, timeline: list[TimelineEntry], sfx_dir: Path, max_events: int = MAX_FOLEY_EVENTS
) -> list[tuple[Path, float]]:
    """A few prop sounds, each at the moment an action or a silent beat makes it. No action, no sound."""
    lines = script.ordered_lines()
    cues: list[tuple[Path, float]] = []
    used: set[str] = set()
    for entry in timeline:
        line = lines[entry.index][1]
        moments = [(line.action or "", entry.start + 0.2), (line.beat.description if line.beat else "", entry.end)]
        for text, when in moments:
            for name, pattern in CONTEXT_FOLEY_RULES:
                path = sfx_dir / f"{name}.wav"
                if len(cues) >= max_events or name in used or not path.exists():
                    continue
                if re.search(rf"\b(?:{pattern})\b", text.lower()):
                    cues.append((path, max(0.2, when)))
                    used.add(name)
                    break
    return cues
