# MODULAR SEASONS ENGINE (SEASON 26+ — MỞ RỘNG VÔ HẠN THEO CHỦ ĐỀ THỜI SỰ)

> **Áp dụng từ Season 26 (`ep_290+`) trở đi** sau khi khép Đại Sự Kiện Crossover Season 25 (`ep_289`).  
> **Nguyên tắc quản lý Asset:** Toàn bộ **34 nhân vật & 34 bối cảnh** của Phase 1 + Phase 2 đã chốt cứng trong `data/world_bible.json` (release chuẩn codebase tuyến truyện). Từ Season 26 trở đi, mỗi mùa 12 tập chọn **1 chủ đề thời sự lớn** và chỉ cần:
> 1. **Tái sử dụng** tối đa kho 34 nhân vật & 34 bối cảnh sẵn có (luôn giữ Điểm Tụ `quan_tra_da_dau_ngo`).
> 2. **Generate riêng (On-Demand Asset)** đúng 1–2 nhân vật khách mời (`Guest Protagonist`) và 1–2 bối cảnh đặc thù cho chủ đề mùa đó (lưu tách gọn theo `season_XX`).

---

## Khuôn Mẫu 2 Mùa Mở Đầu Kỷ Nguyên Modular (S26 – S27)

### SEASON 26: PHÒNG KHÁM VẼ BỆNH & THẦN DƯỢC CHỮA BÁCH BỆNH (Tập 290 – Tập 301)
* **Chủ đề thời sự:** Thị trường thực phẩm chức năng thổi phồng công dụng, phòng khám tư vẽ bệnh moi tiền, cơn sốt làm đẹp thẩm mỹ chui.
* **Asset tái sử dụng:** `cau_vang`, `meo_muop`, `ba_tam`, `bay_lanh`, `be_bi`, `cau_vu`, `quan_tra_da_dau_ngo`, `tap_hoa_ba_tam`, `hoi_truong_toa_dam`.
* **Asset gen riêng cho mùa S26:**
  * Nhân vật: `bac_si_co_trang` (`CHAR_P2_09` — Bác Sĩ Cò Trắng: cò trắng mặc áo blouse trắng tinh, đeo ống nghe mạ vàng, nói giọng sang trọng vẽ bệnh nhẹ thành nan y).
  * Bối cảnh: `phong_kham_ve_benh` (Phòng khám tư đèn neon sáng trưng, bảng giá dịch vụ mập mờ và tủ kính đầy lọ "thần dược").
* **Cấu trúc 12 tập:** 8 tập Main Arc (Cậu Vàng đi khám cảm cúm bị vẽ ra 7 bệnh; Bà Tám & Bảy Lanh vạch trần hội thảo bán thực phẩm chức năng cho người già; Bé Bi quay bằng chứng) + 4 tập Topical Filler (Tập 4, 7, 10 tại Quán Trà Đá).

### SEASON 27: ĐOÀN LÀM PHIM VỀ LÀNG & BỆNH NGÔI SAO (Tập 302 – Tập 313)
* **Chủ đề thời sự:** Showbiz làm màu, bệnh ngôi sao, văn hóa "từ thiện chụp ảnh 5 phút rồi về" và phim truyền hình xa rời đời thực.
* **Asset tái sử dụng:** `be_na`, `cu_ti`, `cau_vang`, `bac_truong_thon`, `ba_cong_do`, `san_dinh_lang`, `quan_tra_da_dau_ngo`, `ben_song_tam_ky`.
* **Asset gen riêng cho mùa S27:**
  * Nhân vật: `dao_dien_khi_dot` (`CHAR_P2_10` — Đạo Diễn Khỉ Đột: khỉ đột đội mũ nồi, đeo kính râm, tay cầm loa chỉ đạo, đòi sơn lại nhà ngói thật cho "giống làng quê trên phim").
  * Bối cảnh: `phim_truong_ngo_lang` (Đầu ngõ Vườn Cừa bị chăng dây đèn chiếu sáng, máy tạo khói giả và ghế đạo diễn).
* **Cấu trúc 12 tập:** 8 tập Main Arc (Đoàn phim phố thị về "tái hiện làng quê" nhưng chê làng thật không giống phim; từ thiện phát quà quay clip xong thu lại; Bé Na và dân làng dạy lại bài học chân thật) + 4 tập Topical Filler.

---

## Quy Trình Tạo Mùa Mới (Season 28, 29, 30... Vô Hạn)
1. Chạy `fetch_vn_trending_news` + `analyze_news_for_satire` để chọn **1 hiện tượng thời sự nổi bật**.
2. Kiểm tra kho 34 nhân vật & 34 bối cảnh hiện có; chỉ định nghĩa thêm tối đa 1–2 `Guest Protagonist` & 1–2 bối cảnh mới nếu thật sự cần.
3. Soạn `docs/story/seasons/season_XX/arc.md` theo chuẩn **12 tập (8 Main Arc + 4 Topical Filler)**, tuân thủ tuyệt đối: **Timeless Rule (không mốc năm)**, **0 từ `FORBIDDEN`**, **2–4 câu thơ lục bát/thất ngôn chốt tập tại `quan_tra_da_dau_ngo`**, và cứ mỗi 5 mùa (S30, S35...) tổ chức 1 mùa **Crossover Event**.
