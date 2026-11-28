# Changelog
## [Unreleased]
- Phase 0: scaffolding, AGENT.md, skills, CI.
- Container: Podman `vcu-studio` (Containerfile + `scripts/vcu-container.sh`) thay cho `devapp`; bắt buộc mọi lệnh dev chạy trong container.
- Hình ảnh: nhân vật 3D trên bối cảnh thật làng Hương Trà (ComfyUI + FLUX), keyframe nhân vật theo bối cảnh, mùa sưa (spring_bloom/summer/winter) cho prompt + grade hậu kỳ; xuất prompt Midjourney.
- Nhân vật fix cứng kiểu studio 3D: master được duyệt rồi khóa (`vcu assets lock`, sha256), bộ diễn viên AI 24 ảnh (góc toàn thân, biểu cảm, cận mặt, khẩu hình) + hero/keyframe sinh bằng FLUX Kontext từ master, tự ghép model sheet + manifest; MCP `lock_character_master`/`unlock_character_master`.
- Bối cảnh làng mở rộng 7 → 14: quán nhậu ven sông, karaoke xóm, bến sông Tam Kỳ, chợ sáng Hương Trà, cà phê võng, quán mì Quảng & cơm gà, sân đình làng.
