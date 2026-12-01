from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from vcu_studio.core.duration_policy import DurationPolicy
from vcu_studio.core.runner import CommandError
from vcu_studio.engines import video_editor as ve
from vcu_studio.engines.shot_director import Shot
from vcu_studio.engines.tts_engine import TimelineEntry


class FakeRunner:
    def __init__(self, fail_on: str | None = None, out: str = "") -> None:
        self.cmds: list[list[str]] = []
        self.fail_on, self.out = fail_on, out

    def run(self, cmd: list[str]) -> str:
        self.cmds.append(cmd)
        if self.fail_on and self.fail_on in cmd:
            raise CommandError("boom")
        return self.out


def shot(**kw: Any) -> Shot:
    base: dict[str, Any] = dict(
        index=0,
        start=0.0,
        end=5.0,
        shot_type="closeup_dynamic",
        image="a.png",
        focus=(0.5, 0.5),
        zoom_from=1.0,
        zoom_to=1.06,
        speaker="cau_vang",
        layer="banter",
        lip_clip=None,
    )
    base.update(kw)
    return Shot(**base)


def test_warm_film_preset_values() -> None:
    f = ve.COLOR_PRESETS["vuon_cua_warm_film"]
    assert "eq=contrast=1.06:saturation=1.12:gamma_r=1.03:gamma_g=1.02:gamma_b=0.95" in f
    assert "vignette=PI/5" in f and "noise=alls=4:allf=t+u" in f and "unsharp=5:5:0.6" in f
    assert ve.COLOR_PRESETS["none"] == ""


def test_huong_tra_season_grades() -> None:
    bloom, summer, winter = (ve.COLOR_PRESETS[f"huong_tra_{s}"] for s in ("spring_bloom", "summer", "winter"))
    for f in (bloom, summer, winter):
        assert f.startswith("eq=") and "colorbalance=" in f and "noise=alls=" in f and "vignette=" in f
    assert "saturation=1.15" in bloom and "bh=-0.06" in bloom  # golden sưa blossom
    assert "saturation=0.92" in winter and "bs=0.03" in winter  # cool silver overcast
    assert "gamma_g=1.03" in summer  # lush canopy green
    assert ve.grade_for_season("winter") == winter
    with pytest.raises(KeyError):
        ve.grade_for_season("monsoon")


def test_ambient_defaults_by_location() -> None:
    assert "ambient_bamboo_wind" in ve.AMBIENT_BY_LOCATION["quan_tra_da_dau_ngo"]
    assert "foley_tea_pour" in ve.AMBIENT_BY_LOCATION["quan_tra_da_dau_ngo"]
    assert ve.ambient_for("mars") == ve.DEFAULT_AMBIENT


def test_ass_helpers() -> None:
    assert ve.ass_time(3725.5) == "1:02:05.50"
    assert ve.chunk_text("a b c d e f g", 3) == ["a b c", "d e f", "g"]


def test_build_ass() -> None:
    tl = [
        TimelineEntry(
            index=0,
            layer="hook",
            character_id="x",
            text="một hai ba bốn năm sáu bảy",
            start=0.0,
            end=4.0,
            wav=Path("w"),
        )
    ]
    ass = ve.build_ass(tl, tail_start=70.0, total=72.0, channel_name="Anh em Vườn Cừa")
    assert "PlayResY: 1920" in ass and "Dialogue: 0,0:00:00.00" in ass
    assert "ANH EM VƯỜN CỪA" in ass and "0:01:10.00" in ass
    assert "Montserrat ExtraBold" in ass


def test_shot_cmd_zoompan_and_lip(tmp_path: Path) -> None:
    cmd = ve.build_shot_cmd(
        shot(), tmp_path / "a.png", tmp_path / "s.mp4", fps=30, encoder=ve.EncoderChoice("libx264", ["-c:v", "libx264"])
    )
    joined = " ".join(cmd)
    assert "zoompan" in joined and "d=150" in joined and "1920" in joined and cmd[-1].endswith("s.mp4")
    lip = ve.build_shot_cmd(
        shot(lip_clip="c.mp4"),
        tmp_path / "a.png",
        tmp_path / "s.mp4",
        fps=30,
        encoder=ve.EncoderChoice("libx264", ["-c:v", "libx264"]),
    )
    assert not any(a.startswith("scale=2160") for a in lip) and "c.mp4" in lip and "-ss" not in lip
    late = ve.build_shot_cmd(
        shot(lip_clip="c.mp4", start=2.0, clip_offset=1.5),
        tmp_path / "a.png",
        tmp_path / "s.mp4",
        fps=30,
        encoder=ve.EncoderChoice("libx264", ["-c:v", "libx264"]),
    )
    # after a cutaway the lip clip resumes where the voice is, so the mouth stays in sync
    assert late[late.index("-ss") + 1] == "1.500" and late.index("-ss") < late.index("-i")
    assert late[late.index("-t") + 1] == "3.000"


def test_audio_mix_four_layers(tmp_path: Path) -> None:
    cmd = ve.build_audio_mix_cmd(
        tmp_path / "d.wav",
        72.0,
        tmp_path / "bgm.wav",
        [tmp_path / "amb.wav"],
        [(tmp_path / "pour.wav", 10.5)],
        tmp_path / "mix.wav",
    )
    j = " ".join(cmd)
    assert "loudnorm=I=-14" in j and "volume=-22dB" in j and "volume=-26dB" in j and "volume=-8dB" in j
    assert "adelay=10500|10500" in j and "amix=inputs=4" in j


def test_audio_mix_minimal_uses_synthetic_bed(tmp_path: Path) -> None:
    cmd = ve.build_audio_mix_cmd(tmp_path / "d.wav", 70.0, None, [], [], tmp_path / "mix.wav")
    j = " ".join(cmd)
    assert "anoisesrc" in j and "amix=inputs=2" in j and "loudnorm=I=-14" in j


def test_select_encoder() -> None:
    ok = ve.select_encoder(FakeRunner(), prefer_gpu=True, fast=False)
    assert ok.name == "h264_nvenc"
    fb = ve.select_encoder(FakeRunner(fail_on="h264_nvenc"), prefer_gpu=True, fast=False)
    assert fb.name == "libx264" and "veryfast" in fb.args
    cpu = ve.select_encoder(FakeRunner(), prefer_gpu=False, fast=True)
    assert cpu.name == "libx264" and "ultrafast" in cpu.args


def test_concat_list_and_final_cmd(tmp_path: Path) -> None:
    assert ve.build_concat_list([Path("/a b.mp4"), Path("/c.mp4")]) == "file '/a b.mp4'\nfile '/c.mp4'\n"
    cmd = ve.build_final_cmd(
        tmp_path / "v.mp4",
        tmp_path / "a.wav",
        tmp_path / "s.ass",
        tmp_path / "f.mp4",
        ve.COLOR_PRESETS["vuon_cua_warm_film"],
        ve.EncoderChoice("libx264", ["-c:v", "libx264"]),
        72.0,
        tmp_path / "fonts",
    )
    j = " ".join(cmd)
    assert "vignette=PI/5" in j and "subtitles=" in j and "-t 72.0" in j and "yuv420p" in j
    plain = ve.build_final_cmd(
        tmp_path / "v.mp4",
        tmp_path / "a.wav",
        tmp_path / "s.ass",
        tmp_path / "f.mp4",
        "",
        ve.EncoderChoice("libx264", []),
        72.0,
        tmp_path / "fonts",
    )
    assert "vignette" not in " ".join(plain)
    assert ve.escape_filter_path(Path("/a:b/c'd.ass")) == "/a\\:b/c\\'d.ass"


def test_probe_duration() -> None:
    assert ve.probe_duration(FakeRunner(out="72.34\n"), Path("a.mp4")) == pytest.approx(72.34)
    with pytest.raises(ve.EditorError):
        ve.probe_duration(FakeRunner(out="N/A"), Path("a.mp4"))


def test_duration_gate() -> None:
    p = DurationPolicy()
    ve.enforce_gate(p, 72.0)
    with pytest.raises(ve.DurationGateError) as ei:
        ve.enforce_gate(p, 59.9)
    assert ei.value.code == "DURATION_TOO_SHORT"
    with pytest.raises(ve.DurationGateError):
        ve.enforce_gate(p, 99.0)


def test_whisper_aligner() -> None:
    tl = [
        TimelineEntry(
            index=i, layer="banter", character_id="x", text="t", start=i * 2.0, end=i * 2.0 + 1.5, wav=Path("w")
        )
        for i in range(2)
    ]
    seg = lambda s, e: SimpleNamespace(start=s, end=e)  # noqa: E731

    class Model:
        def __init__(self, size: str, device: str, compute_type: str) -> None:
            assert (device, compute_type) == ("cuda", "float16")

        def transcribe(self, path: str, language: str) -> tuple[list[Any], None]:
            return [seg(0.1, 1.4), seg(2.2, 3.7)], None

    aligner = ve.WhisperAligner(lambda n: SimpleNamespace(WhisperModel=Model))
    out = aligner.align(Path("d.wav"), tl)
    assert (out[0].start, out[1].end) == (0.1, 3.7)

    class Mismatch(Model):
        def transcribe(self, path: str, language: str) -> tuple[list[Any], None]:
            return [seg(0, 1)], None

    assert ve.WhisperAligner(lambda n: SimpleNamespace(WhisperModel=Mismatch)).align(Path("d.wav"), tl) == tl

    def missing(n: str) -> object:
        raise ImportError(n)

    assert ve.WhisperAligner(missing).align(Path("d.wav"), tl) == tl
    assert ve.PassthroughAligner().align(Path("d.wav"), tl) == tl


def test_concat_list_survives_a_relative_output_folder() -> None:
    # ffmpeg resolves relative entries against the list file's folder, which doubled the path
    entry = ve.build_concat_list([Path("output/ep_002/tmp/shot_000.mp4")])
    assert entry == f"file '{Path.cwd() / 'output/ep_002/tmp/shot_000.mp4'}'\n"


@pytest.mark.parametrize(("device", "compute"), [("cuda", "float16"), ("cpu", "int8")])
def test_whisper_can_run_on_the_cpu_while_the_card_renders(device: str, compute: str) -> None:
    seen: dict[str, str] = {}

    class Model:
        def __init__(self, size: str, device: str, compute_type: str) -> None:
            seen.update(device=device, compute=compute_type)

        def transcribe(self, audio: str, language: str) -> tuple[list[object], None]:
            return [], None

    loader = lambda _name: type("M", (), {"WhisperModel": Model})  # noqa: E731
    ve.WhisperAligner(loader, device=device).align(Path("a.wav"), [])
    assert seen == {"device": device, "compute": compute}
