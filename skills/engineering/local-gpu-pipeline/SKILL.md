---
name: local-gpu-pipeline
description: Kỹ năng local-gpu-pipeline của dự án VCU Studio (Anh em Vườn Cừa). Đọc trước khi làm việc liên quan.
---
# local-gpu-pipeline

## Quy tắc cốt lõi
- Video luôn 61–90s (xem `core/duration_policy.py`).
- Test trước, 100% coverage, thực thi trong devapp.

## Evolution Log & Pitfalls
- (khởi tạo Phase 0)
- Stage order is fixed: tts -> lipsync -> whisper -> encode; every stage runs inside `VramGuard.stage()` which always releases VRAM on exit (RTX 3060 12GB).
- Dry-run = ToneTtsBackend (tone length = words/2.9) + static zoom + libx264 ultrafast @12fps; still 1080x1920 and still gated to >61s.
- 61s guarantee: `plan_shots` extends the hold/end-card tail to >= min+0.5s; final `ffprobe` gate (`DurationGateError`) deletes the file if it is still short.
- Look: preset `vuon_cua_warm_film` (eq+vignette+noise+unsharp) applied in the final pass only; audio = voice 0dB / foley -8 / music -22 / ambient -26, then loudnorm -14 LUFS.
- zoompan on a single input frame (`-i img`, `d=frames`) is cheap; never use `-loop 1` + zoompan (re-decodes every frame).
- UNVERIFIED on real hardware: F5-TTS CLI flags, LivePortrait/EchoMimic invocations, NVENC encode. Confirm on `devapp` with `vcu stage tts|lipsync`.
- Voice: text -> `normalize_for_tts` (numbers/money/units/loan-words/emoji) -> emotion sample (`assets/voices/<id>/<emotion>.wav` -> normal.wav -> edge-tts) -> trim silence -> `build_vocal_filter_chain` (mastering + megaphone/phone_call) per line. Subtitles keep the original text; the validator counts *spoken* words.
- The `illustrated` backend is an offline stand-in only; real look = Flux/SDXL through ComfyUI on devapp.
