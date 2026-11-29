# Roadmap VCU Studio

## Đang làm (2026-11-28)
1. Sinh xong toàn bộ asset (bộ diễn viên AI 10 nhân vật, 14 bối cảnh, keyframe, 8 góc máy/bối cảnh) → commit một lần.
2. Tầng image-to-video (mục dưới) — mọi shot chuyển động thật.
3. Render tập 1 (`tests/fixtures/sample_ep01.json`) bằng I2V + edge_tts + JoyVASA, kiểm tra cổng ≥ 61s.
4. Merge PR #2, phát hành v1.0.0.

## Định vị kênh (người dùng chốt 2026-11-28)
Target chính của VCU Studio: **chuyện thời sự châm biếm xã hội sâu sắc**, dựa trên thông tin thời sự **chính thống**
Việt Nam, kể qua xóm Vườn Cừa. Châm biếm *hiện tượng / thói xấu xã hội* (sĩ diện, chạy theo trend, lừa đảo online,
thủ tục rườm rà, sốt đất…), không bôi nhọ cá nhân cụ thể, không xuyên tạc sự kiện, tuân thủ pháp luật Việt Nam
(Luật An ninh mạng 2018, Nghị định 147/2024 về nội dung trên mạng) và tiêu chuẩn cộng đồng TikTok.

## Đóng gói kỹ năng nghệ thuật thành tool — ĐÃ LÀM (MCP + CLI `vcu craft`; WebGUI: còn lại)
Hiện tri thức đạo diễn nằm trong văn bản `skills/director/vcu-director/SKILL.md`. Chuyển thành tool có dữ liệu có
cấu trúc + kiểm tra máy, để agent nào (Claude/Antigravity/Codex) gọi cũng ra cùng chất lượng:

| Tool | Việc làm | Kiểm tra máy |
|---|---|---|
| `fetch_vn_trending_news` (nâng cấp) | Chỉ lấy từ whitelist nguồn chính thống (VnExpress, Tuổi Trẻ, Thanh Niên, VTV, Báo Chính phủ, TTXVN/Vietnam+, Nhân Dân, Quảng Nam Online…), giữ URL + thời điểm | Nguồn ngoài whitelist bị loại |
| `analyze_news_for_satire` | Bóc sự kiện → hiện tượng xã hội + "nghịch lý" để châm biếm, mức nhạy cảm | Chặn chủ đề cấm (chính trị cấp cao, tôn giáo, dân tộc, quân sự, thảm họa có người chết, cá nhân cụ thể) |
| `plan_episode_story` (đạo diễn) | Logline, chọn nhân vật/bối cảnh, góc nhìn xóm làng, nhịp 4 hồi, open_setup cần trả, easter egg | Khớp lore (`universe_state`), crossover 12/24/36 |
| `write_dialogue_guide` (biên kịch) | Giọng từng nhân vật (từ ngữ Quảng Nam), câu cửa miệng, kiểu gag, ngân sách từ mỗi hồi | Tổng 185–250 từ, hook ≤ 10s |
| `review_script_craft` | Chấm: độ sâu châm biếm, bám sự thật nguồn, twist, payoff, nhịp, độ "Quảng" | Điểm < ngưỡng → trả lỗi kèm gợi ý sửa |
| `plan_shots_and_actions` (đạo diễn hình ảnh) | Gán `action` I2V, góc máy, cảm xúc cho từng câu | Chỉ dùng asset đã khóa / góc máy có sẵn |

- Mỗi kịch bản lưu `sources` (URL báo gốc) + `fact_basis`; caption TikTok ghi nguồn. Không bịa số liệu.
- Dữ liệu "nghề" (hiện tượng, thủ pháp, giọng, từ Quảng, chủ đề cấm, cử chỉ) ở `engines/satire_craft.py`, có test.
- Strict TDD, coverage 100%; skill `vcu-director` rút gọn thành hướng dẫn gọi tool.

## Tầng image-to-video (người dùng duyệt đưa vào target 2026-11-28)
Hiện tại chỉ đầu/mặt chuyển động (JoyVASA + LivePortrait) và cảnh không thoại là Ken Burns trên ảnh tĩnh.
Thêm tầng I2V để MỌI shot có chuyển động thật (toàn thân, hành động, môi trường).

- Mô hình ứng viên chạy được trên RTX 3060 12GB (bản lượng tử hóa): Wan 2.1/2.2 I2V (GGUF), LTX-Video. Ưu tiên giấy phép mở,
  chạy qua ComfyUI trong container `vcu-studio` (`scripts/vcu-container.sh models <tên>`).
- Đầu vào: keyframe đã sinh từ master khóa (hoặc góc máy bối cảnh) + prompt hành động; đầu ra clip 3–5s 1080x1920.
- Kịch bản: thêm trường tùy chọn `action` cho câu/shot (vd. "Cậu Vàng chạy ra cổng"); không có thì tự suy ra từ cảm xúc + lời thoại (cử chỉ khi nói).
- Engine mới qua Protocol + DI (fake cho test/CPU CI), stage `i2v` riêng trong `VramGuard` (ComfyUI/JoyVASA không chạy cùng lúc).
- **Mọi shot đều phải chuyển động thật** (người dùng yêu cầu 2026-11-28; chỉ làm 1–2 video/tuần, chấp nhận render lâu):
  cảnh không thoại = I2V (nhân vật/cây/nước/khói chuyển động, máy quay di chuyển); cảnh thoại = I2V toàn thân rồi
  JoyVASA khớp miệng trên clip. Không còn shot ảnh tĩnh + zoom trong video chính thức.
- Lỗi I2V → thử lại với seed khác (tối đa 3 lần); vẫn lỗi → dừng render với mã lỗi rõ ràng (`I2V_FAILED`), không lén
  thay bằng ảnh tĩnh. Chỉ `--dry-run` (CPU/CI) mới dùng Ken Burns.
- **Bố cục chung khung hình** (người dùng yêu cầu 2026-11-28): mọi nhân vật trong tập luôn cùng xuất hiện trong khung
  hình, không còn cận cảnh một mình từng người.
  - Keyframe nhóm `assets/keyframes/<loc>/group_<cast>.png`: ghép master đã khóa của cả dàn diễn viên thành một ảnh
    tham chiếu, rồi FLUX Kontext đặt cả nhóm vào bối cảnh (và vào 2–3 góc máy). Bố trí theo chiều sâu, trước/sau, để
    vừa khung dọc 9:16.
  - Shot director: kiểu sitcom "ngồi nói chuyện đời" — cả nhóm luôn trọn khung, máy gần như đứng yên (không zoom
    vào người nói; chỉ trôi rất nhẹ ≤ 1.05x). Người nói được nhận ra nhờ khẩu hình + cử chỉ, người nghe vẫn phản ứng
    (gật, cười, liếc). Đổi góc máy = khung nhóm ở góc khác. Ảnh bối cảnh trống chỉ dùng làm nền sinh keyframe.
  - I2V chạy trên khung nhóm; JoyVASA khớp miệng: cắt vùng mặt người nói, animate, dán lại vào clip (feather mask).
  - Kiểm tra máy: shot nào có nhân vật mà thiếu ai trong `script.characters` → lỗi `CAST_NOT_IN_FRAME`.
- Thứ tự ưu tiên: làm tầng I2V ngay sau khi sinh xong asset; render tập 1 chính thức bằng I2V rồi mới phát hành v1.0.0.
- Strict TDD, coverage 100%, cập nhật `docs/architecture.md` + skill `local-gpu-pipeline`.

## Yêu cầu bổ sung (người dùng, 2026-11-29)
- **Giọng:** nam và nữ phải khác nhau. Nữ (Bà Tám, Bé Na, Chị Dậu) dùng `vi-VN-HoaiMyNeural`, nam dùng
  `vi-VN-NamMinhNeural` (có test chốt). edge_tts chỉ có 2 giọng Việt nên mỗi nhân vật nam có bộ cố định cao độ + tốc độ + âm sắc (`VoiceProfile.timbre`, có test);
  muốn mỗi người một chất giọng riêng phải chuyển sang F5-TTS với giọng mẫu.
- **Khẩu hình:** chỉ người đang nói mấp máy miệng, khớp tiếng; người nghe ngậm miệng, mỗi người một biểu cảm.
  Đã có trong prompt + mặt nạ người nói; **còn phải nghiệm thu trên video thật**.
- **Cốt truyện chính:** 10 tập đầu dựng nền câu chuyện của làng — **đã duyệt**, xem `docs/story/season1-main-arc.md`.
- **Chốt giọng (2026-11-29):** giữ edge_tts cho mùa 1, chỉ cần nghe phân biệt được nhân vật; ưu tiên chất lượng nội dung.
  Không dùng Bud500 (giọng người thật, CC BY-NC-SA, chỉ cho nghiên cứu). F5-TTS chỉ làm khi có giọng thu được đồng ý.
- **Flow video đã chốt (2026-11-29):** sitcom một cảnh, máy đứng yên, ít chuyển cảnh, dồn vào thoại: dựng 1 khung cả
  nhóm từ asset → InfiniteTalk theo từng lượt thoại → ghép, phụ đề, âm thanh. Không thêm cutaway/đổi góc trong tầng video.
- **Góc máy + cảnh hành động (2026-11-29):** mỗi bối cảnh 5 góc máy (`low_angle, reverse, side_left, side_right,
  medium`) lưu ở `assets/scenes/<id>/`. Kịch bản thêm `beat` sau một câu thoại (`description` tiếng Anh, 2–6s, `angle`
  tùy chọn) = cảnh hành động không lời. Mỗi góc máy dùng trong tập cần dựng thêm một khung nhóm (thêm thời gian render).
  Điều chỉnh flow "một cảnh đứng yên": thoại giữ máy chính, hành động được phép đổi góc.
- **Chốt phương án A (2026-11-29):** góc máy bằng Qwen-Image-Edit 2511 + LoRA đổi góc là flow chính thức. Danh sách mô
  hình end-to-end ở `docs/architecture.md`; tải bằng `models flow` (đã gộp vào `build`).
- **Chuyển sang `podman-mnt`** (sau khi sinh xong ảnh): chép volume mô hình → build lại → kiểm tra → mới xóa bản cũ.
- **Cài đặt (2026-11-29):** MCP chỉ chạy trong image qua stdio; `vcu-container.sh --podman|--podman-mnt` chọn kho lưu.
  Đã bỏ SSE, MCP bundle và bản chạy trực tiếp trên host.
- **Studio tách biệt (chốt 2026-11-29):** `vcu-studio` = sản xuất (claude/agy/codex trong container, user thường, thư mục
  video do người dùng truyền khi `studio build`); `vcu-studio-dev` = phát triển. Bỏ `install-mcp`.
- **Góc máy Qwen (nghiệm thu quán trà đá):** góc thật, liên kết tốt. Lưu ý pose `back view` cho ảnh gần như lật gương.
