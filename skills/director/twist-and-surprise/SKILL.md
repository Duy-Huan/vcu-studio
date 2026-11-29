---
name: twist-and-surprise
description: Công thức dựng Plot Twist & tình huống bất ngờ cho video ngắn 60-80s — gieo mồi đầu tập, đánh lạc hướng và lật kèo bằng hành động/đạo cụ kết hợp chuyển góc máy điện ảnh (v1.2.0).
---
# twist-and-surprise

## 1. Cấu trúc Setup → Misdirection → Payoff trong 70 giây
Một cú twist hay trong video ngắn không bao giờ "rơi từ trên trời":
- **Gieo mồi (0–25s):** cài sẵn một chi tiết nhỏ tưởng vô hại (chiếc ghế kêu rắc, cục nam châm trong túi áo, tờ hóa đơn kẹp trong sổ, mã vận đơn trên thùng hàng, dây điện loa kẹo kéo).
- **Đánh lạc hướng (25–50s):** đẩy nhân vật lên đỉnh cao tự tin/ra oai (*"vững như núi"*, *"vàng thật 100%"*, *"giọng chuẩn phòng trà"*, *"hàng châu Âu"*).
- **Lật kèo bằng hành động (`beat`, 50–62s):** **cho xem, đừng kể** — để đạo cụ hoặc hành động bóc trần sự thật trước, rồi mới tới câu chốt hạ.

## 2. Năm công thức tình huống bất ngờ hiệu quả nhất
1. **Đạo cụ phản chủ:** ghế nhựa gãy rụp, nam châm hút dính dây chuyền vàng nhái, hũ kem châu Âu rơi ra cục mút xốp, tờ khăn giấy bản đồ bay xuống vũng bùn.
2. **Cắt nguồn ảo giác:** rút phích điện loa karaoke lộ giọng vịt đực + màn hình "12 điểm"; phủ khăn lên điện thoại đang live; AI giả mặt bị lỗi 6 ngón tay.
3. **Đảo chiều địa vị & sổ nợ:** kẻ vừa đòi bao cả bàn lại phải xin ghi nợ 5k; kẻ xúi tăng giá trà đá lên 25k lại bị thu đúng 25k ngay ly mình vừa uống.
4. **Hóa đơn / bằng chứng chí mạng:** đặt kẹp tóc 3k nhưng phí ship 45k; quét QR bó rau "phố biển" ra trang bán phân bón; mã vận đơn review bẩn trùng địa chỉ kho AI.
5. **Post-Credit cài bẫy tập sau:** nhân vật vừa thoát nạn lại tự chui đầu vào kèo mới, hoặc biến cố mới ập tới ngay khung hình cuối (tiếng máy ủi, loa phường, đơn hàng lạ).

## 3. Kết hợp góc máy & chuyển động (`v1.2.0`)
- Đổi `angle` trực tiếp trên câu thoại cao trào (`DialogueLine.angle`) và cảnh `beat` (`beat.angle`):
  - `low_angle`: lúc nhân vật lên mặt ra oai hoặc lúc sụp đổ/đổ bể.
  - `reverse`: lúc lật thế cờ, lộ bằng chứng hoặc có người bất ngờ xuất hiện.
  - `side_left` / `side_right` / `medium`: cắt nhịp đối đáp nhanh (`shotcut`), cận biểu cảm há hốc, nhân vật đứng dậy/bước tới/dùng đạo cụ.
- Đặt `pause_after_sec` ngắn (0.2–0.3s) lúc cãi nhau dồn dập và dài hơn (0.5–0.6s) ngay sau cú twist để khán giả kịp cười.

## Evolution Log & Pitfalls
- 2026-11-29: Khởi tạo skill kết hợp `DialogueLine.angle` và diễn xuất đứng/ngồi/di chuyển của `v1.2.0`.
