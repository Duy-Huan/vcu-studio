# Changelog
## [Unreleased]
- Phase 0: scaffolding, AGENT.md, skills, CI.
- Container: Podman `vcu-studio` (Containerfile + `scripts/vcu-container.sh`) thay cho `devapp`; bắt buộc mọi lệnh dev chạy trong container.
- Hình ảnh: nhân vật 3D trên bối cảnh thật làng Hương Trà (ComfyUI + FLUX), keyframe nhân vật theo bối cảnh, mùa sưa (spring_bloom/summer/winter) cho prompt + grade hậu kỳ; xuất prompt Midjourney.
- Nhân vật fix cứng kiểu studio 3D: master được duyệt rồi khóa (`vcu assets lock`, sha256), bộ diễn viên AI 24 ảnh (góc toàn thân, biểu cảm, cận mặt, khẩu hình) + hero/keyframe sinh bằng FLUX Kontext từ master, tự ghép model sheet + manifest; MCP `lock_character_master`/`unlock_character_master`.
- Bối cảnh làng mở rộng 7 → 14: quán nhậu ven sông, karaoke xóm, bến sông Tam Kỳ, chợ sáng Hương Trà, cà phê võng, quán mì Quảng & cơm gà, sân đình làng.
- Lip-sync Tầng B: backend `joyvasa` (JoyVASA + LivePortrait chế độ thú, paste-back vào keyframe 1080x1920), venv riêng `/opt/joyvasa-venv` trong image, `vcu-container.sh models joyvasa`.
- WebGUI Dashboard `vcu web` (FastAPI + HTMX): `/`, `/studio`, `/episodes`, `/lore`, `/settings`, `/docs/*`, log job real-time qua WebSocket.
- Tài liệu: `docs/architecture.{md,html}` + `docs/user-guide.{md,html}` (sơ đồ Mermaid/SVG), `scripts/docs_html.py`, `vcu docs list|check`, test toàn vẹn tài liệu.
- Bối cảnh nhiều góc máy: `--only angles` sinh 8 góc/bối cảnh (flycam, cao, thấp, ngược, hai bên, trung cảnh, cận chi tiết) bằng Kontext từ ảnh gốc vào `assets/scenes/<id>/` + sheet + manifest; shot director chèn cutaway đầu hồi twist/post-credit (lip-sync tua `-ss` đúng chỗ) và đoạn kết đổi góc ≤ 4s với chuyển động máy riêng.
- Biển cổng làng ghi đúng "HƯƠNG TRÀ" (cấm chữ Hán, vẽ lại chữ bằng Pillow).
- Bộ tool nghệ thuật (định vị: châm biếm xã hội từ tin thời sự chính thống): MCP `analyze_news_for_satire`, `plan_episode_story`, `get_dialogue_guide`, `review_script_craft`, `plan_shot_actions` + `vcu craft analyze|plan|voices|review|actions`; nguồn RSS chỉ báo chính thống (thêm VietnamPlus, Nhân Dân, VTV); kịch bản có `sources`, `fact_basis`, `action`.
