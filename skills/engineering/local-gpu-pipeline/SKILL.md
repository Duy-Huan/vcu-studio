---
name: local-gpu-pipeline
description: Kỹ năng local-gpu-pipeline của dự án VCU Studio (Anh em Vườn Cừa). Đọc trước khi làm việc liên quan.
---
# local-gpu-pipeline

## Quy tắc cốt lõi
- Video luôn 61–90s (xem `core/duration_policy.py`).
- Test trước, 100% coverage, thực thi trong container `vcu-studio` (`scripts/vcu-container.sh`).

## Evolution Log & Pitfalls
- 2026-12-01 Luật âm thanh (người dùng): không tiếng môi trường lặp (tiếng chim tập 2 gây nhức đầu), không lớp ồn nền. Chỉ lồng tiếng khi có hành động cần thiết, lấy từ `action`/`beat`, không lấy từ lời thoại.
- 2026-12-01 Render song song theo tập: pipeline Colab phải dùng `NullProbe`, x264 và Whisper CPU, nếu không sẽ tranh card với tập đang render ở máy. Dựng tiếp tập dở phải giữ audio cũ (`farm_setup.render_episode`).
- 2026-12-01 Góc máy Qwen: chế độ 32 bước (`accurate=True`) tốn ~10 phút/góc, ảnh trôi khỏi master (nhà kiểu Âu, góc bên mất cầu, mờ). Lightning 4 bước ~52 giây và giữ bố cục tốt hơn → mặc định. Đo trên một góc trước khi chạy cả đợt.
- 2026-12-01 Đừng chỉ kiểm khung cuối và đừng retry âm thầm. Chạy `vcu qc --out-dir <tập>` trong lúc render (CPU, vài giây); cờ "hard jump" quanh 28–30 thường là cử động mạnh, mở dải khung để xem. Đo màu không bắt được lỗi sai nhân vật.
- 2026-12-01 InfiniteTalk, cảnh chỉ có một nhân vật: chạy `two_speakers` với mask "người còn lại" đen hoàn toàn cho ra clip đen (đã gặp: 2 lần liền, mỗi lần ~21 phút). Cảnh một người phải dùng `single_speaker`, không gửi mask. Trước khi render dài với kiểu workflow mới, chạy thử 17 khung trên GPU. Khi dựng tiếp bản dở, dùng `vcu stage lipsync` + `vcu stage edit` (giữ audio cũ nên dùng lại được clip đã xong; `vcu render` chạy TTS lại).
- (khởi tạo Phase 0)
- Stage order is fixed: tts -> lipsync -> whisper -> encode; every stage runs inside `VramGuard.stage()` which always releases VRAM on exit (RTX 3060 12GB).
- Dry-run = ToneTtsBackend (tone length = words/2.9) + static zoom + libx264 ultrafast @12fps; still 1080x1920 and still gated to >61s.
- 61s guarantee: `plan_shots` extends the hold/end-card tail to >= min+0.5s; final `ffprobe` gate (`DurationGateError`) deletes the file if it is still short.
- Look: preset `vuon_cua_warm_film` (eq+vignette+noise+unsharp) applied in the final pass only; audio: see the 2026-12-01 sound rule below (no ambient loops), then loudnorm -14 LUFS.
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
- Lip-sync Tầng B (người dùng chọn 2026-11-28, bỏ Tầng A ghép viseme): `JoyVasaLipsync` gọi `/opt/joyvasa-venv/bin/python /opt/third_party/JoyVASA/inference.py -r <keyframe> -a <line.wav> -o <dir> --animation_mode animal --cfg_scale 2.0 --flag_do_crop --flag_stitching --flag_pasteback`. Mặc định CLI của JoyVASA KHÔNG crop/paste-back (ra 256x256) ⇒ phải bật cả 3 cờ. Output `<ref>_<audio>.mp4` + `_temp.mp4` ⇒ lấy file mp4 không có `_temp`. `CommandError` ⇒ trả None (shot tĩnh), không làm gãy render. Ảnh nguồn: keyframe đúng bối cảnh → hero → master.
- Pitfall build: requirements JoyVASA có `--find-links torch_stable.html` ⇒ pip chọn `torch 2.2.2+cpu` (thiếu `c10/cuda/impl/cuda_cmake_macros.h`, op X-Pose không build). Cài torch 2.2.2 từ index cu121 trước và bỏ dòng `--find-links`. Image base là cudnn-runtime ⇒ cần `cuda-nvcc-12-4` + các gói `*-dev-12-4`; không có GPU lúc build ⇒ `FORCE_CUDA=1 TORCH_CUDA_ARCH_LIST=8.6` và sed bỏ điều kiện `torch.cuda.is_available()` trong setup.py.
- Giọng: người dùng chọn `edge_tts` (không clone F5; giọng Quảng chỉ qua từ ngữ kịch bản).
- Pitfall chữ trên ảnh (người dùng báo 2026-11-28): prompt "red banner lettering" ⇒ FLUX vẽ chữ Hán trên cổng làng. Mọi prompt cảnh/keyframe kèm `VIETNAMESE_SIGNS`; negative thêm "chinese characters" (nhưng FLUX-dev cfg 1 gần như bỏ qua negative ⇒ dặn trong prompt dương). FLUX không viết đúng dấu tiếng Việt ("HƯƠNG TRÀ" → "HỘNG TRẦ") ⇒ `SCENE_SIGNS` + `engines/sign_painter.paint_sign` vẽ lại chữ đúng bằng Pillow (DejaVu Sans Bold) lên biển đỏ của FLUX. Dò biển: dải ngang đỏ+vàng ≥25% chiều rộng, không chạm mép, phải có chữ vàng bão hòa (mặt đường xám nhạt từng bị nhận nhầm khi ngưỡng vàng cho b ≤ 140).
- Pitfall hàng đợi ComfyUI: client từng chỉ chờ 180s/ảnh (Kontext ~100–173s) ⇒ chạy thêm 1 lệnh `vcu assets generate` song song là chuỗi kia timeout và bỏ cả lượt nhân vật. Giờ chờ tối đa 30 phút; vẫn KHÔNG chạy 2 lệnh sinh ảnh song song — xếp nối tiếp sau chuỗi đang chạy.
- Góc máy bối cảnh (người dùng yêu cầu 2026-11-28): `--only angles` sinh 8 góc/bối cảnh bằng Kontext với `reference` = ảnh bối cảnh gốc (không phải master nhân vật) ⇒ trong `generate_assets` kind `angle` chỉ cần file gốc tồn tại, không tra `character_locks`. Biển "HƯƠNG TRÀ" chỉ vẽ lại ở góc nhìn thẳng biển (`SIGN_ANGLES` = low_angle, medium): ở flycam mái ngói đỏ dễ bị nhận nhầm là biển. 14 × 8 = 112 ảnh ≈ 4–5 giờ ⇒ xếp sau chuỗi đang chạy.
- 2026-11-29: Phantom 20 bước + CFG 5.0/3.5 mất nhân vật (một con thành người). Giữ 30 bước, 7.5/5.0; mỗi lần chỉ đổi
  MỘT thông số; chỉnh màu/khung bằng ffmpeg trên bản đã đúng, đặt vào `assets/stages/` làm khung đã duyệt.
- 2026-11-29: ảnh ra toàn nhiễu = file UNet sai định dạng. Bản fp8 trong repo lightx2v dùng layout `weight_scale` riêng,
  ComfyUI bỏ qua (log `unet unexpected: ...weight_scale`). Dùng bản Comfy-Org. Luôn xem ảnh đầu tiên trước khi chạy hàng loạt.
