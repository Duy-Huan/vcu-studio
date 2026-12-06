# Yêu cầu viết lại thoại (cho Gemini / Antigravity)

Khán giả: **Gen Z (16–25 tuổi)**. Phản hồi: hầu hết tập lạc nội dung, không hài hước.

Giữ nguyên: sự kiện cốt truyện, setup mở/đóng, nhân vật, độ dài 61–120 s, giọng Quảng.
Sửa:
1. **Châm biếm trực diện kiểu Số Đỏ**: nhân vật tự lộ sự lố bịch bằng hành động và lời nói, không ẩn dụ vòng vo, không giảng đạo (cấm câu kết kiểu "kê đúng người thì ngồi, kê bằng quan hệ thì dân dọn").
2. **Hook trong 3 giây**: tình huống phi lý hoặc câu gây sốc ngay câu đầu.
3. **Cụ thể**: có vật, tiền, giấy tờ, hành động nhìn thấy được (băng-rôn, livestream, sổ đỏ rơi); mỗi cảnh một trò hài thị giác.
4. **Leo thang**: mỗi lượt thoại làm tình huống tệ hơn; nhịp nhanh, câu ngắn, ít nói lý.
5. **Cú chốt**: câu cuối đảo ngược hoặc phơi bày; Gen Z thích meme/đời thường (deadline, bóc phốt, "ủa alo").
6. Bám tin thật trong `sources`/`fact_basis`; châm biếm hiện tượng, không bôi nhọ cá nhân.

7. **Câu ngắn, không nói hết ý**: mỗi câu 3-8 từ (tối đa ~12), không giải thích điều khán giả tự hiểu, bỏ câu lịch sự/rào đón. Nhịp qua lại nhanh, không để mỗi người nói một câu dài đều nhau (hiện ~14 từ/câu: quá dài, quá tường minh).
8. **Giữ luật >61 s**: số từ có thể thấp hơn 185; bù thời lượng bằng `pause_after_sec` và `beat` hành động không lời. Không hạ `min_sec`. Chạy preflight để biết tập có đạt thời lượng không.
9. **Áp dụng từ tập 30 trở đi**, tập nào chưa dựng storyboard sẽ nhận thoại mới (tập đã vẽ giữ thoại cũ).

Sau khi viết: chạy `vcu factory preflight --from <tập> --count <n>` và sửa hết lỗi trước khi đẩy lên `stories`.
