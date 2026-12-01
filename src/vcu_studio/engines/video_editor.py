"""FFmpeg command builders: warm-film grade, subtitles, 4-layer audio, NVENC/CPU encode and the 61s gate."""

from __future__ import annotations

import importlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from vcu_studio.core.duration_policy import DurationError, DurationPolicy
from vcu_studio.core.runner import CommandError, Runner
from vcu_studio.engines.shot_director import Shot
from vcu_studio.engines.tts_engine import TimelineEntry

COLOR_PRESETS = {
    "vuon_cua_warm_film": (
        "eq=contrast=1.06:saturation=1.12:gamma_r=1.03:gamma_g=1.02:gamma_b=0.95,vignette=PI/5,"
        "noise=alls=4:allf=t+u,unsharp=5:5:0.6"
    ),
    # Hương Trà looks per season; shared grain + vignette also glue the 3D characters onto the photographic world.
    "huong_tra_spring_bloom": (
        "eq=contrast=1.05:saturation=1.15:gamma_r=1.05:gamma_g=1.03:gamma_b=0.93,"
        "colorbalance=rm=0.04:gm=0.02:bm=-0.05:rh=0.05:gh=0.03:bh=-0.06,vignette=PI/5,"
        "noise=alls=3:allf=t+u,unsharp=5:5:0.5"
    ),
    "huong_tra_summer": (
        "eq=contrast=1.04:saturation=1.08:gamma_r=1.02:gamma_g=1.03:gamma_b=0.97,"
        "colorbalance=rs=0.02:gs=0.03:bs=-0.03:rh=0.03:bh=-0.04,vignette=PI/5,"
        "noise=alls=3:allf=t+u,unsharp=5:5:0.5"
    ),
    "huong_tra_winter": (
        "eq=contrast=1.02:saturation=0.92:gamma_r=0.99:gamma_g=1.0:gamma_b=1.03,"
        "colorbalance=rs=-0.02:bs=0.03:rh=0.02:bh=-0.01,vignette=PI/6,"
        "noise=alls=4:allf=t+u,unsharp=5:5:0.4"
    ),
    "none": "",
}


def grade_for_season(season: str) -> str:
    return COLOR_PRESETS[f"huong_tra_{season}"]


DEFAULT_AMBIENT = ["ambient_bamboo_wind", "ambient_garden_birds"]
AMBIENT_BY_LOCATION = {
    "quan_tra_da_dau_ngo": [*DEFAULT_AMBIENT, "foley_tea_pour", "foley_seed_crack"],
    "tap_hoa_ba_tam": [*DEFAULT_AMBIENT, "foley_ting_ting"],
    "cong_lang_bang_tin": [*DEFAULT_AMBIENT, "foley_motorbike_far"],
    "kho_livestream_be_na": ["ambient_garden_birds", "foley_ting_ting"],
    "xuong_han_cu_ti": ["ambient_garden_birds", "foley_motorbike_far"],
    "vuon_rau_thay_hung": DEFAULT_AMBIENT,
    "bai_dat_quy_hoach_bo_de": ["ambient_bamboo_wind", "ambient_garden_birds"],
    "quan_nhau_ven_song": ["ambient_bamboo_wind", "ambient_river_water", "foley_motorbike_far"],
    "quan_karaoke_xom": ["foley_ting_ting"],
    "ben_song_tam_ky": ["ambient_bamboo_wind", "ambient_river_water"],
    "cho_sang_huong_tra": [*DEFAULT_AMBIENT, "foley_motorbike_far"],
    "quan_cafe_vong": [*DEFAULT_AMBIENT, "foley_tea_pour"],
    "quan_mi_quang_com_ga": [*DEFAULT_AMBIENT, "foley_motorbike_far"],
    "san_dinh_lang": DEFAULT_AMBIENT,
}


BASE_VOCAL = (
    "highpass=f=90,equalizer=f=250:t=q:w=1.5:g=-3,equalizer=f=3200:t=q:w=1.2:g=3.5,"
    "acompressor=threshold=-18dB:ratio=3:attack=5:release=50"
)
VOCAL_FX = {
    "megaphone": "highpass=f=500,lowpass=f=3200,acrusher=level_in=1:level_out=1:bits=12:mode=log:aa=1,aecho=0.8:0.88:60:0.35",
    "phone_call": "highpass=f=350,lowpass=f=3000,acompressor=threshold=-16dB:ratio=4",
}
OUTDOOR_LOUDSPEAKER = "cong_lang_bang_tin"


class EditorError(Exception):
    pass


class DurationGateError(DurationError):
    """The rendered file failed the final ffprobe check (must be > 1 minute)."""


@dataclass(frozen=True)
class EncoderChoice:
    name: str
    args: list[str]


class Aligner(Protocol):
    def align(self, audio: Path, timeline: list[TimelineEntry]) -> list[TimelineEntry]: ...


def ambient_for(location_id: str) -> list[str]:
    return AMBIENT_BY_LOCATION.get(location_id, DEFAULT_AMBIENT)


# ------------------------------------------------------------------- vocal chain
def build_vocal_filter_chain(character_id: str, location_id: str, emotion: str, vocal_fx: str | None = None) -> str:
    """Phone-speaker mastering for every line, plus Loa Phường (megaphone) or phone-call colouring."""
    if vocal_fx is not None and vocal_fx not in VOCAL_FX:
        raise EditorError(f"unknown vocal_fx '{vocal_fx}' (use megaphone | phone_call)")
    fx = vocal_fx or ("megaphone" if character_id == "bac_truong_thon" and emotion == "official" else None)
    if fx is None:
        return BASE_VOCAL
    body = VOCAL_FX[fx]
    if fx == "megaphone" and location_id != OUTDOOR_LOUDSPEAKER:
        body = body.replace("aecho=0.8:0.88:60:0.35", "aecho=0.8:0.88:40:0.2")
    return f"{BASE_VOCAL},{body}"


def build_vocal_cmd(src: Path, dst: Path, chain: str) -> list[str]:
    return ["ffmpeg", "-y", "-i", str(src), "-af", chain, "-ar", "24000", "-ac", "1", str(dst)]


# --------------------------------------------------------------------- subtitles
def ass_time(t: float) -> str:
    cs = round(t * 100)
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def chunk_text(text: str, size: int) -> list[str]:
    words = text.split()
    return [" ".join(words[i : i + size]) for i in range(0, len(words), size)]


def build_ass(timeline: list[TimelineEntry], tail_start: float, total: float, channel_name: str) -> str:
    head = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n\n[V4+ Styles]\n"
        "Format: Name,Fontname,Fontsize,PrimaryColour,OutlineColour,BackColour,Bold,BorderStyle,Outline,Shadow,"
        "Alignment,MarginL,MarginR,MarginV\n"
        "Style: Default,Montserrat ExtraBold,64,&H00FFFFFF,&H00000000,&H64000000,1,1,5,1,2,60,60,380\n"
        "Style: EndCard,Montserrat ExtraBold,84,&H0000C8FF,&H00000000,&H64000000,1,1,6,2,5,60,60,0\n\n"
        "[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n"
    )
    events: list[str] = []
    for entry in timeline:
        chunks = chunk_text(entry.text, 5)
        total_words = sum(len(c.split()) for c in chunks)
        done = 0
        for chunk in chunks:
            words = len(chunk.split())
            span = entry.end - entry.start
            start = entry.start + span * done / total_words
            end = entry.start + span * (done + words) / total_words
            events.append(f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Default,,0,0,0,,{chunk}")
            done += words
    events.append(
        f"Dialogue: 1,{ass_time(tail_start)},{ass_time(total)},EndCard,,0,0,0,,{channel_name.upper()}\\NHẸN TẬP SAU"
    )
    return head + "\n".join(events) + "\n"


# ----------------------------------------------------------------------- video
def build_shot_cmd(shot: Shot, image: Path, out: Path, fps: int, encoder: EncoderChoice) -> list[str]:
    duration = shot.end - shot.start
    frames = round(duration * fps)
    if shot.lip_clip is not None:
        vf = f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps={fps},format=yuv420p"
        seek = ["-ss", f"{shot.clip_offset:.3f}"] if shot.clip_offset else []
        return [
            "ffmpeg",
            "-y",
            *seek,
            "-i",
            shot.lip_clip,
            "-t",
            f"{duration:.3f}",
            "-vf",
            vf,
            *encoder.args,
            "-an",
            str(out),
        ]
    fx, fy = shot.focus
    z = f"{shot.zoom_from}+({shot.zoom_to}-{shot.zoom_from})*on/{frames}"
    x = f"max(0,min(iw-iw/zoom,iw*{fx:.4f}-iw/zoom/2))"
    y = f"max(0,min(ih-ih/zoom,ih*{fy:.4f}-ih/zoom/2))"
    vf = f"scale=2160:3840,zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s=1080x1920:fps={fps},format=yuv420p"
    return ["ffmpeg", "-y", "-i", str(image), "-vf", vf, "-frames:v", str(frames), *encoder.args, "-an", str(out)]


def build_concat_list(paths: list[Path]) -> str:
    return "".join(f"file '{p.absolute()}'\n" for p in paths)  # relative entries resolve against the list


def escape_filter_path(path: Path) -> str:
    return str(path).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def build_final_cmd(
    video: Path,
    audio: Path,
    ass: Path,
    out: Path,
    color_filter: str,
    encoder: EncoderChoice,
    total: float,
    fontsdir: Path,
) -> list[str]:
    parts = [color_filter] if color_filter else []
    parts += [f"subtitles={escape_filter_path(ass)}:fontsdir={escape_filter_path(fontsdir)}", "format=yuv420p"]
    return [
        "ffmpeg",
        "-y",
        "-i",
        str(video),
        "-i",
        str(audio),
        "-vf",
        ",".join(parts),
        *encoder.args,
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-t",
        str(total),
        "-movflags",
        "+faststart",
        str(out),
    ]


# ----------------------------------------------------------------------- audio
def build_audio_mix_cmd(
    dialogue: Path, total: float, bgm: Path | None, ambient: list[Path], foley: list[tuple[Path, float]], out: Path
) -> list[str]:
    """4 layers: voice 0dB, foley -8dB, music bed -22dB, ambient -26dB, then loudnorm to -14 LUFS."""
    cmd = ["ffmpeg", "-y", "-i", str(dialogue)]
    filters = [f"[0:a]apad=whole_dur={total}[a0]"]
    n = 1
    if bgm is not None:
        cmd += ["-stream_loop", "-1", "-i", str(bgm)]
        filters.append(f"[{n}:a]atrim=0:{total},volume=-22dB[a{n}]")
    else:
        cmd += ["-f", "lavfi", "-t", str(total), "-i", "anoisesrc=color=brown:amplitude=0.02:sample_rate=24000"]
        filters.append(f"[{n}:a]volume=-22dB[a{n}]")
    n += 1
    for path in ambient:
        cmd += ["-stream_loop", "-1", "-i", str(path)]
        filters.append(f"[{n}:a]atrim=0:{total},volume=-26dB[a{n}]")
        n += 1
    for path, at in foley:
        ms = round(at * 1000)
        cmd += ["-i", str(path)]
        filters.append(f"[{n}:a]adelay={ms}|{ms},volume=-8dB[a{n}]")
        n += 1
    labels = "".join(f"[a{i}]" for i in range(n))
    filters.append(
        f"{labels}amix=inputs={n}:duration=longest:normalize=0,atrim=0:{total},loudnorm=I=-14:TP=-1.5:LRA=11[out]"
    )
    return [*cmd, "-filter_complex", ";".join(filters), "-map", "[out]", "-ar", "48000", "-c:a", "pcm_s16le", str(out)]


# --------------------------------------------------------------------- encoder
def select_encoder(runner: Runner, prefer_gpu: bool, fast: bool) -> EncoderChoice:
    if prefer_gpu:
        try:
            runner.run(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=black:s=256x256:d=0.1",
                    "-c:v",
                    "h264_nvenc",
                    "-f",
                    "null",
                    "-",
                ]
            )
            return EncoderChoice(
                name="h264_nvenc", args=["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "21", "-b:v", "0"]
            )
        except CommandError:
            pass
    preset = ["-preset", "ultrafast", "-crf", "28"] if fast else ["-preset", "veryfast", "-crf", "20"]
    return EncoderChoice(name="libx264", args=["-c:v", "libx264", *preset])


# ------------------------------------------------------------------ gate/probe
def probe_duration(runner: Runner, path: Path) -> float:
    out = runner.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)]
    )
    try:
        return float(out.strip())
    except ValueError as exc:
        raise EditorError(f"cannot read duration of {path}: {out!r}") from exc


def enforce_gate(policy: DurationPolicy, seconds: float) -> None:
    try:
        policy.check(seconds)
    except DurationError as exc:
        raise DurationGateError(exc.code, exc.seconds, str(exc), exc.words_delta) from exc


# --------------------------------------------------------------------- aligners
class PassthroughAligner:
    def align(self, audio: Path, timeline: list[TimelineEntry]) -> list[TimelineEntry]:
        return timeline


class WhisperAligner:
    """faster-whisper (fp16) refines line timings; falls back to the TTS timeline if it cannot."""

    def __init__(
        self, loader: Callable[[str], Any] = importlib.import_module, model_size: str = "small", device: str = "cuda"
    ) -> None:
        self.loader, self.model_size, self.device = loader, model_size, device

    def align(self, audio: Path, timeline: list[TimelineEntry]) -> list[TimelineEntry]:
        try:
            module = self.loader("faster_whisper")
        except ImportError:
            return timeline
        compute = "float16" if self.device == "cuda" else "int8"
        model = module.WhisperModel(self.model_size, device=self.device, compute_type=compute)
        segments, _ = model.transcribe(str(audio), language="vi")
        segs = list(segments)
        if len(segs) != len(timeline):
            return timeline
        return [e.model_copy(update={"start": s.start, "end": s.end}) for e, s in zip(timeline, segs, strict=True)]
