"""Script Builder Layer: director briefs and strict script validation (> 1 minute rule)."""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from vcu_studio.core.atomic import atomic_write_text
from vcu_studio.core.duration_policy import DurationError, DurationPolicy
from vcu_studio.core.lore_manager import PHASE_LENGTH, LoreManager, is_phase_finale
from vcu_studio.core.models import (
    EpisodeCommit,
    EpisodeSummary,
    Setup,
    UniverseState,
    WorldBible,
)
from vcu_studio.core.script_models import LAYERS, EpisodeScript
from vcu_studio.core.voice_profiles import DEFAULT_PROFILES, fallback_profile
from vcu_studio.engines.news_scraper import NewsItem, is_sensitive
from vcu_studio.engines.text_normalizer import spoken_word_count

HOOK_MAX_SEC = 10.0
DIALECT_NOTES = [
    "Phương ngữ Quảng Nam dùng vừa phải, dễ hiểu toàn quốc: răng (sao), rứa (vậy), mô (đâu), tê (kia), "
    "mi (mày), tau (tao), thiệt hông trời.",
    "Tương phản giọng: dân làng gốc nói giọng Quảng; Thầy Hùng giọng Bắc trí thức; Bé Na giọng Nam Gen Z; "
    "Đen 'Đất Đai' cố giả giọng phố.",
]
FRACTIONS = (("hook", 0.08), ("banter", 0.62), ("twist", 0.19), ("post_credit", 0.11))
PURPOSES = {
    "hook": "Mở thẳng vào cú sốc thời sự tuần dưới góc nhìn xóm làng",
    "banter": "Tung hứng châm biếm giữa 2-3 nhân vật + cài Easter Egg nợ nần/sự kiện cũ",
    "twist": "Cú bẻ lái bóc mẽ thói sĩ diện hoặc sự thật phũ phàng",
    "post_credit": "Hé lộ sự kiện tuần sau / nhân vật tuyến phụ xuất hiện (new_setup)",
}
HOME_LOCATION = {
    "cu_ti": "xuong_han_cu_ti",
    "thay_giao_hung": "vuon_rau_thay_hung",
    "be_na": "kho_livestream_be_na",
    "ba_tam": "tap_hoa_ba_tam",
    "bac_truong_thon": "cong_lang_bang_tin",
    "chi_dau": "cong_lang_bang_tin",
    "den_dat_dai": "bai_dat_quy_hoach_bo_de",
}


class BriefError(Exception):
    pass


class CharBrief(BaseModel):
    id: str
    name: str
    species: str
    role: str
    personality: str
    running_gag: str
    voice: str
    region: str = ""
    vocal_tics: str = ""


class ConflictBrief(BaseModel):
    id: str
    title: str
    description: str
    characters: list[str]


class LocationBrief(BaseModel):
    id: str
    name: str
    description: str
    scene_image: str
    character_crops: dict[str, list[int]]


class LayerSpec(BaseModel):
    name: str
    start_sec: float
    end_sec: float
    word_budget: int
    purpose: str


class DirectorBrief(BaseModel):
    channel_name: str
    village_name: str
    episode: int
    phase: int
    is_finale: bool
    finale_note: str
    headline: str
    news: list[NewsItem]
    characters: list[CharBrief]
    conflict: ConflictBrief | None
    location: LocationBrief
    easter_eggs: list[str]
    pay_off_setup: Setup | None
    debts: dict[str, int]
    recent_episodes: list[EpisodeSummary]
    structure: list[LayerSpec]
    word_range: tuple[int, int]
    min_sec: float
    max_sec: float
    target_min_sec: float
    target_max_sec: float
    rules: list[str]
    missing_assets: list[str]
    dialect_notes: list[str] = []


class Issue(BaseModel):
    code: str
    message: str
    words_delta: int | None = None


class ValidationReport(BaseModel):
    ok: bool
    errors: list[Issue]
    estimated_seconds: float
    word_count: int


class SaveResult(ValidationReport):
    path: Path | None = None


# ------------------------------------------------------------------------ brief
def _pick_conflict(bible: WorldBible, state: UniverseState, episode: int) -> Any:
    last = set(state.episode_history_summary[-1].characters) if state.episode_history_summary else set()
    n = len(bible.conflicts)
    ranked = min(
        enumerate(bible.conflicts), key=lambda ic: (len(last & set(ic[1].characters)), (ic[0] - (episode - 1)) % n)
    )
    return ranked[1]


def _easter_eggs(bible: WorldBible, state: UniverseState, cast: list[str]) -> list[str]:
    names = {c.id: c.name for c in bible.characters}
    eggs: list[str] = []
    for cid in cast:
        debt = state.characters[cid].debt_to_ba_tam
        if debt:
            eggs.append(f"Sổ nợ Bà Tám: {names[cid]} đang nợ {debt:,}đ".replace(",", "."))
    eggs.extend(f"Tập {ev.episode}: {ev.text}" for ev in reversed(state.canon_events[-3:]))
    if not eggs:
        gags = {c.id: c.running_gag for c in bible.characters}
        eggs = [f"Running gag của {names[cid]}: {gags[cid]}" for cid in cast[:2]]
    return eggs[:5]


def _structure(policy: DurationPolicy) -> list[LayerSpec]:
    total = (policy.target_min_sec + policy.target_max_sec) / 2
    words_total = total * policy.words_per_sec - 10
    specs: list[LayerSpec] = []
    cursor = 0.0
    for i, (name, frac) in enumerate(FRACTIONS):
        end = round(total, 1) if i == len(FRACTIONS) - 1 else round(cursor + total * frac, 1)
        specs.append(
            LayerSpec(
                name=name, start_sec=cursor, end_sec=end, word_budget=round(frac * words_total), purpose=PURPOSES[name]
            )
        )
        cursor = end
    return specs


def build_director_brief(
    bible: WorldBible,
    state: UniverseState,
    policy: DurationPolicy,
    *,
    topic: str | None = None,
    news: list[NewsItem] | None = None,
    characters: list[str] | None = None,
    scene_id: str | None = None,
    root: Path | None = None,
) -> DirectorBrief:
    episode = state.episode_count + 1
    phase = (episode - 1) // PHASE_LENGTH + 1
    finale = is_phase_finale(episode)
    by_id = {c.id: c for c in bible.characters}
    for cid in characters or []:
        if cid not in by_id:
            raise BriefError(f"unknown character '{cid}'")
    locations = {loc.id: loc for loc in bible.locations}
    if scene_id is not None and scene_id not in locations:
        raise BriefError(f"unknown scene '{scene_id}'")

    conflict = _pick_conflict(bible, state, episode) if bible.conflicts else None
    if finale:
        cast = list(by_id)
    elif characters:
        cast = list(characters)
        conflict = next((c for c in bible.conflicts if len(set(c.characters) & set(cast)) >= 2), None)
    elif conflict is not None:
        cast = conflict.characters[:3]
    else:
        cast = list(by_id)[:2]

    if scene_id is not None:
        location = locations[scene_id]
    elif finale:
        location = bible.locations[0]
    else:
        weights = [
            loc.frequency * (1 + 2 * sum(1 for c in cast if HOME_LOCATION.get(c) == loc.id)) for loc in bible.locations
        ]
        location = random.Random(episode).choices(bible.locations, weights)[0]

    pay_off = LoreManager.oldest_open_setup(state)
    finale_note = ""
    if finale:
        finale_note = next((p.finale for p in bible.phases if p.number == phase), "")
    headline = topic or (news[0].title if news else "Chuyện thường ngày ở Vườn Cừa")
    lo, hi = policy.word_range()
    rules = [
        f"BẮT BUỘC: video phải dài hơn 1 phút - thời lượng {policy.min_sec:.0f}-{policy.max_sec:.0f}s "
        f"(mục tiêu {policy.target_min_sec:.0f}-{policy.target_max_sec:.0f}s), tức {lo}-{hi} từ thoại; "
        "kịch bản ngắn hơn sẽ bị từ chối.",
        "Cấu trúc 4 lớp: Hook -> Tung hứng & Easter Egg -> Plot Twist -> Post-Credit.",
        "Ưu tiên tính hài hước kết hợp châm biếm trào phúng trực diện kiểu Số Đỏ / Chí Phèo (ẩn dụ dễ hiểu, ăn ngay trong video ngắn); "
        "bám sát trend thời sự chính thống và kể gọn trong bối cảnh câu chuyện đời sống trong làng.",
        "Hình ảnh điện ảnh (phim cốt truyện 3D): mỗi câu thoại và `beat` có `shot` riêng (1–3 nhân vật, `staging` tiếng "
        "Anh, `framing`, `location`/`angle` tùy chọn); hành động khớp hoàn cảnh; chuyển cảnh theo nội dung tập (cùng hoặc "
        "khác địa điểm trong Tam Kỳ), không ép số lần; bố trí có chiều sâu, không xếp hàng ngang.",
        "Nhắc ít nhất 1 Easter Egg (sổ nợ Bà Tám / sự kiện tập cũ) trong easter_eggs.",
        "Post-Credit phải cài 1 new_setup cho tập sau (kèm new_setup_characters).",
        "Nội dung an toàn chính sách TikTok: không chính trị, tôn giáo, bạo lực, tự hại.",
        "Thoại đúng vocal tics của từng nhân vật; phương ngữ Quảng Nam dùng vừa phải (xem dialect_notes). "
        "Có thể gắn emotion và vocal_fx (megaphone | phone_call) cho từng câu.",
    ]
    if pay_off is not None:
        rules.append(f"Phải giải quyết setup cũ {pay_off.id}: {pay_off.text} (điền pays_off_setup_id).")
    if finale:
        rules.append("Tập chốt Phase (crossover): đủ 10 nhân vật xuất hiện.")

    missing: list[str] = []
    if root is not None:
        for cid in cast:
            if not (root / by_id[cid].image).exists():
                missing.append(f"character image: {cid} ({by_id[cid].image})")
        if not (root / location.scene_image).exists():
            missing.append(f"scene image: {location.id} ({location.scene_image})")

    return DirectorBrief(
        channel_name=bible.channel_name,
        village_name=bible.village_name,
        episode=episode,
        phase=phase,
        is_finale=finale,
        finale_note=finale_note,
        headline=headline,
        news=news or [],
        characters=[
            CharBrief(
                id=c,
                name=by_id[c].name,
                species=by_id[c].species,
                role=by_id[c].role,
                personality=by_id[c].personality,
                running_gag=by_id[c].running_gag,
                voice=by_id[c].voice.edge_voice,
                region=DEFAULT_PROFILES.get(c, fallback_profile(c)).region,
                vocal_tics=DEFAULT_PROFILES.get(c, fallback_profile(c)).vocal_tics,
            )
            for c in cast
        ],
        conflict=ConflictBrief(**conflict.model_dump()) if conflict is not None else None,
        location=LocationBrief(
            id=location.id,
            name=location.name,
            description=location.description,
            scene_image=location.scene_image,
            character_crops=location.character_crops,
        ),
        easter_eggs=_easter_eggs(bible, state, cast),
        pay_off_setup=pay_off,
        debts={k: v.debt_to_ba_tam for k, v in state.characters.items() if v.debt_to_ba_tam},
        recent_episodes=state.episode_history_summary[-3:],
        structure=_structure(policy),
        word_range=(lo, hi),
        min_sec=policy.min_sec,
        max_sec=policy.max_sec,
        target_min_sec=policy.target_min_sec,
        target_max_sec=policy.target_max_sec,
        rules=rules,
        missing_assets=missing,
        dialect_notes=DIALECT_NOTES,
    )


def render_brief_prompt(brief: DirectorBrief) -> str:
    lines = [
        f'Bạn là Showrunner của kênh TikTok "{brief.channel_name}" (làng {brief.village_name}).',
        f"Viết kịch bản tập {brief.episode} (Phase {brief.phase}) về: {brief.headline}.",
        f"Địa điểm: {brief.location.name} ({brief.location.id}). Dàn nhân vật:",
        *[
            f"- {c.id}: {c.name} ({c.species}, {c.role}) - {c.personality} | gag: {c.running_gag}"
            for c in brief.characters
        ],
    ]
    if brief.conflict:
        lines.append(f"Tuyến xung đột: {brief.conflict.title} - {brief.conflict.description}")
    lines += [f"  giọng {c.name}: {c.region} {c.vocal_tics}" for c in brief.characters]
    lines += brief.dialect_notes
    lines.append("Easter Egg gợi ý: " + "; ".join(brief.easter_eggs))
    if brief.finale_note:
        lines.append(f"Tập chốt Phase: {brief.finale_note}")
    lines.append("Cấu trúc:")
    lines += [
        f"- {s.name} {s.start_sec:.0f}-{s.end_sec:.0f}s (~{s.word_budget} từ): {s.purpose}" for s in brief.structure
    ]
    lines.append("Quy tắc:")
    lines += [f"{i}. {r}" for i, r in enumerate(brief.rules, start=1)]
    lines.append(f"Tổng {brief.word_range[0]}-{brief.word_range[1]} từ thoại. Trả về EpisodeScript JSON.")
    return "\n".join(lines)


# ------------------------------------------------------------------- validation
def validate_script(
    script: EpisodeScript,
    bible: WorldBible,
    state: UniverseState,
    policy: DurationPolicy,
    finale_full_cast: bool = True,
) -> ValidationReport:
    errors: list[Issue] = []
    known = {c.id for c in bible.characters}
    for layer in LAYERS:
        if not getattr(script, layer):
            errors.append(Issue(code="EMPTY_LAYER", message=f"layer '{layer}' has no lines"))
    for cid in script.characters:
        if cid not in known:
            errors.append(Issue(code="UNKNOWN_CHARACTER", message=f"unknown character '{cid}'"))
    for speaker in sorted({line.character_id for _, line in script.ordered_lines()} - set(script.characters)):
        errors.append(Issue(code="SPEAKER_NOT_IN_CAST", message=f"'{speaker}' speaks but is not in characters"))
    if script.location_id not in {loc.id for loc in bible.locations}:
        errors.append(Issue(code="UNKNOWN_LOCATION", message=f"unknown location '{script.location_id}'"))

    words = sum(spoken_word_count(line.text, None, line.character_id) for _, line in script.ordered_lines())
    estimated = policy.estimate_seconds(words, script.pause_total())
    try:
        policy.check(estimated)
    except DurationError as exc:
        errors.append(Issue(code=exc.code, message=str(exc), words_delta=exc.words_delta))
    if script.layer_seconds("hook", policy.words_per_sec) > HOOK_MAX_SEC:
        errors.append(Issue(code="HOOK_TOO_LONG", message=f"hook must be <= {HOOK_MAX_SEC:.0f}s"))
    if not [e for e in script.easter_eggs if e.strip()]:
        errors.append(Issue(code="NO_EASTER_EGG", message="at least one Easter Egg is required"))

    if script.pays_off_setup_id is not None:
        if not any(s.id == script.pays_off_setup_id and s.resolved_ep is None for s in state.open_setups):
            errors.append(Issue(code="BAD_SETUP", message=f"setup {script.pays_off_setup_id} is not open"))
    elif LoreManager.oldest_open_setup(state) is not None:
        errors.append(Issue(code="MUST_PAY_OFF_SETUP", message="an open setup exists and must be paid off"))
    if finale_full_cast and is_phase_finale(state.episode_count + 1) and not known <= set(script.characters):
        errors.append(Issue(code="FINALE_CAST_INCOMPLETE", message="phase finale needs all characters"))
    if any(is_sensitive(t) for t in [script.title, script.caption, *(x.text for _, x in script.ordered_lines())]):
        errors.append(Issue(code="SENSITIVE_CONTENT", message="script contains TikTok-sensitive topics"))
    return ValidationReport(ok=not errors, errors=errors, estimated_seconds=estimated, word_count=words)


def validate_and_save_script(
    payload: str | dict[str, Any], bible: WorldBible, state: UniverseState, policy: DurationPolicy, root: Path
) -> SaveResult:
    try:
        data = json.loads(payload) if isinstance(payload, str) else payload
        script = EpisodeScript.model_validate(data)
    except (json.JSONDecodeError, ValidationError) as exc:
        return SaveResult(
            ok=False, errors=[Issue(code="SCHEMA", message=str(exc))], estimated_seconds=0.0, word_count=0
        )
    report = validate_script(script, bible, state, policy)
    path: Path | None = None
    if report.ok:
        path = root / "output" / f"ep_{state.episode_count + 1:03d}" / "script.json"
        atomic_write_text(path, json.dumps(script.model_dump(), ensure_ascii=False, indent=2) + "\n")
    return SaveResult(**report.model_dump(), path=path)


def script_to_commit(script: EpisodeScript, duration_sec: float) -> EpisodeCommit:
    return EpisodeCommit(
        title=script.title,
        summary=script.summary,
        characters=script.characters,
        location_id=script.location_id,
        duration_sec=duration_sec,
        easter_eggs=script.easter_eggs,
        pays_off_setup_id=script.pays_off_setup_id,
        new_setup=script.new_setup,
        new_setup_characters=script.new_setup_characters,
        debt_changes=script.debt_changes,
        status_updates=script.status_updates,
        canon_events=script.canon_events,
    )
