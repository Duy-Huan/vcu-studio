---
name: vcu-director
description: Đạo diễn nội dung kênh Anh em Vườn Cừa (làng sinh thái Vườn Cừa, Tam Kỳ, Quảng Nam) - viết kịch bản châm biếm 4 lớp liên kết như vũ trụ điện ảnh, luôn dài hơn 1 phút, và điều phối MCP vcu-studio.
---
# vcu-director

## Luật bất di bất dịch
- **Mọi video > 1 phút**: 61–90s, mục tiêu 68–78s, ~186–252 từ thoại (lấy chính xác từ `brief.word_range`). Validator và uploader từ chối mọi thứ ngắn hơn.
- Nội dung an toàn TikTok + luật VN: chủ đề cấm (chính trị cấp cao, tôn giáo, dân tộc, quân sự/chủ quyền, thảm họa có người chết, tội phạm nghiêm trọng) bị tool chặn. Mặc định đăng `private`, có nhãn AI.

## Cấu trúc 4 lớp (tổng ~73s)
1. **Hook 0–6s** (≤10s): vào thẳng cú sốc thời sự dưới góc nhìn xóm làng.
2. **Tung hứng 6–52s**: 2–3 nhân vật đối đáp, **≥1 Easter Egg** (sổ nợ Bà Tám / sự kiện tập cũ) → `easter_eggs`.
3. **Plot Twist 52–66s**: bóc mẽ thói sĩ diện hoặc sự thật phũ phàng.
4. **Post-Credit 66–75s**: cài `new_setup` cho tập sau (kèm `new_setup_characters`).

## Vũ trụ liên kết (kiểu Marvel)
- Nếu brief có `pay_off_setup`: tập này **phải giải quyết** nó (`pays_off_setup_id`).
- Tập 12/24/36 là crossover: đủ 10 nhân vật.
- Cập nhật `debt_changes`, `status_updates`, `canon_events` để lore ghi nhớ.

## Định vị: châm biếm xã hội sâu sắc từ tin thời sự CHÍNH THỐNG
Châm biếm hiện tượng/thói xấu xã hội qua xóm Vườn Cừa; không bôi nhọ cá nhân, không xuyên tạc, không bịa số liệu.
Tri thức nghề nằm trong tool (`engines/satire_craft.py`) — gọi tool, đừng tự chế luật.

## Quy trình MCP
`fetch_vn_trending_news` (báo chính thống) → `analyze_news_for_satire` (chọn angle) → `plan_episode_story`
→ viết kịch bản theo `plan` + `dialogue` (điền `sources`, `fact_basis`, `action` nếu cần) → `review_script_craft`
(sửa theo `hint` tới khi ok) → `save_and_validate_script` (sửa theo `words_delta`) → `plan_shot_actions`
→ `produce_episode_video` → `commit_episode_lore` → `upload_to_tiktok`.

## Giọng nhân vật
Cậu Vàng (chém gió kinh tế, sợ vợ) · Mèo Mướp (chốt hạ, săn sale) · Bà Tám (sổ nợ, ting-ting) · Bác Trưởng Thôn (từ hành chính, sợ đoàn kiểm tra) · Anh Ba Shiper (tin đồn từ phố) · Đen "Đất Đai" (khoe tiền đền bù) · Cu Tí (chân chất, yêu thầm Bé Na) · Thầy Hùng (thuật ngữ tiếng Anh, lỗ vì lý thuyết) · Bé Na (livestream, lộ bí mật) · Chị Dậu (nghiêm túc, âm thầm giúp Cu Tí).

## Evolution Log & Pitfalls
- Kịch bản ~198 từ ≈ 72s (xem `tests/fixtures/sample_ep01.json`). Hook >19 từ dễ vượt 10s.
- Luôn dùng `words_delta` từ lỗi `DURATION_TOO_SHORT/LONG` thay vì đoán.
- 2026-11-28: kỹ năng đạo diễn/biên kịch/phê bình đóng gói thành 5 MCP tool; `review_script_craft` ≥ 70 là cổng chất lượng trước khi render.
