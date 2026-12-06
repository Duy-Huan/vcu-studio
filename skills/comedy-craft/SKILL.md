---
name: comedy-craft
description: Nghệ thuật viết thoại hài kịch cho Gen Z (16-25 tuổi) kênh Anh em Vườn Cừa — câu cực ngắn 3-8 từ (tối đa ~12), không giải thích hết ý, không lịch sự rào đón, châm biếm trực diện kiểu Số Đỏ, hook 3 giây, đạo cụ/hành động thị giác cụ thể, leo thang và cú chốt bất ngờ; bù thời lượng >61s bằng pause_after_sec và beat không lời.
---

# Comedy Craft (Gen Z — Số Đỏ — 3–8 từ/câu)

Khán giả mục tiêu: **Gen Z (16–25 tuổi)** xem TikTok nhanh, lướt trong 3 giây nếu thoại dài dòng, lịch sự hoặc giảng đạo.

## 1. Luật bất di bất dịch về nhịp & độ dài câu
- **Mỗi câu thoại chỉ 3–8 từ** (tối đa ~12 từ cho câu cực cần thiết). Ngắt nhanh, không đều nhau, không viết câu giải thích dài 15–25 từ.
- **Không giải thích hết ý:** Cái gì hình ảnh đã thấy hoặc khán giả tự hiểu thì **CẮT**. Chỉ nói đúng mũi nhọn gây cười.
- **Cấm lịch sự / rào đón:** Cấm mở câu bằng *"Chào…, Xin phép…, Kính thưa…, Dạ…, Thưa…, Vâng…"*, cấm *"ạ"* cuối câu (trừ khi cố tình mỉa mai).
- **Cấm giảng đạo / tóm tắt bài học:** Cấm câu kết kiểu đạo lý (*"kê đúng người thì ngồi, kê bằng quan hệ thì dân dọn"*). Để sự lố bịch tự phơi bày!
- **Giữ thời lượng video > 61s (61–120s, mục tiêu 66–82s):**
  - Không bao giờ hạ `min_sec` và **không kéo dài câu thoại để câu giờ**.
  - Dùng **nhịp đối đáp ngắn (14–22 lượt)** kết hợp **`pause_after_sec` (0.4–1.0s)** và **2–3 `beat` hành động hài thị giác không lời (3.0–5.0s/beat)** để tổng thời lượng `words / 2.9 + pause_total` đạt **66–82 giây**.

## 2. 6 Nguyên tắc nghệ thuật gây cười (Số Đỏ × Gen Z)
1. **Hook trong 3 giây (đúng 1 câu ở `hook`):** Tình huống phi lý hoặc câu sốc bật ra ngay giây đầu (*"Cột mốc cắm giữa chuồng gà?!"*, *"Trà đá ba chục nghìn?!"*).
2. **Châm biếm trực diện kiểu *Số Đỏ*:** Nhân vật tự lộ sự lố bịch bằng hành động và lời nói nghiêm túc trong chuyện tào lao — không ẩn dụ vòng vo, không cần ai đứng ra giảng giải.
3. **Cụ thể hóa bằng vật & hành động thị giác (`action` + `beat`):** Mọi cảnh phải có đồ vật nhìn thấy được (băng-rôn rách, cọc bê tông, sổ đỏ rơi, điện thoại livestream, sổ nợ Bà Tám, xấp tiền lẻ). Viết `action` bằng tiếng Anh ngắn gọn, khớp thoại mới, **không nêu tên chính người nói** trong `action`.
4. **Leo thang (Escalation):** Mỗi lượt thoại đẩy tình huống lố hơn, tệ hơn một nấc; nhịp nhanh dần về cuối.
5. **Cú chốt đảo ngược / phơi bày (Twist & Post-credit):** Lật kèo gọn trong 1 câu ngắn, hợp gu Gen Z đời thường (*"Ủa alo?"*, *"Chốt đơn hay chốt sổ?"*, *"Deadline tới rồi!"*, *"Bóc phốt lẹ!"*, tự vả 180°).
6. **Bản sắc Quảng Nam & nhân vật:** Giữ ≥ 3 từ Quảng Nam tự nhiên (*răng, rứa, mô, tê, chừ, hỉ, nghen, chi, ni*), giữ tính cách & câu cửa miệng từng nhân vật, bám đúng `sources`/`fact_basis`, 0 chủ đề cấm, không tên người thật.

## 3. Ví dụ trước / sau (chuẩn 3–8 từ)
| Dài dòng / giảng đạo (BỎ) | Chuẩn Gen Z 3–8 từ (DÙNG) |
|---|---|
| *"Chào anh em! Hôm nay giá đất xóm mình tăng chóng mặt theo từng ly trà đá rồi đó!"* | *"Trà đá mười nghìn. Đất lên mười triệu!"* |
| *"Cái kiểu làm ăn không giấy tờ như vậy sớm muộn gì cũng làm bà con mất trắng thôi."* | *"Ủa alo? Sổ đỏ mô?"* |
| *"Thôi để tôi kiểm tra lại sổ nợ xem cậu còn thiếu quán trà đá bao nhiêu tiền nhé."* | *"Chốt đất hay chốt sổ nợ?"* |
| *"Kê đúng người thì ngồi, kê bằng quan hệ thì dân phải dọn hậu quả."* | *(CẮT — thay bằng `beat`: ghế đỏ gãy rắc, xấp hợp đồng bay tứ tung, Bà Tám giơ sổ nợ lên)* |

## 4. Checklist bắt buộc trước khi push `stories`
- [ ] `hook` đúng 1 dòng ngắn (3–8 từ), sốc/phi lý ngay.
- [ ] Đa số câu thoại 3–8 từ (tối đa ≤ 12 từ), không lịch sự rào đón, không giảng đạo.
- [ ] Mỗi dòng có `action` tiếng Anh cụ thể (không tự nhắc tên người nói); có 2–3 `beat` dạng object (`{"description": "...", "seconds": 3.5, "angle": "..."}`) để tạo trò hài thị giác & giữ thời lượng **66–82s**.
- [ ] Giữ nguyên cốt truyện, `characters` (chỉ ID hợp lệ trong `world_bible.json`, ≤ 4 người, ai cũng nói), `location_id`, `pays_off_setup_id`, `new_setup`, `sources`, `fact_basis`, ≥ 3 từ Quảng Nam, 0 từ cấm.
- [ ] Chạy `scripts/vcu-container.sh --podman-mnt exec vcu factory preflight --from <tập> --count <n>` đạt **0 errors**.

## Nhật ký
- 2026-12-06: Chuẩn hóa theo `docs/story-rewrite-brief.md` (Gen Z 16–25, câu 3–8 từ, Số Đỏ trực diện, bù thời lượng bằng `pause_after_sec` + `beat`, bắt buộc preflight 0 lỗi trước khi push từng lô nhỏ).
