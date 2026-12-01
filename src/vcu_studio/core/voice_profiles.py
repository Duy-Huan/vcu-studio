"""Voice casting: 40 characters with dialect, vocal tics, emotions and edge-tts fallback settings."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel

from vcu_studio.core import voice_cast
from vcu_studio.core.atomic import atomic_write_text
from vcu_studio.core.models import Voice, WorldBible

NAM = "vi-VN-NamMinhNeural"
HOAI = "vi-VN-HoaiMyNeural"


class F5Settings(BaseModel):
    nfe_step: int = 32
    cross_fade_duration: float = 0.15


class VoiceProfile(BaseModel):
    character_id: str
    region: str
    vocal_tics: str
    emotions: list[str]
    edge_voice: str
    edge_rate: str
    edge_pitch: str
    speed_multiplier: float
    timbre: float = 1.0  # formant scale: <1 bigger, deeper chest; >1 smaller, brighter throat


def timbre_filter(timbre: float, sample_rate: int) -> str:
    """FFmpeg chain that changes who is speaking without changing how long the line lasts."""
    if timbre == 1.0:
        return ""
    return f"asetrate={round(sample_rate * timbre)},aresample={sample_rate},atempo={1 / timbre:.6f}"


class VoiceProfiles(BaseModel):
    profiles: dict[str, VoiceProfile]


def make_profile(
    cid: str, region: str, tics: str, emotions: list[str], voice: str, rate: str, pitch: str, timbre: float = 1.0
) -> VoiceProfile:
    speed = round(1 + int(rate.rstrip("%")) / 100, 2)
    return VoiceProfile(
        character_id=cid,
        region=region,
        vocal_tics=tics,
        emotions=emotions,
        edge_voice=voice,
        edge_rate=rate,
        edge_pitch=pitch,
        speed_multiplier=speed,
        timbre=timbre,
    )


_ROWS: list[tuple[str, str, str, list[str], str, str, str, float]] = [
    (
        "cau_vang",
        "Quảng Nam pha phổ thông, trầm khàn, khề khà kiểu đàn anh từng trải.",
        'Kéo dài "À thì...", "Cái tầm vĩ mô...", hay hụt hơi lúc bị đòi nợ.',
        ["normal", "arrogant", "panicked"],
        NAM,
        "-5%",
        "-6Hz",
        0.93,
    ),
    (
        "meo_muop",
        "Giọng Quảng thanh, cao, ngây thơ nhưng lanh chanh.",
        'Lên giọng cuối câu hỏi ("Răng rứa anh Vàng?"), chốt câu gọn lỏn.',
        ["normal", "shocked", "sarcastic"],
        NAM,
        "+10%",
        "+14Hz",
        1.12,
    ),
    (
        "ba_tam",
        "Giọng Quảng Nam rặt, nữ trung niên, đanh thép, vang.",
        'Nói liền một hơi khi đòi nợ, hay chêm "Trời đất ơi", "Mi liệu hồn".',
        ["normal", "angry", "gossip"],
        HOAI,
        "+12%",
        "-4Hz",
        1.0,
    ),
    (
        "bac_truong_thon",
        "Nam trung niên miền Trung, ồm ồm kiểu đọc thông báo.",
        'Hắng giọng "E hèm", nhấn mạnh từ hành chính ("Quán triệt"). Có filter Loa Phường.',
        ["normal", "official", "panicked"],
        NAM,
        "-14%",
        "-10Hz",
        0.86,
    ),
    (
        "anh_ba_shiper",
        "Nam trẻ giọng Quảng/Nam, hớt hải, thở dốc.",
        "Nói gấp gáp như vừa chạy xe ngoài nắng về báo tin nóng.",
        ["normal", "rushed", "exhausted"],
        NAM,
        "+18%",
        "+6Hz",
        1.06,
    ),
    (
        "den_dat_dai",
        "Trai làng Quảng cố giả giọng Sài Gòn/Hà Nội ra vẻ đại gia.",
        'Cười khẩy đầu câu, hay chêm tiếng Anh bồi ("Tầm nhìn", "Sộp").',
        ["normal", "arrogant", "panicked"],
        NAM,
        "+8%",
        "+14Hz",
        0.965,
    ),
    (
        "cu_ti",
        "Nam Quảng trầm, mộc mạc, hơi rụt rè, chân chất.",
        'Hay ngập ngừng ("Ờ... thì..."), lúc ghen giọng gằn xuống cục súc.',
        ["normal", "shy", "angry"],
        NAM,
        "-10%",
        "-6Hz",
        0.895,
    ),
    (
        "thay_giao_hung",
        "Giọng Bắc chuẩn trí thức, nhẹ nhàng, tròn vành rõ chữ.",
        'Từ tốn, hay chêm thuật ngữ công nghệ ("Startup", "Chuyển đổi số").',
        ["normal", "explaining", "sad"],
        NAM,
        "+0%",
        "+0Hz",
        1.0,
    ),
    (
        "be_na",
        "Nữ miền Nam / Gen Z phố thị, lanh lảnh, năng lượng cao.",
        'Giọng kéo dài kiểu chốt đơn ("Chốt đơn cho chị yêu nha").',
        ["normal", "excited", "dramatic"],
        HOAI,
        "+20%",
        "+10Hz",
        1.0,
    ),
    (
        "chi_dau",
        "Nữ Quảng thanh lịch, dứt khoát, nghiêm túc.",
        "Ngắt câu dứt khoát, không kéo dài đuôi, uy quyền cán bộ xã.",
        ["normal", "strict", "warm"],
        HOAI,
        "+4%",
        "+2Hz",
        1.0,
    ),
]
_BASE = {"nam": NAM, "nu": HOAI}
_ROWS += [(*row[:4], _BASE[row[4]], *row[5:]) for row in voice_cast.ROWS]
DEFAULT_PROFILES = {row[0]: make_profile(*row) for row in _ROWS}


def voice_from_profile(profile: VoiceProfile) -> Voice:
    return Voice(
        edge_voice=profile.edge_voice,
        pitch=profile.edge_pitch,
        rate=profile.edge_rate,
        ref_wav=f"assets/voices/{profile.character_id}/normal.wav",
        speed=profile.speed_multiplier,
    )


def fallback_profile(cid: str) -> VoiceProfile:
    return make_profile(cid, "phổ thông", "", ["normal"], NAM, "+0%", "+0Hz")


def apply_profiles_to_bible(bible: WorldBible, profiles: VoiceProfiles) -> WorldBible:
    characters = [
        c.model_copy(
            update={"voice": voice_from_profile(profiles.profiles[c.id]) if c.id in profiles.profiles else c.voice}
        )
        for c in bible.characters
    ]
    return bible.model_copy(update={"characters": characters})


def _path(root: Path) -> Path:
    return root / "data" / "voice_profiles.json"


def load_profiles(root: Path) -> VoiceProfiles:
    path = _path(root)
    if not path.exists():
        return VoiceProfiles(profiles=dict(DEFAULT_PROFILES))
    return VoiceProfiles.model_validate_json(path.read_text(encoding="utf-8"))


def save_profiles(root: Path, profiles: VoiceProfiles) -> None:
    atomic_write_text(_path(root), json.dumps(profiles.model_dump(), ensure_ascii=False, indent=2) + "\n")


def ensure_voice_data(root: Path) -> None:
    """Create default profiles, pronunciation dictionary and manifest skeletons without overwriting user data."""
    from vcu_studio.engines.text_normalizer import PronunciationDict, save_pronunciations

    if not _path(root).exists():
        save_profiles(root, VoiceProfiles(profiles=dict(DEFAULT_PROFILES)))
    if not (root / "data" / "pronunciation_dict.json").exists():
        save_pronunciations(root, PronunciationDict())
    for cid, profile in load_profiles(root).profiles.items():
        manifest = root / "assets" / "voices" / cid / "manifest.json"
        if not manifest.exists():
            atomic_write_text(manifest, json.dumps({f"{e}.wav": "" for e in profile.emotions}, indent=2) + "\n")
