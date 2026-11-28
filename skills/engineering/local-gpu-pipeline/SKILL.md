---
name: local-gpu-pipeline
description: Kỹ năng local-gpu-pipeline của dự án VCU Studio (Anh em Vườn Cừa). Đọc trước khi làm việc liên quan.
---
# local-gpu-pipeline

## Quy tắc cốt lõi
- Video luôn 61–90s (xem `core/duration_policy.py`).
- Test trước, 100% coverage, thực thi trong container `vcu-studio` (`scripts/vcu-container.sh`).

## Evolution Log & Pitfalls
- (khởi tạo Phase 0)
- Stage order is fixed: tts -> lipsync -> whisper -> encode; every stage runs inside `VramGuard.stage()` which always releases VRAM on exit (RTX 3060 12GB).
- Dry-run = ToneTtsBackend (tone length = words/2.9) + static zoom + libx264 ultrafast @12fps; still 1080x1920 and still gated to >61s.
- 61s guarantee: `plan_shots` extends the hold/end-card tail to >= min+0.5s; final `ffprobe` gate (`DurationGateError`) deletes the file if it is still short.
- Look: preset `vuon_cua_warm_film` (eq+vignette+noise+unsharp) applied in the final pass only; audio = voice 0dB / foley -8 / music -22 / ambient -26, then loudnorm -14 LUFS.
- zoompan on a single input frame (`-i img`, `d=frames`) is cheap; never use `-loop 1` + zoompan (re-decodes every frame).
- UNVERIFIED on real hardware: F5-TTS CLI flags, LivePortrait/EchoMimic invocations, NVENC encode. Confirm in the `vcu-studio` container with `scripts/vcu-container.sh exec vcu stage tts|lipsync`.
- Voice: text -> `normalize_for_tts` (numbers/money/units/loan-words/emoji) -> emotion sample (`assets/voices/<id>/<emotion>.wav` -> normal.wav -> edge-tts) -> trim silence -> `build_vocal_filter_chain` (mastering + megaphone/phone_call) per line. Subtitles keep the original text; the validator counts *spoken* words.
- The `illustrated` backend is an offline stand-in only; real look = Flux/SDXL through ComfyUI in the `vcu-studio` container.
- Visual style (từ `assets/references/style/`): nhân vật = thú nhân hoá 3D kiểu phim hoạt hình (`CHARACTER_STYLE`), bối cảnh = ảnh thật (`SCENE_STYLE` + `SCENE_NEGATIVE`). Negative của nhân vật KHÔNG được chứa "3d render/cartoon/CGI" (sẽ triệt tiêu style). `character_subject()` cắt đuôi "photorealistic ... 9:16" của `seed_prompt` trong bible.
- ComfyUI mặc định FLUX.1 fp8 all-in-one checkpoint (`CheckpointLoaderSimple` + `FluxGuidance` 3.5, cfg 1, euler/simple, 20 bước; `schnell` 4 bước) — vừa 12 GB VRAM. Model nằm trong volume `vcu-studio-cache` (`scripts/vcu-container.sh models dev|schnell`), ComfyUI bật bằng `scripts/vcu-container.sh comfyui`.
- Midjourney không có API: `data/asset_prompts.json` kèm trường `midjourney` (`--ar 9:16 --style raw --v 7 --no ... --seed`) để dán tay; ảnh tải về đặt đúng `out_path`.
- Keyframe = nhân vật đặt vào đúng bối cảnh của tập (`assets/keyframes/<location>/<char>.png`, `--only keyframes --location X --id Y`). `plan_shots` ưu tiên keyframe → hero → crop cảnh. Prompt keyframe dùng `CHARACTER_APPEARANCE` (ngoại hình KHÔNG kèm bối cảnh) + `SCENE_PROMPTS[loc]` + `HUONG_TRA_LOOK` + `SEASON_LOOK`; seed = seed hero của nhân vật để giữ nét mặt.
- Mùa (`config.season`: auto|spring_bloom|summer|winter; auto theo tháng: 3–4 sưa nở vàng, 5–10 hè xanh, 11–2 đông trụi lá) quyết định cả prompt cảnh/keyframe lẫn grade hậu kỳ `huong_tra_<season>` (`video_editor.grade_for_season`). Đổi mùa ⇒ sinh lại cảnh + keyframe với `--overwrite`.
- Pitfall: `podman run --device nvidia.com/gpu=all` báo "unresolvable CDI devices" ⇒ host chưa có CDI spec; `vcu-container.sh up` lùi về CPU — Flux trên CPU không khả thi.
- Nhân vật fix cứng (yêu cầu người dùng 2026-11-28): FLUX txt2img vẽ lại nhân vật mỗi lần ⇒ sheet/biểu cảm sinh từ chữ ra "con khác". Giờ: 1 master/nhân vật → người dùng duyệt → `vcu assets lock` → mọi ảnh khác (5 góc, 9 biểu cảm, hero, keyframe) là FLUX Kontext edit từ master (`kontext_workflow`: UNETLoader + DualCLIPLoader + VAELoader, LoadImage → FluxKontextImageScale → VAEEncode → ReferenceLatent, FluxGuidance 2.5, ConditioningZeroOut làm negative). Ảnh master được upload qua `POST /upload/image` trước mỗi request.
- Pitfall: `pkill -f "vcu assets"` trong `podman exec sh -c '...'` tự giết chính shell (pattern khớp dòng lệnh) ⇒ dùng `pgrep -f "[v]cu assets"`.
- Bối cảnh mở rộng 7 → 14 (yêu cầu người dùng 2026-11-28): quán nhậu ven sông, karaoke xóm, bến sông Tam Kỳ, chợ sáng, cà phê võng, mì Quảng & cơm gà, sân đình. Thêm địa điểm = thẻ `div.card` trong `#locations` của `proposal-vu-tru-xom-lang.html` + id trong khối JSON `locations` + `SCENE_PROMPTS` (test ép khớp 1-1) + `illustrator.SCENES` + `AMBIENT_BY_LOCATION`.
- Pitfall: `vcu init --from-html ... --force` dựng lại `world_bible.json` từ HTML ⇒ MẤT voice casting (pitch/rate/ref_wav) đã chỉnh tay. Khi chỉ thêm địa điểm: chạy init vào bản tạm rồi ghép riêng mảng `locations` vào bible đã commit; state/seed chỉ đổi danh sách `locations` khi `episode_count == 0`.
