from pathlib import Path
from typing import Any

from vcu_studio.core.script_models import EpisodeScript
from vcu_studio.engines import sfx_synth
from vcu_studio.engines.tts_engine import TimelineEntry


def test_ensure_sfx_pack_creates_all_wavs_and_is_idempotent(tmp_path: Path) -> None:
    created = sfx_synth.ensure_sfx_pack(tmp_path)
    assert len(created) == len(sfx_synth.GENERATORS)
    assert all(p.exists() and p.stat().st_size > 1000 for p in created)
    assert sfx_synth.ensure_sfx_pack(tmp_path) == []


def test_detect_context_foley_places_cues_by_dialogue_and_beats(tmp_path: Path, sample_script: dict[str, Any]) -> None:
    sfx_synth.ensure_sfx_pack(tmp_path)
    sample_script["hook"][0]["action"] = "slams the table loudly"
    sample_script["banter"][0]["text"] = "Anh Ba Shiper chạy xe máy tới quán rồi!"
    sample_script["banter"][1]["text"] = "Ting ting sổ nợ Bà Tám gọi tên kìa!"
    sample_script["banter"][2]["text"] = "Cái ghế nhựa gãy rắc rồi!"
    sample_script["banter"][3]["text"] = "Cu Tí cầm mỏ hàn sửa ghế!"
    sample_script["twist"][0]["text"] = "Điện thoại rung bần bật kìa!"
    sample_script["twist"][1]["text"] = "Rót ly trà đá uống hạ hỏa đi!"
    script = EpisodeScript.model_validate(sample_script)
    timeline = [
        TimelineEntry(
            index=i,
            layer=layer,
            character_id=line.character_id,
            text=line.text,
            start=i * 4.0,
            end=i * 4.0 + 3.0,
            wav=Path("x.wav"),
        )
        for i, (layer, line) in enumerate(script.ordered_lines())
    ]
    cues = sfx_synth.detect_context_foley(script, timeline, tmp_path, max_events=5)
    names = [p.stem for p, _ in cues]
    assert len(cues) == 5
    assert "foley_table_slap" in names and "foley_motorbike_far" in names and "foley_ting_ting" in names
    # missing sfx files are skipped safely
    assert sfx_synth.detect_context_foley(script, timeline, tmp_path / "empty") == []
